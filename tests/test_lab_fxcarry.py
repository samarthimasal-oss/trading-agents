"""Unit tests for the non-frozen G10-ex-majors FX carry lab."""
from __future__ import annotations

import io
import json
import math
import zipfile

import numpy as np
import pandas as pd
import pytest

from scripts import lab_fxcarry


def _rates(dates, values=None):
    values = values or {
        "AUD": 5.0, "NZD": 4.0, "CAD": 2.0, "CHF": 0.5,
        "SEK": 1.0, "NOK": 1.5, "USD": 2.0,
    }
    return pd.DataFrame(
        {code: np.full(len(dates), float(rate)) for code, rate in values.items()},
        index=pd.DatetimeIndex(dates),
    )


def _panel(days=400, *, start="2010-01-01", drifts=None):
    dates = pd.bdate_range(start, periods=days)
    drifts = drifts or {code: 0.0 for code in lab_fxcarry.CURRENCIES}
    data = {}
    for code in lab_fxcarry.CURRENCIES:
        usd_per_foreign = 1.0 * (1.0 + drifts[code]) ** np.arange(days)
        quote = 1.0 / usd_per_foreign if code in lab_fxcarry.INVERTED else usd_per_foreign
        data[code] = pd.DataFrame(
            {"open": quote.copy(), "close": quote.copy()},
            index=dates,
        )
    return data, dates


def _bis_zip(rows):
    text = (
        "STRUCTURE,REF_AREA:Reference area,TIME_PERIOD:Time period or range,"
        "OBS_VALUE:Observation Value\n"
        + "\n".join(rows) + "\n"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("WS_CBPOL_csv_flat.csv", text)
    return buffer.getvalue()


def test_asof_rate_is_causal_and_enforces_staleness():
    series = pd.Series(
        [1.25, 2.5],
        index=pd.DatetimeIndex(["2020-01-10", "2020-02-10"]),
    )
    assert lab_fxcarry.asof_rate(series, pd.Timestamp("2020-01-10")) == 1.25
    assert lab_fxcarry.asof_rate(series, pd.Timestamp("2020-01-15")) == 1.25
    assert lab_fxcarry.asof_rate(series, pd.Timestamp("2020-02-10")) == 2.5
    assert lab_fxcarry.asof_rate(series, pd.Timestamp("2020-01-01")) is None
    assert lab_fxcarry.asof_rate(
        series, pd.Timestamp("2020-03-24"), max_stale_days=42) is None
    assert lab_fxcarry.asof_rate(
        series, pd.Timestamp("2020-03-24"), max_stale_days=43) == 2.5


def test_usd_per_foreign_handles_quoted_and_inverted_pairs():
    assert lab_fxcarry.usd_per_foreign("AUD", 0.70) == pytest.approx(0.70)
    assert lab_fxcarry.usd_per_foreign("CAD", 1.25) == pytest.approx(0.80)
    with pytest.raises(ValueError):
        lab_fxcarry.usd_per_foreign("AUD", 0.0)


def test_select_weights_ranks_rates_and_is_dollar_neutral():
    rates = {
        "AUD": 5.0, "NZD": 4.0, "CAD": 2.0,
        "CHF": 0.5, "SEK": 1.0, "NOK": 1.5,
    }
    weights = lab_fxcarry.select_weights(rates)
    assert weights["AUD"] == pytest.approx(0.25)
    assert weights["NZD"] == pytest.approx(0.25)
    assert weights["CHF"] == pytest.approx(-0.25)
    assert weights["SEK"] == pytest.approx(-0.25)
    assert weights["CAD"] == 0.0
    assert weights["NOK"] == 0.0
    assert sum(weights.values()) == pytest.approx(0.0)
    assert sum(abs(value) for value in weights.values()) == pytest.approx(1.0)
    assert sum(abs(value) for value in weights.values()) == pytest.approx(1.0)

    tied = {code: 2.0 for code in lab_fxcarry.CURRENCIES}
    tied_weights = lab_fxcarry.select_weights(tied)
    assert tied_weights["AUD"] == pytest.approx(0.25)
    assert tied_weights["CAD"] == pytest.approx(0.25)
    assert tied_weights["NZD"] == pytest.approx(-0.25)
    assert tied_weights["SEK"] == pytest.approx(-0.25)

    single = lab_fxcarry.select_weights(rates, side_n=1)
    assert single["AUD"] == pytest.approx(0.5)
    assert single["CHF"] == pytest.approx(-0.5)
    with pytest.raises(ValueError):
        lab_fxcarry.select_weights({**rates, "CHF": float("nan")})
    with pytest.raises(ValueError):
        lab_fxcarry.select_weights(
            {"AUD": 5.0, "NZD": 4.0, "CAD": 2.0, "CHF": 0.5},
            side_n=3)


def test_simulate_carry_gross_carry_turnover_and_swap_haircut():
    panel, dates = _panel()
    rates = _rates(dates)
    monthly = lab_fxcarry.simulate(panel, rates, mode="carry",
                                   start_date="2010-01-01")
    first = monthly.iloc[0]
    days = int(first["days"])
    expected_carry = 0.25 * (
        (5.0 - 2.0) + (4.0 - 2.0) - (0.5 - 2.0) - (1.0 - 2.0)
    ) / 100.0 * days / 365.0
    assert first["spot"] == pytest.approx(0.0, abs=1e-12)
    assert first["carry"] == pytest.approx(expected_carry)
    assert first["gross"] == pytest.approx(expected_carry)
    expected_turnover = (
        0.25 * 2.5 + 0.25 * 3.0 + 0.25 * 2.5 + 0.25 * 10.0
    ) / 10000.0
    assert first["turnover"] == pytest.approx(expected_turnover)
    assert first["swap"] == pytest.approx(0.015 * days / 365.0)
    assert first["net"] == pytest.approx(
        expected_carry - expected_turnover - 0.015 * days / 365.0)
    assert first["gross_w"] == pytest.approx(1.0)
    assert first["active"] == 4
    assert bool(first["rates_available"]) is True
    assert monthly["entry"].min() >= pd.Timestamp("2010-01-01")


def test_simulate_benchmark_is_equal_weight_long_with_usd_rate():
    panel, dates = _panel()
    rates = _rates(dates)
    benchmark = lab_fxcarry.simulate(panel, rates, mode="benchmark",
                                     start_date="2010-01-01")
    first = benchmark.iloc[0]
    for code in lab_fxcarry.CURRENCIES:
        assert first[f"{code}_w"] == pytest.approx(1.0 / 6.0)
    days = int(first["days"])
    avg_rate = (5.0 + 4.0 + 2.0 + 0.5 + 1.0 + 1.5) / 6.0
    expected = (avg_rate - 2.0) / 100.0 * days / 365.0
    assert first["gross"] == pytest.approx(expected)
    assert benchmark["gross_w"].iloc[0] == pytest.approx(1.0)


def test_inverted_pairs_convert_spot_returns_correctly():
    panel, dates = _panel()
    # Make CAD strengthen 10% versus USD across the panel:
    # USDCAD must fall by 1 - 1/1.10.
    cad = panel["CAD"].copy()
    dates_list = cad.index
    step = 1.10 ** (1.0 / (len(cad) - 1))
    cad_value = 1.30 / (step ** np.arange(len(cad)))
    cad["open"] = cad_value
    cad["close"] = cad_value
    panel["CAD"] = cad
    rates = _rates(dates)
    monthly = lab_fxcarry.simulate(panel, rates, mode="benchmark",
                                   start_date="2010-01-01")
    first = monthly.iloc[0]
    entry_i = dates_list.get_loc(first["entry"])
    exit_i = dates_list.get_loc(first["exit"])
    expected_cad_spot = (1.30 / cad_value[exit_i]) / (1.30 / cad_value[entry_i]) - 1.0
    assert expected_cad_spot > 0
    assert first["CAD_spot"] == pytest.approx(expected_cad_spot)
    assert first["CAD_r"] == pytest.approx(
        expected_cad_spot + first["CAD_carry"])


def test_cost_multiplier_and_swap_haircut_are_stressable():
    panel, dates = _panel()
    rates = _rates(dates)
    base = lab_fxcarry.simulate(panel, rates, mode="carry",
                                start_date="2010-01-01")
    stress = lab_fxcarry.simulate(
        panel, rates, mode="carry", cost_mult=2.0,
        swap_haircut_annual=2.0 * lab_fxcarry.SWAP_HAIRCUT_ANNUAL,
        start_date="2010-01-01")
    assert np.allclose(stress["gross"], base["gross"])
    assert np.allclose(stress["turnover"], 2.0 * base["turnover"])
    assert np.allclose(stress["swap"], 2.0 * base["swap"])
    assert (stress["net"] <= base["net"] + 1e-15).all()


def test_signal_does_not_depend_on_future_prices_or_future_rates():
    panel, dates = _panel()
    rates = _rates(dates)
    base = lab_fxcarry.simulate(panel, rates, mode="carry",
                                start_date="2010-01-01")
    first_sig = base.iloc[0]["sig"]
    changed_panel = {}
    for code, frame in panel.items():
        frame = frame.copy()
        frame.loc[frame.index > first_sig, ["open", "close"]] *= 7.0
        changed_panel[code] = frame
    changed_rates = rates.copy()
    changed_rates.loc[changed_rates.index > first_sig, :] = 99.0
    modified = lab_fxcarry.simulate(changed_panel, changed_rates, mode="carry",
                                    start_date="2010-01-01")
    row = modified[modified["sig"] == first_sig].iloc[0]
    for code in lab_fxcarry.CURRENCIES:
        assert row[f"{code}_w"] == pytest.approx(base.iloc[0][f"{code}_w"])


def test_simulation_skips_incomplete_final_month_and_pre_holdout_rows():
    panel, dates = _panel(days=125, start="2010-01-01")
    rates = _rates(dates)
    monthly = lab_fxcarry.simulate(panel, rates, mode="carry",
                                   start_date="2010-01-01")
    assert (monthly["exit"] <= dates[-1]).all()
    assert (monthly["exit"] > monthly["entry"]).all()
    late = lab_fxcarry.simulate(panel, rates, mode="carry",
                                start_date="2010-02-15")
    assert late["entry"].min() >= pd.Timestamp("2010-02-15")
    assert len(late) <= len(monthly)


def test_missing_or_stale_rates_move_the_book_to_cash_for_that_month():
    panel, dates = _panel(days=130, start="2010-01-01")
    rates = _rates(dates, values={
        "AUD": 5.0, "NZD": 4.0, "CAD": 2.0, "CHF": 0.5,
        "SEK": 1.0, "NOK": 1.5, "USD": 2.0,
    })
    # Remove CHF observations after 2010-02-26. The 2010-03-31 signal is still
    # inside the 45-day stale limit; the 2010-04-30 signal is not and must move
    # the book to cash (closing previous positions and paying turnover).
    rates.loc[rates.index > pd.Timestamp("2010-02-26"), "CHF"] = np.nan
    monthly = lab_fxcarry.simulate(panel, rates, mode="carry",
                                   start_date="2010-01-01")
    assert bool(monthly.iloc[0]["rates_available"]) is True
    assert bool(monthly.iloc[1]["rates_available"]) is True
    assert bool(monthly.iloc[2]["rates_available"]) is True
    assert bool(monthly.iloc[3]["rates_available"]) is False
    cash_month = monthly.iloc[3]
    assert cash_month["gross"] == pytest.approx(0.0)
    assert cash_month["carry"] == pytest.approx(0.0)
    assert cash_month["spot"] == pytest.approx(0.0)
    assert cash_month["swap"] == pytest.approx(0.0)
    assert cash_month["gross_w"] == pytest.approx(0.0)
    assert cash_month["active"] == 0
    assert cash_month["turnover"] > 0


def test_parse_bis_rates_reads_only_required_areas_and_dedupes():
    raw = _bis_zip([
        "dataflow,AU: Australia,2020-01-02,1.5",
        "dataflow,AU: Australia,2020-01-03,2.5",
        "dataflow,AU: Australia,2020-01-03,1.75",
        "dataflow,US: United States,2020-01-02,1.0",
        "dataflow,NZ: New Zealand,2020-01-02,2.0",
        "dataflow,CA: Canada,2020-01-02,1.75",
        "dataflow,CH: Switzerland,2020-01-02,-0.75",
        "dataflow,SE: Sweden,2020-01-02,0.0",
        "dataflow,NO: Norway,2020-01-02,1.5",
        "dataflow,BR: Brazil,2020-01-02,5.0",
        "dataflow,AU: Australia,not-a-date,2.0",
        "dataflow,AU: Australia,2020-01-06,",
    ])
    frame = lab_fxcarry.parse_bis_rates(raw)
    assert set(frame.columns) == {"AUD", "NZD", "CAD", "CHF", "SEK", "NOK", "USD"}
    assert pd.Timestamp("2020-01-06") not in frame.index or pd.isna(
        frame.loc[pd.Timestamp("2020-01-06"), "AUD"])
    assert frame.loc[pd.Timestamp("2020-01-02"), "AUD"] == pytest.approx(1.5)
    assert frame.loc[pd.Timestamp("2020-01-03"), "AUD"] == pytest.approx(1.75)
    assert frame.loc[pd.Timestamp("2020-01-02"), "USD"] == pytest.approx(1.0)
    with pytest.raises(ValueError):
        lab_fxcarry.parse_bis_rates(b"not a zip")


def test_evaluate_returns_required_gate_structure_and_benchmark_alignment():
    panel, dates = _panel(days=400)
    rates = _rates(dates)
    summary = lab_fxcarry.evaluate(
        panel, rates, label="synthetic",
        windows={"all": ("2010-01-01", "2012-01-01")},
        min_months=180, start_date="2010-01-01")
    assert summary["months"] >= 10
    assert summary["all_gates_passed"] in {True, False}
    assert summary["gates"]["min_months"]["passed"] is False
    for gate in ("min_months", "positive_cagr", "sharpe_ge_0_50",
                 "t_stat_ge_2", "bootstrap_ci_low_gt_0",
                 "max_drawdown_le_20", "positive_subperiods_ge_2",
                 "cost_stress_positive", "beats_benchmark_sharpe",
                 "drawdown_better_than_benchmark"):
        assert gate in summary["gates"]
    assert summary["gates"]["sharpe_ge_0_50"]["threshold"] == 0.50
    assert summary["benchmark_same_window"]["n"] == summary["metrics"]["n"]
    assert "avg_carry_contrib_ann_pct" in summary["costs"]
    assert "cash_months" in summary["costs"]
    assert set(summary["per_symbol_gross"]) == set(lab_fxcarry.CURRENCIES)
    json.dumps(summary, default=str)
