import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { Candle } from "../lib/types";
import { CandleChart } from "./CandleChart";

const WIDTH = 900;
const HEIGHT = 320;
const PLOT_WIDTH = WIDTH - 10 - 66;

const HISTORY: Candle[] = [
  { time: 1797624000, open: 4100, high: 4120, low: 4090, close: 4110 },
  { time: 1797624900, open: 4110, high: 4130, low: 4105, close: 4120.5 },
];

const FORECAST = [
  [1797625800, 4120.5, 4135, 4118, 4128],
  [1797626700, 4128, 4140, 4125, 4136],
];

function mockRect(svg: Element) {
  vi.spyOn(svg, "getBoundingClientRect").mockReturnValue({
    left: 0,
    top: 0,
    right: WIDTH,
    bottom: HEIGHT,
    width: WIDTH,
    height: HEIGHT,
    x: 0,
    y: 0,
    toJSON: () => ({}),
  } as DOMRect);
}

describe("CandleChart", () => {
  it("shows an honest empty state without two usable candles", () => {
    const { rerender } = render(<CandleChart candles={[]} />);
    expect(screen.getByText("No closed candles available for this timeframe.")).toBeInTheDocument();
    expect(screen.queryByRole("img")).not.toBeInTheDocument();

    rerender(<CandleChart candles={[HISTORY[0]]} />);
    expect(screen.getByText("No closed candles available for this timeframe.")).toBeInTheDocument();

    rerender(
      <CandleChart
        candles={[
          { ...HISTORY[0], high: Number.NaN },
          { ...HISTORY[1], close: Number.POSITIVE_INFINITY },
        ]}
      />,
    );
    expect(screen.getByText("No closed candles available for this timeframe.")).toBeInTheDocument();

    rerender(<CandleChart candles={[HISTORY[0]]} forecast={[FORECAST[0]]} digits={3} />);
    expect(screen.queryByText("No closed candles available for this timeframe.")).not.toBeInTheDocument();
    expect(screen.getByRole("img")).toHaveAccessibleName(
      "1 closed candles with EMA 20 and EMA 50. Last close 4,110.000.",
    );
    expect(screen.getByText(/1 bars/)).toHaveTextContent("1 bars \u00b7 +1 forecast");
  });

  it("renders closed candles, EMAs, forecast bars and the last close", () => {
    const { rerender } = render(<CandleChart candles={HISTORY} forecast={FORECAST} />);

    const svg = screen.getByRole("img");
    expect(svg).toHaveAccessibleName(
      "2 closed candles with EMA 20 and EMA 50. Last close 4,120.50.",
    );
    expect(screen.getByText(/2 bars/)).toHaveTextContent("2 bars \u00b7 +2 forecast");
    expect(screen.getByText("Kronos forecast")).toBeInTheDocument();
    expect(svg.querySelectorAll('line[stroke-dasharray="2 2"]')).toHaveLength(2);
    expect(screen.getAllByText("4,120.50").length).toBeGreaterThan(0);

    rerender(<CandleChart candles={HISTORY} />);
    const historySvg = screen.getByRole("img");
    expect(screen.queryByText("Kronos forecast")).not.toBeInTheDocument();
    expect(screen.getByText(/2 bars/)).not.toHaveTextContent("forecast");
    expect(historySvg.querySelectorAll('path[stroke="#74a7d8"]')).toHaveLength(1);
    expect(historySvg.querySelectorAll('path[stroke="#d9ae62"]')).toHaveLength(1);
  });

  it("ignores malformed forecast rows instead of drawing NaN bars", () => {
    const malformed = [
      ...FORECAST,
      ["bad", 4120, 4130, 4115, 4125],
      [1797627600, 4120, "oops", 4115, 4125],
      [1797628500, 4120, 4130, 4115],
      [1797629400, 4120, 4130, 4115, Number.NaN],
    ] as unknown as number[][];
    render(<CandleChart candles={HISTORY} forecast={malformed} />);

    expect(screen.getByText(/2 bars/)).toHaveTextContent("2 bars \u00b7 +2 forecast");
    const svg = screen.getByRole("img");
    expect(svg.querySelectorAll('line[stroke-dasharray="2 2"]')).toHaveLength(2);
    expect(Array.from(svg.querySelectorAll("line")).some((line) => line.getAttribute("y1") === "NaN"))
      .toBe(false);
  });

  it("shows OHLC details on hover and clears them on mouse leave", () => {
    const { container } = render(<CandleChart candles={HISTORY} forecast={FORECAST} />);
    const svg = screen.getByRole("img");
    mockRect(svg);
    const bars = HISTORY.length + FORECAST.length;
    const step = PLOT_WIDTH / bars;
    const xAt = (index: number) => 10 + (index + 0.5) * step;

    fireEvent.mouseMove(svg, { clientX: xAt(0) });

    const firstTooltip = screen.getByText("O").closest("div.absolute");
    expect(firstTooltip).not.toBeNull();
    expect(firstTooltip).toHaveTextContent("4,100.00");
    expect(firstTooltip).toHaveTextContent("4,120.00");
    expect(firstTooltip).toHaveTextContent("4,090.00");
    expect(firstTooltip).toHaveTextContent("4,110.00");
    expect(firstTooltip).not.toHaveTextContent("forecast");
    expect(svg.querySelectorAll("line[stroke='#647181']")).toHaveLength(1);

    fireEvent.mouseLeave(svg);
    expect(screen.queryByText("O")).not.toBeInTheDocument();
    expect(container.querySelector("line[stroke='#647181']")).toBeNull();

    fireEvent.mouseMove(svg, { clientX: xAt(2) });
    const forecastTooltip = screen.getByText("O").closest("div.absolute");
    expect(forecastTooltip).not.toBeNull();
    expect(forecastTooltip).toHaveTextContent("forecast");
    expect(forecastTooltip).toHaveTextContent("4,128.00");
    expect(forecastTooltip).toHaveTextContent("4,135.00");
    expect(forecastTooltip).toHaveTextContent("4,118.00");

    fireEvent.mouseMove(svg, { clientX: 0 });
    expect(screen.queryByText("O")).not.toBeInTheDocument();
  });
});
