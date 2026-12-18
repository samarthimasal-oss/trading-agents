import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import {
  Badge,
  EmptyState,
  ErrorNote,
  KeyValue,
  LoadingBlock,
  Panel,
  PanelHeader,
  StatusDot,
} from "./Panel";

describe("dashboard primitives", () => {
  it("Panel renders a section with extra classes and id", () => {
    const { container } = render(
      <Panel className="p-4" id="summary">
        body
      </Panel>,
    );

    const section = container.querySelector("section");
    expect(section).not.toBeNull();
    expect(section).toHaveClass("panel", "p-4");
    expect(section).toHaveAttribute("id", "summary");
    expect(screen.getByText("body")).toBeInTheDocument();
  });

  it("PanelHeader renders eyebrow, title, action and danger styling", () => {
    const { rerender } = render(
      <PanelHeader
        title="Open positions"
        eyebrow="MT5"
        action={<button type="button">Refresh</button>}
      />,
    );

    expect(screen.getByRole("heading", { name: "Open positions", level: 2 })).toBeInTheDocument();
    expect(screen.getByText("MT5")).toHaveClass("eyebrow");
    expect(screen.getByRole("button", { name: "Refresh" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2 })).not.toHaveClass("text-signal-down");

    rerender(<PanelHeader title="Broken feed" danger />);

    const heading = screen.getByRole("heading", { name: "Broken feed", level: 2 });
    expect(heading).toHaveClass("text-signal-down");
    expect(screen.queryByText("MT5")).not.toBeInTheDocument();
  });

  it("StatusDot uses the tone colour and is hidden from assistive tech", () => {
    const tones = [
      ["ok", "bg-signal-up"],
      ["warn", "bg-signal-warn"],
      ["bad", "bg-signal-down"],
      ["idle", "bg-mist-600"],
      ["gold", "bg-gold-400"],
    ] as const;

    for (const [tone, color] of tones) {
      const { container, unmount } = render(<StatusDot tone={tone} />);
      const dot = container.firstElementChild;
      expect(dot).toHaveClass(color);
      expect(dot).toHaveAttribute("aria-hidden", "true");
      unmount();
    }
  });

  it("Badge defaults to idle and supports every tone", () => {
    const { rerender } = render(<Badge>default</Badge>);
    expect(screen.getByText("default")).toHaveClass("badge", "badge-idle");

    rerender(<Badge tone="ok">healthy</Badge>);
    expect(screen.getByText("healthy")).toHaveClass("badge", "badge-ok");

    rerender(<Badge tone="warn">thin</Badge>);
    expect(screen.getByText("thin")).toHaveClass("badge", "badge-warn");

    rerender(<Badge tone="bad">halted</Badge>);
    expect(screen.getByText("halted")).toHaveClass("badge", "badge-bad");

    rerender(<Badge tone="gold">forecast</Badge>);
    expect(screen.getByText("forecast")).toHaveClass("badge", "badge-gold");
  });

  it("EmptyState renders optional detail and icon", () => {
    const { rerender, container } = render(
      <EmptyState
        title="No rows"
        detail="Nothing was recorded yet."
        icon={<svg data-testid="empty-icon" aria-hidden />}
      />,
    );

    expect(screen.getByText("No rows")).toBeInTheDocument();
    expect(screen.getByText("Nothing was recorded yet.")).toBeInTheDocument();
    expect(screen.getByTestId("empty-icon")).toBeInTheDocument();

    rerender(<EmptyState title="No rows" />);
    expect(container.querySelector("svg")).toBeNull();
    expect(screen.queryByText("Nothing was recorded yet.")).not.toBeInTheDocument();
  });

  it("ErrorNote is an alert with optional detail", () => {
    const { rerender } = render(<ErrorNote title="Request failed" detail="HTTP 503" />);
    const alert = screen.getByRole("alert");
    expect(alert).toHaveTextContent("Request failed");
    expect(alert).toHaveTextContent("HTTP 503");

    rerender(<ErrorNote title="Request failed" />);
    expect(screen.getByRole("alert")).toHaveTextContent("Request failed");
    expect(screen.getByRole("alert")).not.toHaveTextContent("HTTP 503");
  });

  it("LoadingBlock exposes a status role with a default or custom label", () => {
    const { rerender } = render(<LoadingBlock />);
    expect(screen.getByRole("status")).toHaveTextContent("Loading");

    rerender(<LoadingBlock label="Reading bars" />);
    expect(screen.getByRole("status")).toHaveTextContent("Reading bars");
  });

  it("KeyValue renders a label and arbitrary value content", () => {
    const { rerender } = render(<KeyValue label="Equity" value="$100,149.78" />);
    expect(screen.getByText("Equity")).toHaveClass("label");
    expect(screen.getByText("$100,149.78")).toHaveClass("text-mist-100");

    rerender(
      <KeyValue
        label="Status"
        value={<span>Pending</span>}
        tone="text-signal-up"
      />,
    );
    expect(screen.getByText("Pending").parentElement).toHaveClass("text-signal-up");
  });
});
