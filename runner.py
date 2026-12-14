"""The orchestrator: wires data -> quant agents -> risk -> executor, runs the
polling loop, and produces a per-cycle report.
"""
from __future__ import annotations

import json
import logging
import os
import time
from types import SimpleNamespace

import pandas as pd

from agents import quant
from agents import kronos_agent
from core import kronos_score
from core import portfolio as portfolio_view
from core.ai_veto import AIVeto
from core.funded_preflight import current_code_digest, require_funded_gate
from core.risk_governor import RiskGovernor
from core.strategy_pipeline import StrategyPipeline
from core.trade_journal import TradeJournal
from market.features import build_features
from strategies.arbiter import StrategyArbiter
from strategies.base import StrategyContext
from strategies.promotion import approved_engines
from strategies.registry import build_strategies
from core.news_filter import NewsGuard
from core.notifier import Notifier
from core.reconciler import reconcile
from core.risk_profile import apply_profile, describe, is_funded
from agents.risk_agent import RiskAgent
from core.models import AccountSnapshot
from core.mt5_client import MT5Client, MT5Error
from core.quotes import assess_quote, spread_limit_for
from core.state_store import StateStore
from execution.executor import Executor
from execution.guardian import Guardian

log = logging.getLogger("runner")

_KRONOS_TF_CACHE = os.path.join("state", "kronos_tf_cache.json")


def _position_field(position, key: str, default=None):
    """Read a position from either an MT5 namedtuple or an EA dict."""
    if isinstance(position, dict):
        return position.get(key, default)
    return getattr(position, key, default)


class TradingAgentRunner:
    def __init__(self, cfg: dict, store: StateStore, dry_run: bool = False):
        apply_profile(cfg)
        self.cfg = cfg
        self.store = store
        self.dry_run = dry_run
        log.info("Risk profile: %s", describe(cfg))

        self.client = MT5Client(cfg["mt5"])
        self.risk = RiskAgent(cfg, self.client)
        self.executor = Executor(
            self.client,
            magic=int(cfg["trading"]["magic"]),
            risk_cfg=cfg["risk"],
            comment=cfg["trading"].get("comment", "TradingAgents"),
        )
        self.executor.store = store
        self.guardian = Guardian(cfg, self.client, store)
        self.guardian.magic = int(cfg["trading"]["magic"])
        self.kronos_cfg = dict(cfg.get("kronos") or {})
        if self.kronos_cfg.get("enabled", True):
            log.info("Kronos foundation-model forecaster enabled (%s); loading on first bar…",
                     self.kronos_cfg.get("model", "NeoQuasar/Kronos-small"))
        # economic-calendar guard (failsafe: never blocks on its own errors)
        self.news = NewsGuard(cfg.get("news") or {})
        # telegram push (disabled until bot_token configured)
        self.notify = Notifier(cfg.get("telegram") or {})
        # Kronos exit-watch: close early when the forecast flips against a position
        kx = self.kronos_cfg.get("exit_watch") or {}
        self.kronos_exit_cfg = {"enabled": bool(kx.get("enabled", True)) and self.kronos_cfg.get("enabled", True),
                                "min_atr": float(kx.get("min_atr", 0.3)),
                                "persistence": int(kx.get("persistence", 2))}
        self._kronos_exit_streak: dict[str, int] = {}
        self._kronos_tf_cache: dict[tuple, tuple] = {}   # (symbol, tf) -> (last_bar_ts, payload)
        self._kronos_cache_dirty = False
        self._load_kronos_tf_cache()                     # survive restarts (and keep grading history)
        self._board_state: dict[str, dict] = {}   # last rich board per symbol (persists Kronos forecast)
        self.kronos_runs = max(1, int(self.kronos_cfg.get("ensemble_runs", 1) or 1))
        self.kronos_min_agreement = float(self.kronos_cfg.get("min_agreement", 0.6) or 0.6)
        self.htf_confluence = float(self.kronos_cfg.get("htf_confluence", 0.0) or 0.0)

        # ---- V2 trade journal and governor (safe when the V2 path is off)
        self.journal = TradeJournal(store)
        self.governor = RiskGovernor(cfg)
        self.ai_veto = AIVeto(cfg)
        self.pipeline: StrategyPipeline | None = None
        if bool((cfg.get("strategies") or {}).get("live_enabled", False)):
            self._build_pipeline()

        self.symbol: str | None = None
        self._last_bar_time: float = 0.0
        self._last_reconcile: float = 0.0
        self._portfolio_summary: dict = {}
        self._portfolio_key: tuple = ()
        self._portfolio_checked: float = 0.0

    # ------------------------------------------------------------------ setup
    def _build_pipeline(self) -> None:
        """Build the opt-in V2 path; unvalidated engines remain disabled."""
        digest = current_code_digest()
        approved = approved_engines(
            self.cfg,
            (self.cfg.get("strategies") or {}).get("promotion_file"),
            current_digest=digest)
        self.pipeline = StrategyPipeline(
            self.cfg, strategies=build_strategies(self.cfg),
            arbiter=StrategyArbiter(self.cfg), risk=self.risk,
            governor=self.governor, ai_veto=self.ai_veto,
            approved=approved, current_digest=digest)
        if approved:
            log.warning("V2 LIVE PATH ENABLED for promoted engines: %s",
                        ", ".join(sorted(approved)))
        else:
            log.warning("V2 live path enabled but no engine is promoted; "
                        "all entries will be flat until a passing trial and "
                        "an explicit strategies.live_engines entry exist")

    def symbols_list(self) -> list[str]:
        t = self.cfg["trading"]
        syms = list(t.get("symbols") or [t["symbol"]])
        return syms

    def start(self) -> AccountSnapshot:
        self.client.connect()
        account = self.client.account()

        # Funded capital is gated on a passed, pre-registered forward trial.
        # This runs before any symbol resolution or order path, and a refusal
        # aborts startup instead of merely pausing entries.
        if is_funded(self.cfg):
            gate = require_funded_gate(self.cfg, account,
                                       live=not self.dry_run)
            if gate.get("skipped"):
                log.warning("FUNDED profile in dry-run: live validation gate "
                            "skipped (no orders will be sent)")
            else:
                log.info("Funded live gate passed: trial %s (%s)",
                         gate.get("trial_id"), describe(self.cfg))

        resolved = []
        for raw in self.symbols_list():
            sym = self.client.resolve_symbol(raw)
            resolved.append(sym)
            if sym != raw:
                log.info("Symbol %s resolved to broker symbol %s", raw, sym)
        self.symbols = resolved
        self.cfg["trading"]["symbol"] = resolved[0]
        self._last_bar_time: dict[str, float] = {}
        log.info("Trading %d symbols: %s", len(resolved), ", ".join(resolved))
        return account

    def stop(self):
        self.client.shutdown()

    # ------------------------------------------- kronos forecast disk cache
    def _load_kronos_tf_cache(self) -> None:
        """Restore the last HTF forecast per (symbol, tf) from disk.

        Without this, a runner restart would throw away the forecast that is
        still current for the rest of the H1/H4/D1 bar — and we could no
        longer grade it against the bar that eventually closes.
        """
        try:
            with open(_KRONOS_TF_CACHE, "r", encoding="utf-8") as fh:
                raw = json.load(fh)
        except FileNotFoundError:
            return
        except Exception as exc:                     # noqa: BLE001
            log.warning("kronos tf cache unreadable (ignored): %s", exc)
            return
        for key, item in (raw or {}).items():
            try:
                symbol, tf = key.split("|", 1)
                last_ts, payload = item["last_ts"], item["payload"]
                if isinstance(payload, dict):
                    self._kronos_tf_cache[(symbol, tf)] = (int(last_ts), payload)
            except Exception:                        # noqa: BLE001
                continue
        if self._kronos_tf_cache:
            log.info("Restored %d cached Kronos forecasts from disk", len(self._kronos_tf_cache))

    def _save_kronos_tf_cache(self) -> None:
        if not self._kronos_cache_dirty:
            return
        try:
            os.makedirs(os.path.dirname(_KRONOS_TF_CACHE) or ".", exist_ok=True)
            raw = {f"{sym}|{tf}": {"last_ts": ts, "payload": payload}
                   for (sym, tf), (ts, payload) in self._kronos_tf_cache.items()}
            tmp = _KRONOS_TF_CACHE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(raw, fh, default=str)
            os.replace(tmp, _KRONOS_TF_CACHE)
            self._kronos_cache_dirty = False
        except Exception:                            # noqa: BLE001
            log.warning("could not persist kronos tf cache", exc_info=True)

    # ------------------------------------------------------------------ cycle
    def cycle(self) -> dict:
        """One poll cycle. Heavy work only happens on a new closed bar."""
        try:
            return self._cycle_inner()
        except MT5Error as exc:
            log.error("MT5 error: %s", exc)
            try:
                self.client.shutdown()
            except Exception:
                pass
            return {"error": str(exc)}
        except Exception as exc:                      # keep the loop alive
            log.exception("Unexpected error in cycle: %s", exc)
            return {"error": str(exc)}

    def _poll_control_flags(self) -> None:
        """Honor dashboard emergency controls written as flag files.

        The governor object lives in this process, so the dashboard cannot
        call it directly.  The flags are consumed exactly once and the
        governor state itself is persisted, so a restart cannot clear a halt.
        """
        stop = os.path.join(os.path.dirname(self.governor.state_file) or ".",
                            "emergency_stop.flg")
        resume = os.path.join(os.path.dirname(self.governor.state_file) or ".",
                              "emergency_resume.flg")
        if os.path.exists(stop):
            reason = "dashboard emergency stop"
            try:
                with open(stop, "r", encoding="utf-8") as fh:
                    reason = (fh.read().strip() or reason)[:200]
            except OSError:
                pass
            self.governor.emergency_stop(reason)
            self.notify.trade("guard", f"EMERGENCY STOP: {reason}")
            try:
                os.remove(stop)
            except OSError:
                pass
        if os.path.exists(resume):
            self.governor.resume()
            try:
                os.remove(resume)
            except OSError:
                pass

    def _governor_halt(self) -> str:
        """Operator/streak halt reason, or an empty string when entries are open.

        The legacy consensus path does not run the full governor, so it must
        still honor the independent emergency/lockout state; exits are managed
        earlier in the cycle and remain allowed.
        """
        status = self.governor.status()
        if status.get("emergency"):
            return ("governor emergency stop: "
                    + str(status.get("emergency_reason") or "manual"))
        if status.get("locked_out"):
            until = float(status.get("lockout_until") or 0.0)
            stamp = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(until))
            return f"governor lockout active until {stamp}"
        return ""

    def _journal_sync(self, positions) -> None:
        """Mirror broker positions into the trade journal, exit facts included."""
        try:
            for position in positions:
                price = float(_position_field(position, "price_current", 0.0) or 0.0)
                if price > 0:
                    self.journal.observe(position, price)
            if not self.journal.open_trades():
                return
            closed_rows: list[dict] = []
            result = self.journal.sync(positions)
            closed_rows.extend(result.get("closed_rows") or [])
            if result.get("unresolved"):
                try:
                    history = self.client.history_positions(
                        days=14, magic=int(self.cfg["trading"]["magic"]))
                except Exception:                    # noqa: BLE001
                    history = []
                if history:
                    extra = self.journal.sync(positions, history)
                    closed_rows.extend(extra.get("closed_rows") or [])
            for row in closed_rows:
                self.governor.note_result(
                    row.get("net_pnl"), row.get("r_multiple"))
        except Exception:                            # noqa: BLE001
            log.warning("trade journal sync failed", exc_info=True)

    def _journal_fill(self, plan, symbol: str, *, spread_points: float = 0.0,
                      point: float = 0.0) -> None:
        """Record the confirmed entry, matching the newest unjournaled ticket."""
        try:
            positions = self.executor.bot_positions(symbol)
            known = {int(row.get("position_id") or 0)
                     for row in self.journal.open_trades()}
            for position in positions:
                ticket = int(_position_field(position, "ticket", 0) or 0)
                if ticket > 0 and ticket not in known:
                    self.journal.record_entry(
                        plan, position, spread_points=spread_points,
                        point=point)
                    return
        except Exception:                            # noqa: BLE001
            log.warning("trade journal entry failed", exc_info=True)

    def _cycle_inner(self) -> dict:
        t = self.cfg["trading"]
        a = self.cfg["agents"]

        # ---- operator emergency controls (dashboard flag files)
        self._poll_control_flags()

        # ---- guardian supervision (once per poll, account-wide)
        account = self.client.account()
        account.daily_pnl = self.client.daily_bot_profit(int(t["magic"]))
        self._journal_sync(self.executor.bot_positions())
        allowed, reason, flatten = self.guardian.check()
        report = {"equity": round(account.equity, 2),
                  "daily_pnl": round(account.daily_pnl, 2)}
        # broker is the source of truth: adopt/prune local risk records when
        # they drift (restart, manual close, broker-side SL/TP while offline)
        try:
            every = float(self.cfg.get("risk", {}).get("reconcile_seconds", 300) or 300)
            if time.time() - self._last_reconcile >= every:
                self._last_reconcile = time.time()
                rec = reconcile(self.executor)
                if not rec.get("ok"):
                    report["reconcile"] = rec
        except Exception:                            # noqa: BLE001
            log.warning("position reconciliation failed", exc_info=True)
        if flatten and not self.dry_run:
            for position in self.executor.bot_positions():
                self.journal.note_exit_reason(
                    int(_position_field(position, "ticket", 0) or 0),
                    "guardian flatten")
            n_flat = self.guardian.flatten(self.executor)
            report["flattened"] = n_flat
            self.notify.trade("guard", f"daily-loss guard: flattened {n_flat} positions ({reason})")
        if not allowed:
            report["trading"] = False
            report["why"] = reason
            return report

        # ---- per-symbol cycle (data, maintenance, signals, execution)
        for symbol in self.symbols:
            rec = self._cycle_symbol(symbol, account)
            # merge into the persistent board state so light per-poll reports
            # never wipe the rich per-bar data (consensus / kronos forecast)
            self._board_state.setdefault(symbol, {}).update(rec)
            report[symbol] = rec
        portfolio = self._portfolio_snapshot(account, t["timeframe"])
        if portfolio:
            report["portfolio"] = portfolio
        self._write_live(report)
        return report

    def _cycle_symbol(self, symbol: str, account: AccountSnapshot) -> dict:
        t = self.cfg["trading"]
        a = self.cfg["agents"]
        tf = t["timeframe"]

        try:
            ctx = self.client.build_context(symbol, tf, int(t["bars_history"]))
            bars = self.client.copy_bars(symbol, tf, int(t["bars_history"]))
        except MT5Error as exc:
            return {"error": str(exc)}
        df = quant.context_with_indicators(ctx, bars, a)

        # keep garbage broker quotes out of the dashboard board: a zero/crossed
        # price or an absurd spread means "no usable feed", not "price 0.00002"
        quote = assess_quote(
            ctx.bid, ctx.ask, ctx.point,
            max_spread_points=spread_limit_for(symbol, self.cfg["risk"]),
        )
        report = {"symbol": symbol,
                  "price": None if not quote.valid else ctx.bid,
                  "atr": ctx.atr,
                  "spread": None if not quote.valid else round(ctx.spread_points, 1),
                  "quote": quote.as_dict()}

        # every indicator used for sizing/stops must come from the closed bar,
        # not from the still-forming candle that context_with_indicators saw
        closed_df = df.iloc[:-1]                      # last CLOSED bar only
        have_closed = len(closed_df) >= max(
            a["ema_slow"], a["rsi_period"], a["atr_period"]) + 5
        if have_closed:
            quant.apply_closed_indicators(ctx, closed_df)
            report["atr"] = ctx.atr
        bar_ts = (float(closed_df.index[-1].timestamp())
                  if have_closed and len(closed_df) else 0.0)

        # ---- position maintenance (every poll)
        # A quarantined/absurd quote must not drive trailing/breakeven
        # distances; broker-side SL/TP protect the position until the feed
        # recovers, and the next poll resumes management.
        try:
            if quote.valid:
                changes = self.executor.manage(ctx)
                if changes:
                    report["sl_changes"] = changes
            else:
                report["manage_skipped"] = "quote quarantined"
        except MT5Error as exc:
            report["manage_error"] = str(exc)

        # ---- multi-timeframe Kronos forecasts + news status (every poll,
        # cached per TF bar close — cheap recomputes, cheap news calendar)
        if self.kronos_cfg.get("enabled", True):
            report["forecasts"] = self._extra_forecasts(symbol)
            news_blocked, news_why = self.news.impacted(symbol)
            report["news"] = news_why if news_blocked else ""

        # ---- act only once per closed bar
        forming_bar_time = bars[-1].time
        if forming_bar_time == self._last_bar_time.get(symbol):
            report["new_bar"] = False
            return report
        self._last_bar_time[symbol] = forming_bar_time
        report["new_bar"] = True
        report["action"] = ""                         # clear stale per-bar labels
        report["why"] = ""

        if not have_closed:
            report["why"] = "not enough bars"
            return report

        # a quarantined feed may still be managed (executor has its own quote
        # guard) but it must never open new risk
        if not quote.valid:
            consensus = quant.build_consensus(
                [quant.Signal("quote", 0, 0, 0.0, quote.reason)], 1.0)
            report["action"] = "blocked"
            report["why"] = f"quote quarantined: {quote.reason}"
            self._record(symbol, "blocked", None, consensus,
                         report["why"], False)
            self._eval(symbol, "signal", "reject", reason=report["why"],
                       bar_time=bar_ts)
            return report

        # ---- grade every queued forecast whose horizon has now closed
        # (1/4/16 bars; counted in bars so weekend gaps cannot stall a grade)
        try:
            bars = [(float(ts.timestamp()), float(close))
                    for ts, close in closed_df["close"].items()]
            for graded in kronos_score.grade_due(symbol, tf, bars):
                log.info("Kronos score %s %s h%s: %s (%.2f%% realized)",
                         symbol, tf, graded.get("horizon"),
                         "HIT" if graded["hit"] else
                         "NEUTRAL" if graded["hit"] is None else "MISS",
                         graded["realized_pct"])
        except Exception:                            # noqa: BLE001
            log.warning("kronos grading failed for %s %s", symbol, tf,
                        exc_info=True)

        # ---- volatility regime gate: dead market = no trades
        atr_now = float(closed_df["atr"].iloc[-1])
        atr_slow = float(closed_df["atr"].tail(96).median()) if len(closed_df) >= 96 else atr_now
        atr_ratio = atr_now / max(atr_slow, 1e-12)
        report["regime"] = round(atr_ratio, 2)
        dead_ratio = float(self.cfg["risk"].get("dead_market_atr_ratio", 0.62))
        if atr_ratio < dead_ratio:
            consensus = quant.build_consensus(
                [quant.Signal("regime", 0, 0, 0.0, f"atr_ratio {atr_ratio:.2f}")], 1.0)
            report["action"] = "blocked"
            report["why"] = (f"dead market: ATR {atr_now:.6f} is only "
                             f"{atr_ratio:.0%} of 96-bar median")
            self._record(symbol, "blocked", None, consensus,
                         report["why"], False)
            self._eval(symbol, "signal", "reject", reason=report["why"],
                       bar_time=bar_ts)
            return report

        # ---- agent votes: 5 quant strategies + Kronos foundation-model forecast
        signals = [ag.analyze(closed_df, a) for ag in quant.AGENTS]
        self._eval(symbol, "agents", "pass", bar_time=bar_ts,
                   detail=",".join(f"{s.name}:{s.direction}" for s in signals))
        report["forecast"] = None
        if self.kronos_cfg.get("enabled", True):
            if not getattr(self, "_kronos_src_logged", False):
                self._kronos_src_logged = True
                log.info("kronos_agent imported from %s", kronos_agent.__file__)
            k_sig = kronos_agent.forecast_signal(
                symbol, closed_df, self.kronos_cfg, atr_now,
                float(a.get("weight_kronos", 1.1)), runs=self.kronos_runs)
            payload = getattr(k_sig, "payload", None) or {}
            report["forecast"] = payload or None
            if payload:
                report.setdefault("forecasts", {})["M15"] = payload   # TF tab view
                kronos_score.queue_forecast(payload, symbol, tf)
            if k_sig.direction or payload:
                log.info("Kronos %s: dir=%d conf=%.2f | %s", symbol, k_sig.direction,
                         k_sig.confidence, payload.get("summary", k_sig.reason))
            self._eval(symbol, "kronos", "pass" if payload else "skip",
                       reason="" if payload else (k_sig.reason or "no forecast"),
                       direction=k_sig.direction, confidence=k_sig.confidence,
                       bar_time=bar_ts,
                       detail=str(payload.get("summary") or "")[:300])
            signals.append(k_sig)
        else:
            self._eval(symbol, "kronos", "skip", reason="Kronos disabled",
                       bar_time=bar_ts)
        consensus = quant.build_consensus(signals, a["consensus_threshold"])
        # ---- higher-timeframe confluence: H1/H4 forecasts known at this very
        # moment nudge the M15 consensus (§ htf_confluence). Support strengthens,
        # opposition weakens; below the threshold the direction goes neutral.
        report["consensus"] = {
            "dir": consensus.direction, "strength": round(consensus.strength, 3),
            "confidence": consensus.confidence,
            "agents": {s.name: s.direction for s in consensus.signals},
        }
        if self.htf_confluence > 0 and consensus.direction != 0:
            votes = []
            for tf_name, fc in (report.get("forecasts") or {}).items():
                if str(tf_name).upper() == tf.upper() or not fc:
                    continue
                if fc.get("ood") or int(fc.get("dir") or 0) == 0:
                    continue
                if (int(fc.get("runs", 1) or 1) > 1
                        and float(fc.get("agreement", 1.0)) < self.kronos_min_agreement):
                    continue
                votes.append(1 if int(fc["dir"]) == consensus.direction else -1)
            if votes:
                net = sum(votes) / len(votes)
                before = consensus.strength
                bias = self.htf_confluence * net * (1 if before >= 0 else -1)
                new_strength = max(-1.0, min(1.0, before + bias))
                new_dir = (1 if new_strength > 0 else -1) \
                    if abs(new_strength) >= float(a["consensus_threshold"]) else 0
                consensus.strength = new_strength
                consensus.direction = new_dir
                report["consensus"].update({
                    "dir": new_dir, "strength": round(new_strength, 3),
                    "htf": {"votes": len(votes), "net": round(net, 2),
                            "applied": round(bias, 3),
                            "before": round(before, 3)},
                })
                log.info("HTF confluence %s: %d votes net %+.0f → strength %.2f → %.2f%s",
                         symbol, len(votes), net, before, new_strength,
                         " (direction dropped)" if new_dir == 0 else "")

        self._eval(
            symbol, "signal",
            "pass" if consensus.direction != 0 else "reject",
            reason=("" if consensus.direction != 0 else
                    f"no consensus (strength {consensus.strength:+.2f})"),
            direction=consensus.direction, confidence=consensus.confidence,
            bar_time=bar_ts,
            detail=f"strength={consensus.strength:.3f}")

        positions = self.executor.bot_positions()

        # ---- Kronos exit-watch: close early when the forecast turns against
        # the open position by at least min_atr, for `persistence` bars in a row
        if self.kronos_exit_cfg["enabled"] and report.get("forecast"):
            fc = report["forecast"]
            fdir = int(fc.get("dir") or 0)
            move_ = float(fc.get("move") or 0.0)
            fmove_atr = abs(move_) / max(atr_now, 1e-12) if atr_now else 0.0
            for pos in list(positions):
                if pos.symbol != symbol:
                    continue
                pdir = 1 if pos.type == 0 else -1
                key = str(pos.ticket)
                against = (fdir != 0 and not fc.get("ood")
                           and fdir != pdir
                           and fmove_atr >= self.kronos_exit_cfg["min_atr"])
                streak = self._kronos_exit_streak.get(key, 0) + 1 if against else 0
                self._kronos_exit_streak[key] = streak if against else 0
                self._kronos_exit_streak = {k: v for k, v in self._kronos_exit_streak.items()
                                            if v > 0}      # garbage-collect stale tickets
                if against and streak >= self.kronos_exit_cfg["persistence"]:
                    if self.dry_run:
                        log.info("DRY-RUN would Kronos-exit #%s (fdir=%d move=%.2f ATR)",
                                 pos.ticket, fdir, fmove_atr)
                    else:
                        try:
                            self.journal.note_exit_reason(
                                int(pos.ticket), "kronos exit")
                            self.executor.close_position(pos)
                            self.notify.trade(
                                "close", f"{symbol} Kronos exit: ticket {pos.ticket} "
                                f"{('LONG' if pdir > 0 else 'SHORT')} closed early — "
                                f"forecast flipped {'UP' if fdir > 0 else 'DOWN'} "
                                f"{fmove_atr:.2f} ATR")
                            log.info("Kronos exit closed #%s after %d confirming bars",
                                     pos.ticket, streak)
                        except Exception as exc:            # never kill the loop
                            log.warning("Kronos exit close failed: %s", exc)
                    self._kronos_exit_streak.pop(key, None)
                elif against:
                    log.info("Kronos exit-watch %s #%s: %.2f ATR against (%d/%d)",
                             symbol, pos.ticket, fmove_atr, streak,
                             self.kronos_exit_cfg["persistence"])

        # ---- exit on opposite consensus (this symbol only)
        if t.get("close_on_opposite", True) and consensus.direction != 0:
            for pos in list(positions):
                if pos.symbol != symbol:
                    continue
                pos_dir = 1 if pos.type == 0 else -1   # POSITION_TYPE_BUY == 0
                if pos_dir != consensus.direction:
                    if self.dry_run:
                        log.info("DRY-RUN would close opposite #%s", pos.ticket)
                    else:
                        self.journal.note_exit_reason(
                            int(pos.ticket), "opposite consensus")
                        self.executor.close_position(pos)
                        self.notify.trade("close",
                                          f"{symbol} closed ticket {pos.ticket} "
                                          f"(opposite consensus)")
                        positions = self.executor.bot_positions()

        # ---- V2 opt-in path: promoted engines -> arbiter -> AI veto -> governor
        # The legacy consensus above still drives exits and the dashboard, but
        # entries come from the promoted engines and the independent governor.
        if self.pipeline is not None:
            return self._v2_cycle(
                symbol, ctx, bars, account,
                self.executor.bot_positions(), quote, atr_now, bar_ts,
                report, consensus)

        halt = self._governor_halt()
        if halt:
            report["action"] = "blocked"
            report["why"] = halt
            self._record(symbol, "blocked", None, consensus, halt, False)
            self._eval(symbol, "governor", "reject", reason=halt,
                       bar_time=bar_ts)
            return report

        if consensus.direction == 0:
            report["action"] = "flat"
            report["why"] = f"no consensus (strength {consensus.strength:+.2f})"
            self._record(symbol, "none", plan=None, consensus=consensus,
                         reason="no consensus", executed=False)
            return report

        # ---- news protection: no NEW trades around high-impact releases
        # (exits above are still allowed — closing is always permitted)
        news_blocked, news_why = self.news.impacted(symbol)
        if news_blocked:
            report["action"] = "blocked"
            report["why"] = news_why
            self._record(symbol, "blocked", None, consensus, news_why, False)
            self._eval(symbol, "risk", "reject", reason=news_why,
                       direction=consensus.direction,
                       confidence=consensus.confidence, bar_time=bar_ts)
            return report

        gate = self.risk.pre_trade_gate(ctx, account, positions)
        if not gate.ok:
            report["action"] = "blocked"
            report["why"] = gate.reason
            self._record(symbol, "blocked", None, consensus, gate.reason, False)
            self._eval(symbol, "risk", "reject", reason=gate.reason,
                       direction=consensus.direction,
                       confidence=consensus.confidence, bar_time=bar_ts)
            return report

        # ---- risk sizing + execution
        plan = self.risk.build_plan(ctx, closed_df, a, consensus, account,
                                    atr=atr_now)
        tradeable = plan.action in ("buy", "sell") and plan.volume > 0
        self._eval(
            symbol, "risk", "pass" if tradeable else "reject",
            reason=("" if tradeable else (plan.reason or "no tradeable size")),
            direction=consensus.direction, confidence=consensus.confidence,
            bar_time=bar_ts,
            detail=f"volume={plan.volume:g} sl={plan.sl} tp={plan.tp}")
        executed = False
        if tradeable:
            if self.dry_run:
                log.info("DRY-RUN plan: %s", plan.summary())
                report["action"] = f"dry-run {plan.action}"
                self._eval(symbol, "execution", "skip", reason="dry run",
                           direction=plan.direction, confidence=consensus.confidence,
                           bar_time=bar_ts, detail=plan.summary())
            else:
                executed = self.executor.place(plan)
                report["action"] = plan.action if executed else "order-failed"
                last = getattr(self.executor, "last_order", {}) or {}
                if executed:
                    self.risk.note_entry(symbol)
                    self._journal_fill(plan, symbol,
                                       spread_points=quote.spread_points,
                                       point=ctx.point)
                    self._eval(
                        symbol, "execution", "filled", direction=plan.direction,
                        confidence=consensus.confidence, bar_time=bar_ts,
                        detail=str(last.get("detail") or plan.summary()))
                else:
                    self._eval(
                        symbol, "execution", "reject",
                        reason=str(last.get("detail") or "order failed"),
                        direction=plan.direction,
                        confidence=consensus.confidence, bar_time=bar_ts,
                        detail=str(last.get("kind") or ""))
        else:
            report["action"] = "skipped (zero volume)"
            report["why"] = plan.reason or "zero volume after risk review"
        report["plan"] = {"volume": plan.volume, "sl": plan.sl, "tp": plan.tp}
        self._record(symbol, plan.action, plan, consensus,
                     plan.reason or "generated", executed)
        return report

    # ---------------------------------------------------------------- V2 path
    def _strategy_frame(self, bars) -> "pd.DataFrame":
        """Causal feature frame for the modular engines (closed bars only)."""
        rows = [b.__dict__ if hasattr(b, "__dict__") else dict(b) for b in bars]
        raw = pd.DataFrame(rows)
        if raw.empty:
            raise ValueError("no bars")
        raw = raw.dropna(subset=["open", "high", "low", "close"])
        if len(raw) < 2:
            raise ValueError("not enough closed bars")
        # keep the original unix-second timestamps: build_features requires
        # them and a datetime round-trip is unit-dependent across pandas builds
        raw = raw.iloc[:-1].reset_index(drop=True)
        return build_features(
            raw, (self.cfg.get("market") or {}).get("features"))

    def _v2_cycle(self, symbol: str, ctx, bars, account, positions, quote,
                  atr_now: float, bar_ts: float, report: dict,
                  consensus) -> dict:
        """One transparent V2 entry decision; exits remain with the executor."""
        news_blocked, news_why = self.news.impacted(symbol)
        if news_blocked:
            report["action"] = "blocked"
            report["why"] = news_why
            self._record(symbol, "blocked", None, consensus, news_why, False)
            self._eval(symbol, "v2", "reject", reason=news_why, bar_time=bar_ts)
            return report

        gate = self.risk.pre_trade_gate(ctx, account, positions)
        if not gate.ok:
            report["action"] = "blocked"
            report["why"] = gate.reason
            self._record(symbol, "blocked", None, consensus, gate.reason, False)
            self._eval(symbol, "v2", "reject", reason=gate.reason,
                       bar_time=bar_ts)
            return report

        try:
            info = MT5Client.symbol_settings(self.client.prepare(symbol))
            frame = self._strategy_frame(bars)
            strategy_ctx = StrategyContext(
                symbol=symbol,
                timeframe=str(self.cfg["trading"]["timeframe"]),
                frame=frame,
                point=float(info.get("point") or ctx.point),
                digits=int(info.get("digits") or ctx.digits),
                spread_points=float(quote.spread_points or 0.0),
                config=self.cfg)
        except Exception as exc:                     # noqa: BLE001
            report["action"] = "blocked"
            report["why"] = f"V2 feature build failed: {exc}"
            self._record(symbol, "blocked", None, consensus, report["why"],
                         False)
            self._eval(symbol, "v2", "reject", reason=report["why"],
                       bar_time=bar_ts)
            return report

        open_setups = {
            str(row.get("setup_id")) for row in self.journal.open_trades()
            if str(row.get("symbol") or "").upper() == symbol.upper()
            and row.get("setup_id")}
        view = SimpleNamespace(
            bid=ctx.bid, ask=ctx.ask,
            spread_points=float(quote.spread_points or 0.0))
        decision = self.pipeline.decide(
            strategy_ctx, account=account, positions=positions, quote=view,
            atr=atr_now, info=info, open_setup_ids=open_setups, now=bar_ts)
        report["v2"] = decision.as_dict()
        if decision.action != "trade" or decision.plan is None:
            report["action"] = "flat"
            report["why"] = ("; ".join(decision.reasons[-3:])
                             or "V2: no trade")
            self._record(symbol, "none", None, consensus, report["why"],
                         False)
            self._eval(symbol, "v2", "reject", reason=report["why"],
                       bar_time=bar_ts)
            return report

        plan = decision.plan
        confidence = (decision.signal.confidence
                      if decision.signal is not None else 0.0)
        record_view = SimpleNamespace(
            direction=plan.direction,
            strength=confidence * plan.direction,
            confidence=confidence)
        tradeable = plan.action in ("buy", "sell") and plan.volume > 0
        if not tradeable:
            report["action"] = "skipped (zero volume)"
            report["why"] = plan.reason or "V2 size is zero"
            self._record(symbol, "none", plan, record_view, report["why"],
                         False)
            self._eval(symbol, "v2", "reject", reason=report["why"],
                       bar_time=bar_ts)
            return report

        self._eval(symbol, "v2", "pass", direction=plan.direction,
                   confidence=confidence, bar_time=bar_ts,
                   detail=f"volume={plan.volume:g} sl={plan.sl} tp={plan.tp}")
        if self.dry_run:
            log.info("DRY-RUN V2 plan: %s", plan.summary())
            report["action"] = f"dry-run {plan.action}"
            report["plan"] = {"volume": plan.volume, "sl": plan.sl,
                              "tp": plan.tp}
            self._eval(symbol, "execution", "skip", reason="dry run",
                       direction=plan.direction, confidence=confidence,
                       bar_time=bar_ts, detail=plan.summary())
            self._record(symbol, plan.action, plan, record_view,
                         "V2 dry run", False)
            return report

        executed = self.executor.place(plan)
        last = getattr(self.executor, "last_order", {}) or {}
        report["action"] = plan.action if executed else "order-failed"
        if executed:
            self.risk.note_entry(symbol)
            if decision.signal is not None:
                self.pipeline.note_entry(decision.signal, bar_ts)
            self._journal_fill(plan, symbol,
                               spread_points=quote.spread_points,
                               point=ctx.point)
            self._eval(symbol, "execution", "filled", direction=plan.direction,
                       confidence=confidence, bar_time=bar_ts,
                       detail=str(last.get("detail") or plan.summary()))
        else:
            self._eval(symbol, "execution", "reject",
                       reason=str(last.get("detail") or "order failed"),
                       direction=plan.direction, confidence=confidence,
                       bar_time=bar_ts, detail=str(last.get("kind") or ""))
        report["plan"] = {"volume": plan.volume, "sl": plan.sl, "tp": plan.tp}
        self._record(symbol, plan.action, plan, record_view,
                     plan.reason or "generated", executed)
        return report

    # ------------------------------------------------- multi-timeframe forecasts
    def _extra_forecasts(self, symbol: str) -> dict:
        """Kronos forecasts on the higher timeframes (H1/H4/D1 from config).

        Refreshed only when that timeframe's bar closes — a cheap per-poll
        bar-time check plus a cached payload. The forecast made from the
        previous bar is graded against the bar that just closed. Failsafe
        per timeframe, and the cache survives restarts on disk.
        """
        if not self.kronos_cfg.get("enabled", True):
            return {}
        out = {}
        active_tf = str(self.cfg["trading"].get("timeframe", "M15")).upper()
        for tf in (self.kronos_cfg.get("timeframes") or []):
            tf = str(tf).upper()
            if not tf or tf == active_tf:
                continue
            try:
                candles = self.client.copy_bars(symbol, tf, 460)   # lookback 384 + buffer
                if len(candles) < 90:
                    continue
                df = quant.to_frame(candles).dropna(subset=["open", "high", "low", "close"])
                df = df.iloc[:-1]                                  # closed bars only
                if df.empty:
                    continue
                if "volume" not in df.columns:
                    df["volume"] = df.get("tick_volume", 0.0)
                last_ts = int(df.index[-1].timestamp())
                key = (symbol, tf)
                cache = self._kronos_tf_cache.get(key)
                if cache and cache[0] == last_ts:
                    payload = cache[1]
                else:
                    # grade every queued call whose horizon has closed
                    try:
                        bars = [(float(ts.timestamp()), float(close))
                                for ts, close in df["close"].items()]
                        for graded in kronos_score.grade_due(symbol, tf, bars):
                            log.info("Kronos score %s %s h%s: %s (%.2f%% realized)",
                                     symbol, tf, graded.get("horizon"),
                                     "HIT" if graded["hit"] else
                                     "NEUTRAL" if graded["hit"] is None else "MISS",
                                     graded["realized_pct"])
                    except Exception:                     # noqa: BLE001
                        log.warning("kronos grading failed for %s %s", symbol, tf,
                                    exc_info=True)
                    payload = kronos_agent.forecast(
                        df, self.kronos_cfg, runs=self.kronos_runs) or {}
                    self._kronos_tf_cache[key] = (last_ts, payload)
                    self._kronos_cache_dirty = True
                    if payload:
                        kronos_score.queue_forecast(payload, symbol, tf)
                        log.info("Kronos %s %s: dir=%s agree=%.2f | %s", symbol, tf,
                                 payload.get("dir"), float(payload.get("agreement", 1)),
                                 payload.get("summary", "")[:96])
                if payload:
                    out[tf] = payload
            except Exception as exc:                           # noqa: BLE001
                log.warning("kronos %s %s forecast failed (skipped): %s", symbol, tf, exc)
        self._save_kronos_tf_cache()
        return out


    # ------------------------------------------------------- portfolio visibility
    def _portfolio_snapshot(self, account: AccountSnapshot, timeframe: str) -> dict:
        """Read-only heat/correlation for the open book; never blocks trading."""
        try:
            positions = list(self.executor.bot_positions() or [])
            equity = float(getattr(account, "equity", 0.0) or 0.0)
            key = tuple(sorted(
                (str(_position_field(position, "ticket", "") or ""),
                 float(_position_field(position, "volume", 0.0) or 0.0),
                 float(_position_field(position, "sl", 0.0) or 0.0))
                for position in positions))
            now = time.time()
            if (key == self._portfolio_key
                    and now - self._portfolio_checked < 60.0):
                return self._portfolio_summary

            contract_sizes: dict[str, float] = {}
            for position in positions:
                symbol = str(_position_field(position, "symbol", "") or "").upper()
                if not symbol or symbol in contract_sizes:
                    continue
                try:
                    info = MT5Client.symbol_settings(self.client.prepare(symbol))
                    contract_sizes[symbol] = float(
                        info.get("trade_contract_size") or 0.0)
                except Exception:                    # noqa: BLE001
                    contract_sizes[symbol] = 0.0

            heat = portfolio_view.portfolio_heat(positions, equity, contract_sizes)
            series: dict[str, list[float]] = {}
            symbols = sorted({str(row.get("symbol") or "")
                              for row in heat.get("positions") or []
                              if row.get("symbol")})
            if len(symbols) > 1:
                for symbol in symbols:
                    try:
                        series[symbol] = portfolio_view.close_series(
                            self.client.copy_bars(symbol, timeframe, 96))
                    except Exception:                # noqa: BLE001
                        continue
            summary = portfolio_view.portfolio_summary(
                positions, equity, contract_sizes, series)
            self._portfolio_summary = summary
            self._portfolio_key = key
            self._portfolio_checked = now
            if summary.get("open_positions"):
                corr = (summary.get("correlation") or {}).get("max_abs")
                heat_pct = summary.get("heat_pct")
                log.info(
                    "portfolio: %d pos, heat %s ($%.2f), unprotected %d%s",
                    int(summary.get("open_positions") or 0),
                    f"{heat_pct:.2f}%" if heat_pct is not None else "n/a",
                    float(summary.get("open_risk_usd") or 0.0),
                    int(summary.get("unprotected") or 0),
                    f", max |corr| {corr:.2f}" if corr is not None else "")
            return summary
        except Exception:                            # noqa: BLE001
            log.debug("portfolio snapshot failed", exc_info=True)
            return self._portfolio_summary or {}

    # ------------------------------------------------------------------ live board
    def _write_live(self, report: dict) -> None:
        """Persist a compact per-symbol signal board for the dashboard."""
        try:
            os.makedirs("state", exist_ok=True)
            board = {}
            for symbol in self.symbols:
                # prefer the merged board state: light per-poll reports update
                # only fresh fields (price/atr/spread) and never wipe the rich
                # per-bar data (consensus / risk verdict / Kronos forecast)
                rep = self._board_state.get(symbol) or report.get(symbol)
                if not isinstance(rep, dict):
                    continue
                board[symbol] = {
                    "price": rep.get("price"),
                    "atr": rep.get("atr"),
                    "spread": rep.get("spread"),
                    "regime": rep.get("regime"),
                    "dir": (rep.get("consensus") or {}).get("dir", 0),
                    "strength": (rep.get("consensus") or {}).get("strength"),
                    "conf": (rep.get("consensus") or {}).get("confidence"),
                    "agents": (rep.get("consensus") or {}).get("agents", {}),
                    "action": rep.get("action", ""),
                    "why": rep.get("why", ""),
                    "kronos_dir": (rep.get("forecast") or {}).get("dir"),
                    "kronos_summary": (rep.get("forecast") or {}).get("summary"),
                    "kronos_agreement": (rep.get("forecast") or {}).get("agreement"),
                    "kronos_runs": (rep.get("forecast") or {}).get("runs"),
                    "forecast_candles": (rep.get("forecast") or {}).get("candles"),
                    "forecasts": rep.get("forecasts") or {},
                    "htf": (rep.get("consensus") or {}).get("htf"),
                    "news": rep.get("news") or "",
                    "v2": rep.get("v2"),
                }
            payload = {"ts": time.time(),
                       "mode": "dry-run" if self.dry_run else "LIVE",
                       "symbols": board,
                       "equity": report.get("equity"),
                       "daily_pnl": report.get("daily_pnl"),
                       "governor": self.governor.status(),
                       "ai": self.ai_veto.status(),
                       "v2": {
                           "enabled": self.pipeline is not None,
                           "approved": sorted(self.pipeline.approved)
                           if self.pipeline is not None else [],
                       },
                       "portfolio": report.get("portfolio")
                       or self._portfolio_summary}
            tmp = os.path.join("state", "live.json.tmp")
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, default=str)
            os.replace(tmp, os.path.join("state", "live.json"))
        except Exception:
            log.exception("live board write failed")

    # ------------------------------------------------------------------ journal
    def _eval(self, symbol, stage, outcome, *, reason="", direction=0,
              confidence=0.0, bar_time=0.0, detail=""):
        """Write one funnel stage row; never let analytics break trading."""
        try:
            self.store.evaluation(symbol=symbol, stage=stage, outcome=outcome,
                                  reason=reason, direction=direction,
                                  confidence=confidence, bar_time=bar_time,
                                  detail=detail)
        except Exception:                            # noqa: BLE001
            log.debug("funnel evaluation write failed", exc_info=True)

    def _record(self, symbol, action, plan, consensus, reason, executed):
        try:
            self.store.decision(
                symbol=symbol, action=action,
                direction=consensus.direction if consensus else 0,
                volume=plan.volume if plan else 0.0,
                sl=plan.sl if plan else 0.0, tp=plan.tp if plan else 0.0,
                strength=consensus.strength if consensus else 0.0,
                confidence=consensus.confidence if consensus else 0.0,
                reason=reason, executed=bool(executed),
            )
        except Exception:
            log.exception("journal write failed")
        # telegram push (failure-safe, never interferes with trading)
        try:
            if executed and plan is not None:
                conf_txt = f" | conf {consensus.confidence:.2f}" if consensus else ""
                self.notify.trade(
                    "fill", f"<b>{symbol}</b> {str(action).upper()} "
                    f"{plan.volume} lots | SL {plan.sl} TP {plan.tp}{conf_txt}")
        except Exception:
            pass

    # ------------------------------------------------------------------ loop
    def run_forever(self, seconds: float = 0.0):
        poll = float(self.cfg["trading"].get("poll_seconds") or 15)
        deadline = time.time() + seconds if seconds > 0 else None
        log.info("Running live loop (%s, new-bar driven, poll=%ss). %s.",
                 "DRY-RUN" if self.dry_run else "LIVE", poll,
                 f"Stopping after {seconds:.0f}s" if deadline else "Ctrl+C to stop")
        notice = 0
        while True:
            try:
                reset_flag = os.path.join("state", "reset_guardian.flg")
                if os.path.exists(reset_flag):           # dashboard-driven reset
                    self.guardian.reset()
                    os.remove(reset_flag)
                rep = self.cycle()
                if rep.get("new_bar"):
                    log.info("BAR %s", {k: v for k, v in rep.items() if k != "error"})
                elif rep.get("error") and time.time() - notice > 60:
                    log.warning("error: %s", rep["error"])
                    notice = time.time()
                remaining = deadline - time.time() if deadline is not None else None
                time.sleep(poll if remaining is None else min(poll, max(0.0, remaining)))
                if deadline is not None and time.time() >= deadline:
                    log.info("Bounded run finished (%.0fs).", seconds)
                    break
            except KeyboardInterrupt:
                log.info("Interrupted by user")
                break
