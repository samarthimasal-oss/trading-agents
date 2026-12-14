"""Guardian: the supervisor agent that protects the ACCOUNT.

It can override every other agent:
  - max drawdown from the historical equity peak  -> flatten + lockout
  - daily realized+floating loss limit            -> flatten + lockout until next day
  - floors: equity <= 0                           -> flatten + hard stop

The lockout and the day-start equity are persisted in SQLite.  A restart must
not clear a risk halt: otherwise Stop/Start on the dashboard would silently
reset the daily loss budget.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime, timezone

from core.risk_profile import apply_profile, is_funded

log = logging.getLogger("guardian")


class Guardian:
    def __init__(self, cfg: dict, client, store):
        apply_profile(cfg)
        self.cfg = cfg
        self.risk_cfg = cfg["risk"]
        self.funded = is_funded(cfg)
        self.client = client
        self.store = store
        self.magic = None
        self.account_login: int | None = None
        self.day_boundary = str(self.risk_cfg.get("funded_day_boundary")
                                or "server").strip().lower()
        self._halted_day: str | None = None
        self._halt_reason: str = ""
        self._halted_at: float | None = None
        self._last_day: str | None = None
        self.day_start_equity: float | None = None
        if self.funded:
            log.info("Funded guardian: day boundary=%s, daily=%s%%, "
                     "max DD=%s%%", self.day_boundary,
                     self.risk_cfg.get("max_daily_loss_percent"),
                     self.risk_cfg.get("max_equity_drawdown_percent"))
        self._load_state()

    def utc_day(self) -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%d")

    def day_key(self, now: float | None = None) -> str:
        """Calendar day for the risk budget.

        Standard mode keeps the original UTC boundary.  Funded accounts use the
        broker's server day when its offset is known, because prop-firm daily
        loss rules reset at the server day, not at UTC midnight.  Falling back
        to UTC is safe but can understate a loss near the boundary, so the
        chosen basis is logged once at startup.
        """
        stamp = time.time() if now is None else float(now)
        if self.funded and self.day_boundary == "server":
            try:
                from market.clock import load_server_offset_seconds
                offset = load_server_offset_seconds()
            except Exception:                        # noqa: BLE001
                offset = None
            if offset is not None:
                stamp += float(offset)
        return datetime.fromtimestamp(stamp, tz=timezone.utc).strftime("%Y-%m-%d")

    # ------------------------------------------------------------- persistence
    def _load_state(self) -> None:
        if not self.store:
            return
        try:
            state = self.store.guardian_state()
        except Exception as exc:                      # noqa: BLE001
            log.warning("guardian state unreadable (starting fresh): %s", exc)
            return
        if not state:
            return
        previous_halt = self._halted_day
        self._last_day = state.get("day")
        self.day_start_equity = state.get("day_start_equity")
        self._halted_day = state.get("halted_day")
        self._halt_reason = state.get("halt_reason") or ""
        self._halted_at = state.get("halted_at")
        self.account_login = state.get("login")
        # a dashboard/API reset writes the DB directly; reload silently so the
        # running supervisor notices it on the next poll
        if self._halted_day and self._halted_day != previous_halt:
            log.warning("Guardian restored lockout for %s: %s",
                        self._halted_day, self._halt_reason or "risk limit")

    def _persist(self) -> None:
        if not self.store:
            return
        try:
            self.store.save_guardian_state(
                day=self._last_day or self.day_key(),
                day_start_equity=self.day_start_equity,
                halted_day=self._halted_day,
                halt_reason=self._halt_reason,
                halted_at=self._halted_at,
                login=self.account_login,
            )
        except Exception as exc:                      # noqa: BLE001
            log.error("could not persist guardian state: %s", exc)

    def _ensure_account(self, acc) -> None:
        """Bind the guardian to one broker login.

        Reusing a journal across accounts would otherwise compare the funded
        equity against demo day-start/peak values.  The first account seen
        adopts legacy state; a later switch resets the day budget and any
        lockout, because those limits belong to the previous account.
        """
        login = int(getattr(acc, "login", 0) or 0)
        if login <= 0:
            return
        if self.account_login is None:
            self.account_login = login
            self._persist()
            return
        if int(self.account_login) != login:
            log.warning("Guardian account changed %s -> %s; resetting day state",
                        self.account_login, login)
            self.account_login = login
            self.day_start_equity = (max(float(acc.equity), float(acc.balance))
                                     if self.funded else float(acc.equity))
            self._last_day = self.day_key()
            self._halted_day = None
            self._halt_reason = ""
            self._halted_at = None
            self._persist()

    # ------------------------------------------------------------------- halt
    def is_halted(self) -> tuple[bool, str]:
        if self._halted_day == self.day_key():
            reason = self._halt_reason or "guardian lockout (risk limit hit today)"
            return True, reason
        return False, ""

    def _lockout_until_tomorrow(self, why: str) -> None:
        self._halted_day = self.day_key()
        self._halt_reason = why
        self._halted_at = time.time()
        log.error("GUARDIAN LOCKOUT: %s", why)
        if self.store:
            self.store.event(kind="LOCKOUT", detail=why)
        self._persist()

    # ------------------------------------------------------------ risk checks
    def check(self) -> tuple[bool, str, bool]:
        """Returns (trading_allowed, reason, flatten_requested)."""
        from core.mt5_client import MT5Error

        # pick up a manual reset / persisted lockout written by the API
        self._load_state()

        try:
            acc = self.client.account()
        except MT5Error as e:
            # fail CLOSED: without an account snapshot the hard limits cannot
            # be evaluated, so no new risk may be opened (positions keep their
            # broker-side SL/TP and are not flushed on a transient read error)
            return False, f"account snapshot unavailable ({e}); entries paused", False

        self._ensure_account(acc)
        login = self.account_login or 0

        # roll the day and expire yesterday's lockout
        today = self.day_key()
        if self._last_day != today:
            self._last_day = today
            # Funded firms measure the daily loss against the account, not
            # only this bot's magic.  Using max(equity, balance) keeps a
            # restart mid-day conservative: an open floating loss is already
            # counted against today's budget instead of silently reset.
            self.day_start_equity = (max(acc.equity, acc.balance)
                                     if self.funded else acc.equity)
            if self._halted_day and self._halted_day != today:
                log.info("Guardian lockout for %s expired at the new UTC day",
                         self._halted_day)
                self._halted_day = None
                self._halt_reason = ""
                self._halted_at = None
            self._persist()

        # a persisted halt is authoritative for the whole day
        halted, why = self.is_halted()
        if halted:
            return False, why, True

        day_start = self.day_start_equity or acc.equity

        # 1) hard equity floor
        if acc.equity <= 0:
            self._lockout_until_tomorrow("equity <= 0")
            return False, "equity exhausted", True

        # 2) funded daily loss is account-wide: realized AND floating.
        #    A prop firm measures the account, not just this bot's magic.
        if self.funded:
            pct = float(self.risk_cfg["max_daily_loss_percent"])
            limit = day_start * pct / 100.0
            loss = day_start - acc.equity
            if limit > 0 and loss >= limit:
                why = (f"funded daily loss: equity {acc.equity:.2f} is "
                       f"{loss:.2f} below day start {day_start:.2f} "
                       f"(limit {limit:.2f}, {pct}%)")
                self._lockout_until_tomorrow(why)
                return False, why, True

        # 3) historical peak drawdown, scoped to this account.
        #    Funded accounts also anchor the peak to the nominal starting
        #    balance: a brand-new journal must not hide an already-blown
        #    account behind a peak that was sampled after the loss.
        peak = self.store.peak_equity(login) if self.store and login else 0.0
        baseline = 0.0
        if self.funded:
            try:
                baseline = float(self.risk_cfg.get("funded_starting_balance") or 0)
            except (TypeError, ValueError):
                baseline = 0.0
        peak = max(peak, baseline, acc.equity)
        max_dd = float(self.risk_cfg["max_equity_drawdown_percent"]) / 100.0
        if self.store:
            self.store.equity(acc.equity, acc.balance, acc.margin, acc.profit,
                              login=login or None)
        if peak > 0 and acc.equity < peak * (1 - max_dd):
            why = (f"equity {acc.equity:.2f} dropped >"
                   f"{max_dd:.0%} from peak {peak:.2f}")
            self._lockout_until_tomorrow(why)
            return False, why, True

        if self.funded:
            pct = float(self.risk_cfg["max_daily_loss_percent"])
            limit = day_start * pct / 100.0
            loss = day_start - acc.equity
            return True, f"funded daily loss {loss:.2f}/{limit:.2f}", False

        # 4) standard daily loss limit (bot trades only: realized + floating)
        if self.magic:
            try:
                daily = self.client.daily_bot_profit(self.magic)
            except Exception as exc:                  # noqa: BLE001
                return (False,
                        f"daily P/L unavailable ({exc}); entries paused", False)
            limit = float(self.risk_cfg["max_daily_loss_percent"]) / 100.0 * day_start
            if daily <= -limit:
                why = (f"today's bot P/L {daily:.2f} breaches daily limit "
                       f"{-limit:.2f} (risk {self.risk_cfg['max_daily_loss_percent']}%)")
                self._lockout_until_tomorrow(why)
                return False, why, True
            return True, f"daily bot P/L {daily:+.2f}", False

        # no magic configured: account-level checks only
        return True, "account checks passed", False

    def flatten(self, execute) -> int:
        try:
            return execute.close_all()
        except Exception as exc:
            log.error("flatten failed: %s", exc)
            return 0

    def reset(self) -> None:
        self._halted_day = None
        self._halt_reason = ""
        self._halted_at = None
        if self.store:
            self.store.event(kind="GUARDIAN_RESET", detail="manual reset")
        self._persist()
        log.info("Guardian manually reset")
