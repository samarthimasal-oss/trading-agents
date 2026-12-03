"""Broker server-clock normalization.

MT5 bar and tick timestamps are expressed in the broker's server time, not
UTC.  Every session label in this project (asia/london/overlap/newyork/off)
and every daily boundary is defined in UTC, so timestamps are converted once,
at the data boundary::

    utc = server - offset

where ``offset`` is the server's UTC offset in seconds (for example ``7200``
for a UTC+2 server).  ``server time - UTC`` is therefore positive when the
server is ahead of UTC.

The last observed offset is persisted under ``state/server_clock.json``.  That
lets offline research normalise a legacy server-time cache without a terminal
connection, and it gives the EA/Python parity checks a single number to agree
on.  Nothing in the file is account-specific.
"""
from __future__ import annotations

import json
import logging
import math
import os
import time
from datetime import datetime, timezone
from typing import Any, Iterable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

log = logging.getLogger("market_clock")

CLOCK_FILE = "server_clock.json"
ROUND_SECONDS = 900                  # broker offsets are whole quarter-hours
MAX_OFFSET_SECONDS = 14 * 3600       # UTC-12 .. UTC+14
MAX_TICK_RESIDUAL_SECONDS = 120      # a live tick sits within two minutes
DEFAULT_SYMBOLS = ("XAUUSD", "EURUSD", "GBPUSD", "USDJPY")

# Common broker time zones, ordered so the first match at the detected offset
# is the usual financial-centre zone (EET/EEST for MetaQuotes demo servers).
TIMEZONE_CANDIDATES = (
    "Europe/Athens",      # EET/EEST, the MetaQuotes demo default
    "Europe/London",      # GMT/BST
    "Europe/Paris",       # CET/CEST
    "America/New_York",   # EST/EDT
    "America/Chicago",    # CST/CDT
    "America/Los_Angeles",
    "Asia/Shanghai",
    "Asia/Tokyo",
    "Asia/Kolkata",
    "Australia/Sydney",
)


def state_dir() -> str:
    """Return the local state directory (overridable for tests/ops)."""
    override = os.environ.get("TRADING_AGENTS_STATE")
    if override:
        return override
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(root, "state")


def clock_path(directory: str | None = None) -> str:
    return os.path.join(directory or state_dir(), CLOCK_FILE)


def tick_offset(server_epoch: Any, utc_epoch: Any | None = None) -> int | None:
    """Derive an offset only when the tick looks live, not merely plausible.

    A stale weekend tick is tens of hours behind and is rejected by range.  A
    tick that is a few hours old can fall inside the plausible range, so its
    lag must also land near a quarter-hour boundary; a live tick does that,
    while an arbitrary stale delay does not.
    """
    now = time.time() if utc_epoch is None else utc_epoch
    try:
        delta = float(server_epoch) - float(now)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(delta) or abs(delta) > MAX_OFFSET_SECONDS:
        return None
    residual = abs(delta - round(delta / ROUND_SECONDS) * ROUND_SECONDS)
    if residual > MAX_TICK_RESIDUAL_SECONDS:
        return None
    return int(round(delta / ROUND_SECONDS) * ROUND_SECONDS)


def _read_clock(directory: str | None = None) -> dict:
    try:
        with open(clock_path(directory), "r", encoding="utf-8") as handle:
            payload = json.load(handle)
        return payload if isinstance(payload, dict) else {}
    except (OSError, ValueError):
        return {}


def _parse_offset(payload: dict) -> int | None:
    value = payload.get("server_utc_offset_seconds")
    if value is None:
        minutes = payload.get("server_utc_offset_minutes")
        if minutes is not None:
            value = float(minutes) * 60.0
    try:
        offset = int(round(float(value)))
    except (TypeError, ValueError):
        return None
    if abs(offset) > MAX_OFFSET_SECONDS:
        return None
    return offset


def load_server_offset_seconds(directory: str | None = None) -> int | None:
    """Read the last persisted server offset, or ``None`` when absent."""
    return _parse_offset(_read_clock(directory))


def infer_timezone(offset_seconds: int,
                   when: datetime | None = None) -> str | None:
    """Pick a common IANA zone whose offset matches the detected value.

    The offset alone cannot identify a zone (UTC+2 is both EET winter and CEST
    summer), so the current date is used to disambiguate.  The result is only a
    default; operators can pin one with ``TRADING_AGENTS_SERVER_TZ`` or by
    editing the persisted ``server_timezone`` field.
    """
    when = when or datetime.now(timezone.utc)
    try:
        target = int(round(float(offset_seconds)))
    except (TypeError, ValueError):
        return None
    for name in TIMEZONE_CANDIDATES:
        try:
            zone = ZoneInfo(name)
        except ZoneInfoNotFoundError:
            continue
        local = when.astimezone(zone)
        if int(local.utcoffset().total_seconds()) == target:
            return name
    return None


def load_server_timezone(directory: str | None = None) -> str | None:
    """Return the broker zone, preferring an explicit env/persisted choice."""
    override = os.environ.get("TRADING_AGENTS_SERVER_TZ")
    if override:
        try:
            ZoneInfo(override)
            return override
        except ZoneInfoNotFoundError:
            log.warning("ignoring unknown TRADING_AGENTS_SERVER_TZ=%r", override)
    payload = _read_clock(directory)
    name = payload.get("server_timezone")
    if isinstance(name, str) and name:
        try:
            ZoneInfo(name)
            return name
        except (ZoneInfoNotFoundError, ValueError):
            log.warning("ignoring unknown server_timezone=%r", name)
    offset = _parse_offset(payload)
    return infer_timezone(offset) if offset is not None else None


def save_server_offset_seconds(offset: int, *, source: str = "",
                               directory: str | None = None,
                               timezone_name: str | None = None) -> int | None:
    """Persist a validated server offset; invalid values are ignored."""
    try:
        value = int(round(float(offset)))
    except (TypeError, ValueError):
        return None
    if abs(value) > MAX_OFFSET_SECONDS:
        return None
    directory = directory or state_dir()
    path = clock_path(directory)
    try:
        os.makedirs(directory, exist_ok=True)
        existing = _read_clock(directory)
    except OSError as exc:
        log.warning("could not read server clock at %s: %s", path, exc)
        existing = {}
    zone = timezone_name or existing.get("server_timezone") \
        or infer_timezone(value)
    if isinstance(zone, str) and zone:
        try:
            ZoneInfo(zone)
        except (ZoneInfoNotFoundError, ValueError):
            zone = None
    else:
        zone = None
    payload = {
        "server_utc_offset_seconds": value,
        "server_utc_offset_minutes": value / 60.0,
        "server_timezone": zone,
        "time_basis": "server_minus_utc",
        "observed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": str(source or "unknown"),
    }
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=1, sort_keys=True)
            handle.write("\n")
        os.replace(tmp, path)
    except OSError as exc:
        log.warning("could not persist server clock at %s: %s", path, exc)
    return value


def detect_server_offset_seconds(
    mt5_module: Any | None = None,
    *,
    symbols: Iterable[str] = DEFAULT_SYMBOLS,
    now: float | None = None,
) -> int | None:
    """Detect the server offset from a fresh tick, if one is available.

    The MT5 Python API exposes no direct ``TimeTradeServer()``.  A live tick is
    the next best clock: its timestamp is server time.  Symbols are tried in
    order and the first fresh tick wins.  When every market is closed (or the
    terminal has not synchronised yet) the caller should fall back to the
    persisted offset.
    """
    if mt5_module is None:
        try:
            import MetaTrader5 as mt5_module  # type: ignore[no-redef]
        except ImportError:
            return None
    now = time.time() if now is None else float(now)
    for symbol in symbols:
        try:
            info = mt5_module.symbol_info(symbol)
            if info is None:
                continue
            tick = mt5_module.symbol_info_tick(symbol)
        except Exception:                                  # noqa: BLE001
            continue
        if tick is None:
            continue
        offset = tick_offset(getattr(tick, "time", None), now)
        if offset is not None:
            return offset
    return None


def to_utc_epoch(server_epoch: Any, offset_seconds: int = 0,
                 timezone_name: str | None = None) -> float:
    """Convert one server timestamp to UTC epoch seconds.

    With a zone, the server wall-clock components are interpreted in that zone
    so a cache spanning a DST change is converted per bar.  The fixed-offset
    path is the fallback when no reliable zone is known.
    """
    value = float(server_epoch)
    if timezone_name:
        try:
            zone = ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError:
            zone = None
        if zone is not None:
            wall = datetime.fromtimestamp(value, tz=timezone.utc)
            return wall.replace(tzinfo=zone).timestamp()
    return value - float(offset_seconds)


__all__ = [
    "CLOCK_FILE",
    "MAX_OFFSET_SECONDS",
    "clock_path",
    "detect_server_offset_seconds",
    "infer_timezone",
    "load_server_offset_seconds",
    "load_server_timezone",
    "save_server_offset_seconds",
    "state_dir",
    "tick_offset",
    "to_utc_epoch",
]
