import { describe, expect, it } from "vitest";

import {
  EM_DASH,
  age,
  localTime,
  money,
  num,
  pct,
  rMultiple,
  shortTime,
  sideLabel,
  signed,
  titleCase,
  toneForNumber,
  utcClock,
} from "./format";

describe("format", () => {
  it("uses a real em dash for missing values", () => {
    expect(EM_DASH).toBe("\u2014");
  });

  it("formats money and falls back for bad currencies and missing values", () => {
    expect(money(0)).toBe("$0.00");
    expect(money(1234.5)).toBe("$1,234.50");
    expect(money("1234.5")).toBe("$1,234.50");
    expect(money(-12.5)).toBe("-$12.50");
    expect(money(1234.5, "EUR")).toBe("\u20ac1,234.50");
    expect(money(12.345, "US")).toBe("12.35 US");

    for (const missing of [null, undefined, "", "   ", "abc", NaN, Infinity]) {
      expect(money(missing)).toBe(EM_DASH);
    }
  });

  it("formats numbers with grouping and precision", () => {
    expect(num(1234.567)).toBe("1,234.57");
    expect(num(1234.567, 0)).toBe("1,235");
    expect(num(-1234.5)).toBe("-1,234.50");
    expect(num(0)).toBe("0.00");
    expect(num(-0)).toBe("0.00");

    for (const missing of [null, undefined, "", "   ", "abc", NaN, Infinity, -Infinity]) {
      expect(num(missing)).toBe(EM_DASH);
    }
  });

  it("formats signed numbers without a sign on zero", () => {
    expect(signed(1.2)).toBe("+1.20");
    expect(signed(-1.2)).toBe("-1.20");
    expect(signed(0)).toBe("0.00");
    expect(signed(-0)).toBe("0.00");
    expect(signed(1.25, 1)).toBe("+1.3");

    for (const missing of [null, undefined, "", "   ", "abc", NaN, Infinity]) {
      expect(signed(missing)).toBe(EM_DASH);
    }
  });

  it("formats percentages and R multiples and treats blanks as missing", () => {
    expect(pct(12.345)).toBe("12.35%");
    expect(pct(-3.5)).toBe("-3.50%");
    expect(pct(0)).toBe("0.00%");
    expect(pct(-0)).toBe("0.00%");
    expect(rMultiple(2.5)).toBe("+2.50R");
    expect(rMultiple(-1)).toBe("-1.00R");
    expect(rMultiple(0)).toBe("0.00R");
    expect(rMultiple(-0)).toBe("0.00R");

    for (const missing of [null, undefined, "", "  ", "abc", NaN, Infinity]) {
      expect(pct(missing)).toBe(EM_DASH);
      expect(rMultiple(missing)).toBe(EM_DASH);
    }
  });

  it("formats ages at each unit boundary", () => {
    expect(age(0)).toBe("0s");
    expect(age(-5)).toBe("0s");
    expect(age(59.4)).toBe("59s");
    expect(age(60)).toBe("1m");
    expect(age(3600)).toBe("1.0h");
    expect(age(5400)).toBe("1.5h");
    expect(age(86400)).toBe("1.0d");
    expect(age(2.5 * 86400)).toBe("2.5d");

    for (const missing of [null, undefined, NaN, Infinity]) {
      expect(age(missing)).toBe(EM_DASH);
    }
  });

  it("formats local and UTC timestamps", () => {
    const ts = 1794586000;
    expect(localTime(ts)).toBe(
      new Date(ts * 1000).toLocaleString(undefined, {
        month: "short",
        day: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
      }),
    );
    expect(shortTime(ts)).toBe(
      new Date(ts * 1000).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" }),
    );
    for (const missing of [null, undefined, 0, NaN, Infinity]) {
      expect(localTime(missing)).toBe(EM_DASH);
      expect(shortTime(missing)).toBe(EM_DASH);
    }
    expect(utcClock(new Date(Date.UTC(2026, 0, 2, 3, 4, 5)))).toBe("03:04:05");
    expect(utcClock(new Date(Date.UTC(2026, 0, 2, 0, 0, 0)))).toBe("00:00:00");
    expect(utcClock(new Date(Date.UTC(2026, 11, 31, 23, 59, 59)))).toBe("23:59:59");
  });

  it("title-cases underscored labels", () => {
    expect(titleCase("pending")).toBe("Pending");
    expect(titleCase("in_progress")).toBe("In Progress");
    expect(titleCase("legacy_london_tp4")).toBe("Legacy London Tp4");
    expect(titleCase("M15")).toBe("M15");
    expect(titleCase("")).toBe(EM_DASH);
    expect(titleCase(null)).toBe(EM_DASH);
    expect(titleCase(undefined)).toBe(EM_DASH);
  });

  it("maps numbers to tone classes", () => {
    expect(toneForNumber(1)).toBe("text-signal-up");
    expect(toneForNumber(-1)).toBe("text-signal-down");
    expect(toneForNumber(0)).toBe("text-mist-300");
    expect(toneForNumber(null)).toBe("text-mist-300");
    expect(toneForNumber(undefined)).toBe("text-mist-300");
    expect(toneForNumber("abc")).toBe("text-mist-300");
  });

  it("resolves a side label from text then numeric order type", () => {
    expect(sideLabel("buy")).toBe("BUY");
    expect(sideLabel("SELL", 0)).toBe("SELL");
    expect(sideLabel("unknown", 0)).toBe("BUY");
    expect(sideLabel(undefined, 1)).toBe("SELL");
    expect(sideLabel("unknown", 1)).toBe("SELL");
    expect(sideLabel(undefined, 2)).toBe(EM_DASH);
    expect(sideLabel(undefined)).toBe(EM_DASH);
    expect(sideLabel("")).toBe(EM_DASH);
  });
});
