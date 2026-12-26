"""Pre-registered six-currency G10-ex-majors FX carry lab.

This is a new, standalone hypothesis test.  It uses six currency pairs that
were not part of the earlier gold/EUR/GBP/JPY time-series-momentum study:

* universe: AUD, NZD, CAD, CHF, SEK, NOK versus USD; every foreign currency
  is converted to USD per unit of foreign currency so positive weights are
  long the foreign currency and negative weights are short it;
* signal at the last common trading day of each calendar month: the latest
  BIS central-bank policy rate on or before that date, ranked descending;
* long the two highest-yielding currencies (+0.25 each), short the two
  lowest-yielding currencies (-0.25 each), gross exposure 1.0, net FX
  exposure zero, middle two flat;
* execute at the next common date's open and hold to the next month-end
  rebalance;
* charge per-currency spread/slippage/commission on turnover and a separate
  conservative 1.5%-per-year broker swap haircut on gross exposure;
* the benchmark is an equal-weight long basket of all six currencies versus
  USD with the same costs and haircut.

If any required policy rate is stale or missing at a month-end signal, the
rule holds cash for that month and pays the closing turnover cost.

The pre-registration lives in
``docs/reports/fxcarry-preregistration-2026-12-26.md``.  The module does not
import frozen strategy/agent code, does not read ``config.json``, the trial
registry or ``trial1``, and never promotes a strategy or enables live trading.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import math
import sys
import time
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.lab_tsmom import parse_yahoo_chart, prepare_panel  # noqa: E402
from scripts.lab_xsmom import (  # noqa: E402
    bootstrap_mean_ci,
    file_sha256,
    monthly_anchors,
    panel_sha256,
    performance,
    slice_performance,
    yearly_performance,
)

CURRENCIES = ("AUD", "NZD", "CAD", "CHF", "SEK", "NOK")
SIDE_N = 2
SWAP_HAIRCUT_ANNUAL = 0.015
COST_STRESS_MULTIPLIER = 2.0
HOLDOUT_START = "2007-01-01"
HOLDOUT_END = "2026-12-27"
MIN_MONTHS = 180
MAX_RATE_STALE_DAYS = 45
BOOTSTRAP_BLOCK = 6
BOOTSTRAP_RESAMPLES = 5000
BOOTSTRAP_SEED = 42

YAHOO_SYMBOLS = {
    "AUD": "AUDUSD=X",
    "NZD": "NZDUSD=X",
    "CAD": "USDCAD=X",
    "CHF": "USDCHF=X",
    "SEK": "USDSEK=X",
    "NOK": "USDNOK=X",
}
YAHOO_FILES = {
    "AUD": "AUDUSD_X.json",
    "NZD": "NZDUSD_X.json",
    "CAD": "USDCAD_X.json",
    "CHF": "USDCHF_X.json",
    "SEK": "USDSEK_X.json",
    "NOK": "USDNOK_X.json",
}
# These pairs are quoted as foreign currency per USD; invert them for USD
# returns.  AUDUSD and NZDUSD are already USD per foreign currency.
INVERTED = frozenset({"CAD", "CHF", "SEK", "NOK"})
BIS_AREAS = {
    "AUD": "AU: Australia",
    "NZD": "NZ: New Zealand",
    "CAD": "CA: Canada",
    "CHF": "CH: Switzerland",
    "SEK": "SE: Sweden",
    "NOK": "NO: Norway",
    "USD": "US: United States",
}
BIS_BULK_URL = "https://data.bis.org/static/bulk/WS_CBPOL_csv_flat.zip"
BIS_FILENAME = "WS_CBPOL_csv_flat.zip"

# Conservative one-way spread + slippage + commission in basis points of
# notional.  Stress doubles these values.
ONE_WAY_BPS = {
    "AUD": 2.5,
    "NZD": 3.0,
    "CAD": 2.5,
    "CHF": 2.5,
    "SEK": 10.0,
    "NOK": 10.0,
}

HOLDOUT_WINDOWS = {
    "2007-2013": ("2007-01-01", "2014-01-01"),
    "2014-2019": ("2014-01-01", "2020-01-01"),
    "2020-2026": ("2020-01-01", "2027-01-01"),
}


# ------------------------------------------------------------------ loading
def parse_yahoo_fx(payload: dict) -> pd.DataFrame:
    """Parse a Yahoo FX chart payload into open/close rows."""
    return parse_yahoo_chart(payload, shift="london")


def load_yahoo_fx(path: str | Path) -> pd.DataFrame:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    return parse_yahoo_fx(payload)


def load_panel(raw_dir: str | Path) -> tuple[dict[str, pd.DataFrame], dict[str, Path]]:
    raw_dir = Path(raw_dir)
    panel = {}
    raw_files = {}
    for currency in CURRENCIES:
        path = raw_dir / YAHOO_FILES[currency]
        panel[currency] = load_yahoo_fx(path)
        raw_files[currency] = path
    return panel, raw_files


def fetch_yahoo_fx(out_dir: str | Path, *, start: str = "2006-01-01",
                   end: str = HOLDOUT_END) -> list[Path]:
    """Download raw Yahoo daily JSON for the pre-registered FX panel."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    user_agent = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/124.0 Safari/537.36")
    period1 = int(datetime.fromisoformat(start).replace(tzinfo=timezone.utc).timestamp())
    period2 = int(datetime.fromisoformat(end).replace(tzinfo=timezone.utc).timestamp())
    paths = []
    for currency in CURRENCIES:
        ticker = YAHOO_SYMBOLS[currency]
        url = (f"https://query2.finance.yahoo.com/v8/finance/chart/"
               f"{urllib.parse.quote(ticker)}?period1={period1}&period2={period2}&interval=1d")
        request = urllib.request.Request(url, headers={"User-Agent": user_agent})
        raw = urllib.request.urlopen(request, timeout=60).read()
        path = out_dir / YAHOO_FILES[currency]
        path.write_bytes(raw)
        paths.append(path)
    return paths


def fetch_bis_rates(out_dir: str | Path) -> Path:
    """Download the raw BIS central-bank policy-rate bulk archive."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(
        BIS_BULK_URL, headers={"User-Agent": "Mozilla/5.0"})
    raw = urllib.request.urlopen(request, timeout=120).read()
    path = out_dir / BIS_FILENAME
    path.write_bytes(raw)
    return path


def parse_bis_rates(raw: bytes) -> pd.DataFrame:
    """Return a daily policy-rate frame indexed by date with currency columns.

    The BIS CSV is long-form; this parser keeps only the seven areas used by
    the pre-registered study and does not interpolate beyond exact daily
    observations.  ``asof_rate`` applies the causal latest-observation lookup.
    """
    try:
        archive = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile as exc:
        raise ValueError("BIS bulk archive is not a valid zip file") from exc
    names = [name for name in archive.namelist() if name.lower().endswith(".csv")]
    if not names:
        raise ValueError("BIS archive contains no CSV file")
    text = archive.read(names[0]).decode("utf-8-sig")
    area_to_code = {area: code for code, area in BIS_AREAS.items()}
    rows: dict[str, list[tuple[pd.Timestamp, float]]] = {
        code: [] for code in BIS_AREAS
    }
    reader = csv.DictReader(io.StringIO(text))
    for row in reader:
        area = (row.get("REF_AREA:Reference area") or "").strip()
        code = area_to_code.get(area)
        if code is None:
            continue
        period = (row.get("TIME_PERIOD:Time period or range") or "").strip()
        value = (row.get("OBS_VALUE:Observation Value") or "").strip()
        if not period or not value:
            continue
        try:
            stamp = pd.Timestamp(period)
            rate = float(value)
        except (TypeError, ValueError):
            continue
        if not (math.isfinite(rate) and rate > -50.0 and rate < 100.0):
            continue
        rows[code].append((stamp, rate))
    columns = {}
    for code, entries in rows.items():
        if not entries:
            raise ValueError(f"BIS archive has no observations for {code}")
        series = pd.Series(
            [value for _, value in entries],
            index=pd.DatetimeIndex([stamp for stamp, _ in entries]),
            dtype=float,
        )
        series = series[~series.index.duplicated(keep="last")].sort_index()
        columns[code] = series
    frame = pd.DataFrame(columns).sort_index()
    return frame


def load_rates(raw_dir: str | Path) -> tuple[pd.DataFrame, Path]:
    path = Path(raw_dir) / BIS_FILENAME
    frame = parse_bis_rates(path.read_bytes())
    return frame, path


# ------------------------------------------------------------------ signal
def asof_rate(series: pd.Series, date: pd.Timestamp, *,
              max_stale_days: int = MAX_RATE_STALE_DAYS) -> float | None:
    """Latest finite rate observation dated on or before ``date``."""
    if series is None or len(series) == 0:
        return None
    clean = series.dropna().astype(float)
    if len(clean) == 0:
        return None
    stamp = pd.Timestamp(date)
    position = int(clean.index.searchsorted(stamp, side="right")) - 1
    if position < 0:
        return None
    observed = pd.Timestamp(clean.index[position])
    if (stamp - observed).days > max_stale_days:
        return None
    value = float(clean.iloc[position])
    return value if math.isfinite(value) else None


def select_weights(rates_at_signal: dict[str, float], *,
                   side_n: int = SIDE_N,
                   currencies: tuple[str, ...] = CURRENCIES) -> dict[str, float]:
    """Dollar-neutral long top-N / short bottom-N equal-weight carry book."""
    if side_n < 1:
        raise ValueError("side_n must be positive")
    if len(currencies) < 2 * side_n:
        raise ValueError("need at least 2 * side_n currencies")
    for currency in currencies:
        value = rates_at_signal.get(currency)
        if value is None or not math.isfinite(float(value)):
            raise ValueError(f"missing finite policy rate for {currency}")
    ranked = sorted(
        currencies,
        key=lambda currency: (-float(rates_at_signal[currency]), currency),
    )
    weights = {currency: 0.0 for currency in currencies}
    leg_weight = 0.5 / float(side_n)
    for currency in ranked[:side_n]:
        weights[currency] = leg_weight
    for currency in ranked[-side_n:]:
        weights[currency] = -leg_weight
    return weights


def usd_per_foreign(currency: str, quoted_price: float) -> float:
    """Convert a Yahoo quote to USD per one unit of the foreign currency."""
    if quoted_price <= 0:
        raise ValueError("price must be positive")
    return 1.0 / quoted_price if currency in INVERTED else quoted_price


# ---------------------------------------------------------------- simulation
def _signal_rates(rates: pd.DataFrame, date: pd.Timestamp) -> dict[str, float] | None:
    result: dict[str, float] = {}
    for currency in (*CURRENCIES, "USD"):
        if currency not in rates.columns:
            return None
        value = asof_rate(rates[currency], date)
        if value is None:
            return None
        result[currency] = value
    return result


def simulate(data: dict[str, pd.DataFrame], rates: pd.DataFrame, *,
             mode: str = "carry", side_n: int = SIDE_N,
             cost_mult: float = 1.0,
             swap_haircut_annual: float = SWAP_HAIRCUT_ANNUAL,
             start_date: str | None = HOLDOUT_START) -> pd.DataFrame:
    """Run the monthly FX carry rule or the equal-weight long benchmark."""
    if mode not in {"carry", "benchmark"}:
        raise ValueError(f"unknown mode: {mode}")
    close, open_, dates = prepare_panel(data)
    symbols = tuple(CURRENCIES)
    for symbol in symbols:
        if symbol not in close.columns:
            raise ValueError(f"missing currency panel column: {symbol}")
    n = len(dates)
    anchors = monthly_anchors(dates)
    if len(anchors) < 3:
        raise ValueError("need at least three calendar months")
    start_ts = pd.Timestamp(start_date) if start_date else None
    rows = []
    prev_w = {symbol: 0.0 for symbol in symbols}
    for t in range(len(anchors) - 1):
        sig_i = anchors[t]
        entry_i = sig_i + 1
        exit_i = anchors[t + 1] + 1
        if entry_i >= n or exit_i >= n:
            continue
        entry_date = dates[entry_i]
        if start_ts is not None and entry_date < start_ts:
            continue
        rates_at_signal = _signal_rates(rates, dates[sig_i])
        rates_available = rates_at_signal is not None
        if rates_available:
            if mode == "carry":
                weights = select_weights(rates_at_signal, side_n=side_n,
                                         currencies=symbols)
            else:
                weights = {symbol: 1.0 / len(symbols) for symbol in symbols}
            usd_rate = float(rates_at_signal["USD"]) / 100.0
        else:
            # Missing/stale policy data: hold cash for this month.
            weights = {symbol: 0.0 for symbol in symbols}
            usd_rate = 0.0
        exit_date = dates[exit_i]
        days = int((exit_date - entry_date).days)
        if days <= 0:
            continue
        rec = {
            "sig": dates[sig_i],
            "entry": entry_date,
            "exit": exit_date,
            "days": days,
            "rates_available": rates_available,
        }
        gross_return = 0.0
        spot_return = 0.0
        carry_return = 0.0
        turnover = 0.0
        asset_rets: dict[str, float] = {}
        for symbol in symbols:
            s_entry = usd_per_foreign(
                symbol, float(open_[symbol].iloc[entry_i]))
            s_exit = usd_per_foreign(
                symbol, float(open_[symbol].iloc[exit_i]))
            spot = s_exit / s_entry - 1.0
            if rates_available:
                carry = ((float(rates_at_signal[symbol]) / 100.0 - usd_rate)
                         * days / 365.0)
            else:
                carry = 0.0
            asset_ret = spot + carry
            asset_rets[symbol] = asset_ret
            gross_return += weights[symbol] * asset_ret
            spot_return += weights[symbol] * spot
            carry_return += weights[symbol] * carry
            turnover += abs(weights[symbol] - prev_w[symbol]) * (
                ONE_WAY_BPS[symbol] / 10000.0) * cost_mult
            rec[f"{symbol}_w"] = weights[symbol]
            rec[f"{symbol}_r"] = asset_ret
            rec[f"{symbol}_spot"] = spot
            rec[f"{symbol}_carry"] = carry
        gross_w = sum(abs(value) for value in weights.values())
        swap = swap_haircut_annual * gross_w * days / 365.0
        rec["gross"] = gross_return
        rec["spot"] = spot_return
        rec["carry"] = carry_return
        rec["turnover"] = turnover
        rec["swap"] = swap
        rec["net"] = gross_return - turnover - swap
        rec["gross_w"] = gross_w
        rec["active"] = sum(1 for value in weights.values() if abs(value) > 1e-12)
        rows.append(rec)
        if 1.0 + gross_return > 1e-12:
            growth = 1.0 + gross_return
            prev_w = {
                symbol: weights[symbol] * (1.0 + asset_rets[symbol]) / growth
                for symbol in symbols
            }
        else:
            prev_w = {symbol: 0.0 for symbol in symbols}
    if not rows:
        raise ValueError("simulation produced no monthly observations")
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- evaluation
def data_summary(data: dict[str, pd.DataFrame], rates: pd.DataFrame,
                 *, raw_files: dict[str, Path] | None = None,
                 bis_path: Path | None = None) -> dict:
    close, open_, dates = prepare_panel(data)
    summary = {
        "common_bars": int(len(dates)),
        "first_common": str(dates[0].date()),
        "last_common": str(dates[-1].date()),
        "panel_sha256": panel_sha256(close, open_),
        "symbols": {},
        "policy_rates": {},
    }
    for currency in CURRENCIES:
        frame = data[currency]
        entry = {
            "bars": int(len(frame)),
            "first": str(frame.index.min().date()),
            "last": str(frame.index.max().date()),
        }
        if raw_files and currency in raw_files:
            entry["source"] = Path(raw_files[currency]).name
            entry["source_sha256"] = file_sha256(raw_files[currency])
        summary["symbols"][currency] = entry
    for currency in (*CURRENCIES, "USD"):
        series = rates[currency].dropna() if currency in rates.columns else pd.Series(dtype=float)
        summary["policy_rates"][currency] = {
            "observations": int(len(series)),
            "first": str(series.index.min().date()) if len(series) else None,
            "last": str(series.index.max().date()) if len(series) else None,
        }
    if bis_path is not None:
        summary["bis_source"] = Path(bis_path).name
        summary["bis_source_sha256"] = file_sha256(bis_path)
    return summary


def evaluate(data: dict[str, pd.DataFrame], rates: pd.DataFrame, *, label: str,
             raw_files: dict[str, Path] | None = None,
             bis_path: Path | None = None,
             windows: dict[str, tuple[str, str]] | None = None,
             min_months: int = MIN_MONTHS,
             start_date: str = HOLDOUT_START) -> dict:
    monthly = simulate(data, rates, mode="carry", side_n=SIDE_N,
                       cost_mult=1.0,
                       swap_haircut_annual=SWAP_HAIRCUT_ANNUAL,
                       start_date=start_date)
    summary = {
        "label": label,
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "rule": {
            "universe": list(CURRENCIES),
            "yahoo_tickers": dict(YAHOO_SYMBOLS),
            "bis_areas": dict(BIS_AREAS),
            "mode": "dollar_neutral_long_top2_short_bottom2_policy_rate_carry",
            "side_n": SIDE_N,
            "rebalance": "monthly at last common date of month; next open",
            "one_way_bps": dict(ONE_WAY_BPS),
            "swap_haircut_annual_pct": SWAP_HAIRCUT_ANNUAL * 100.0,
        },
        "data": data_summary(data, rates, raw_files=raw_files, bis_path=bis_path),
        "first_signal": str(monthly["sig"].min().date()),
        "last_exit": str(monthly["exit"].max().date()),
        "months": int(len(monthly)),
        "metrics": performance(monthly["net"]),
        "gross_metrics": performance(monthly["gross"]),
        "slices": slice_performance(monthly, windows or HOLDOUT_WINDOWS),
        "yearly": yearly_performance(monthly),
        "bootstrap": bootstrap_mean_ci(monthly["net"], block=BOOTSTRAP_BLOCK,
                                       resamples=BOOTSTRAP_RESAMPLES,
                                       seed=BOOTSTRAP_SEED),
        "costs": {
            "avg_turnover_month_pct": round(float(monthly["turnover"].mean()) * 100.0, 4),
            "avg_swap_haircut_month_pct": round(float(monthly["swap"].mean()) * 100.0, 4),
            "avg_gross_weight": round(float(monthly["gross_w"].mean()), 3),
            "avg_active_currencies": round(float(monthly["active"].mean()), 2),
            "avg_carry_contrib_ann_pct": round(float(monthly["carry"].mean()) * 12.0 * 100.0, 2),
            "avg_spot_contrib_ann_pct": round(float(monthly["spot"].mean()) * 12.0 * 100.0, 2),
            "cash_months": int((monthly["active"] == 0).sum()),
        },
        "per_symbol_gross": {},
    }
    for symbol in CURRENCIES:
        contribution = monthly[f"{symbol}_w"] * monthly[f"{symbol}_r"]
        carry_contrib = monthly[f"{symbol}_w"] * monthly[f"{symbol}_carry"]
        summary["per_symbol_gross"][symbol] = {
            "avg_weight": round(float(monthly[f"{symbol}_w"].mean()), 3),
            "gross_contribution_ann_pct": round(float(contribution.mean()) * 12.0 * 100.0, 2),
            "carry_contribution_ann_pct": round(float(carry_contrib.mean()) * 12.0 * 100.0, 2),
            "gross_sharpe": round(
                float(contribution.mean() / contribution.std(ddof=1) * math.sqrt(12.0)), 2)
            if contribution.std(ddof=1) > 0 else 0.0,
        }
    cost_x2 = simulate(
        data, rates, mode="carry", side_n=SIDE_N,
        cost_mult=COST_STRESS_MULTIPLIER,
        swap_haircut_annual=COST_STRESS_MULTIPLIER * SWAP_HAIRCUT_ANNUAL,
        start_date=start_date)
    summary["cost_stress"] = performance(cost_x2["net"])
    benchmark = simulate(data, rates, mode="benchmark", cost_mult=1.0,
                         swap_haircut_annual=SWAP_HAIRCUT_ANNUAL,
                         start_date=start_date)
    benchmark_same = benchmark[benchmark["entry"].isin(monthly["entry"])]
    if (len(benchmark_same) != len(monthly)
            or not (benchmark_same["entry"].to_numpy()
                    == monthly["entry"].to_numpy()).all()):
        raise ValueError("benchmark months do not align with primary rule")
    summary["benchmark_same_window"] = performance(benchmark_same["net"])
    gates = {
        "min_months": {
            "threshold": min_months,
            "value": int(len(monthly)),
            "passed": bool(len(monthly) >= min_months),
        },
        "positive_cagr": {
            "threshold": 0.0,
            "value": summary["metrics"]["cagr_pct"],
            "passed": bool(summary["metrics"]["cagr_pct"] > 0),
        },
        "sharpe_ge_0_50": {
            "threshold": 0.50,
            "value": summary["metrics"]["sharpe"],
            "passed": bool(summary["metrics"]["sharpe"] >= 0.50),
        },
        "t_stat_ge_2": {
            "threshold": 2.0,
            "value": summary["metrics"]["t_stat"],
            "passed": bool(summary["metrics"]["t_stat"] >= 2.0),
        },
        "bootstrap_ci_low_gt_0": {
            "threshold": 0.0,
            "value": summary["bootstrap"]["ci_low_month_pct"],
            "passed": bool(summary["bootstrap"]["ci_low_month_pct"] > 0),
        },
        "max_drawdown_le_20": {
            "threshold": -20.0,
            "value": summary["metrics"]["max_drawdown_pct"],
            "passed": bool(summary["metrics"]["max_drawdown_pct"] >= -20.0),
        },
        "positive_subperiods_ge_2": {
            "threshold": 2,
            "value": sum(
                1 for item in summary["slices"].values()
                if item.get("cagr_pct", 0) > 0),
            "passed": bool(sum(
                1 for item in summary["slices"].values()
                if item.get("cagr_pct", 0) > 0) >= 2),
        },
        "cost_stress_positive": {
            "threshold": 0.0,
            "value": summary["cost_stress"]["cagr_pct"],
            "passed": bool(summary["cost_stress"]["cagr_pct"] > 0),
        },
        "beats_benchmark_sharpe": {
            "threshold": summary["benchmark_same_window"]["sharpe"],
            "value": summary["metrics"]["sharpe"],
            "passed": bool(
                summary["metrics"]["sharpe"]
                > summary["benchmark_same_window"]["sharpe"]),
        },
        "drawdown_better_than_benchmark": {
            "threshold": summary["benchmark_same_window"]["max_drawdown_pct"],
            "value": summary["metrics"]["max_drawdown_pct"],
            "passed": bool(
                summary["metrics"]["max_drawdown_pct"]
                >= summary["benchmark_same_window"]["max_drawdown_pct"]),
        },
    }
    summary["gates"] = gates
    summary["all_gates_passed"] = all(item["passed"] for item in gates.values())
    return summary


def print_summary(summary: dict) -> None:
    metrics = summary["metrics"]
    print(f"{summary['label']}: months={summary['months']} "
          f"signal={summary['first_signal']}..{summary['last_exit']}")
    print(f"  net CAGR={metrics['cagr_pct']:.2f}% vol={metrics['vol_ann_pct']:.2f}% "
          f"Sharpe={metrics['sharpe']:.3f} t={metrics['t_stat']:.2f} "
          f"maxDD={metrics['max_drawdown_pct']:.1f}% win={metrics['win_rate_pct']:.1f}%")
    boot = summary["bootstrap"]
    print(f"  bootstrap 95% mean-month CI: "
          f"[{boot['ci_low_month_pct']:.4f}%, {boot['ci_high_month_pct']:.4f}%] "
          f"ann [{boot['ci_low_ann_pct']:.2f}%, {boot['ci_high_ann_pct']:.2f}%]")
    print(f"  costs: turnover={summary['costs']['avg_turnover_month_pct']:.4f}%/mo "
          f"swap={summary['costs']['avg_swap_haircut_month_pct']:.4f}%/mo "
          f"carry={summary['costs']['avg_carry_contrib_ann_pct']:.2f}%/yr "
          f"spot={summary['costs']['avg_spot_contrib_ann_pct']:.2f}%/yr "
          f"cash_months={summary['costs']['cash_months']}")
    stress = summary["cost_stress"]
    print(f"  cost+swap stress: CAGR={stress['cagr_pct']:.2f}% "
          f"Sharpe={stress['sharpe']:.3f}")
    bench = summary["benchmark_same_window"]
    print(f"  equal-weight long benchmark same window: CAGR={bench['cagr_pct']:.2f}% "
          f"vol={bench['vol_ann_pct']:.2f}% Sharpe={bench['sharpe']:.3f} "
          f"maxDD={bench['max_drawdown_pct']:.1f}%")
    print("  slices:")
    for label, item in summary["slices"].items():
        print(f"    {label}: CAGR={item.get('cagr_pct')}% Sharpe={item.get('sharpe')} "
              f"maxDD={item.get('max_drawdown_pct')}% n={item.get('n')}")
    print("  gates:")
    for name, gate in summary["gates"].items():
        print(f"    {'PASS' if gate['passed'] else 'FAIL'} {name}: "
              f"value={gate['value']} threshold={gate['threshold']}")
    print(f"  ALL GATES PASSED: {summary['all_gates_passed']}")


def _write_json(payload: dict, out: str | None) -> None:
    text = json.dumps(payload, indent=2, sort_keys=False, default=str)
    if out:
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        Path(out).write_text(text + "\n", encoding="utf-8")
        print(f"wrote {out}")
    else:
        print(text)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Pre-registered G10-ex-majors FX carry lab")
    sub = parser.add_subparsers(dest="command", required=True)
    fetch = sub.add_parser("fetch-holdout", help="download raw Yahoo FX and BIS rates")
    fetch.add_argument("--out-dir", default="state/lab_fxcarry/raw")
    cov = sub.add_parser("coverage", help="print coverage metadata only")
    cov.add_argument("--raw-dir", default="state/lab_fxcarry/raw")
    cov.add_argument("--out", default=None)
    hold = sub.add_parser("holdout", help="evaluate the pre-registered 2007-2026 FX carry holdout")
    hold.add_argument("--raw-dir", default="state/lab_fxcarry/raw")
    hold.add_argument("--out", default=None)
    hold.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "fetch-holdout":
        paths = fetch_yahoo_fx(args.out_dir)
        paths.append(fetch_bis_rates(args.out_dir))
        print("\n".join(str(path) for path in paths))
        return 0
    if args.command == "coverage":
        panel, raw_files = load_panel(args.raw_dir)
        rates, bis_path = load_rates(args.raw_dir)
        summary = data_summary(panel, rates, raw_files=raw_files,
                               bis_path=bis_path)
        _write_json(summary, args.out)
        return 0
    panel, raw_files = load_panel(args.raw_dir)
    rates, bis_path = load_rates(args.raw_dir)
    summary = evaluate(
        panel, rates,
        label="holdout_2007_2026_yahoo_fx_bis_carry",
        raw_files=raw_files, bis_path=bis_path,
        windows=HOLDOUT_WINDOWS, min_months=MIN_MONTHS,
        start_date=HOLDOUT_START,
    )
    if args.json or args.out:
        _write_json(summary, args.out)
    if not args.json:
        print_summary(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
