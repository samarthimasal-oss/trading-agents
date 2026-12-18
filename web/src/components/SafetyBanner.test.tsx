import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import { SafetyBanner } from "./SafetyBanner";

describe("SafetyBanner", () => {
  it("states that the system is paper-only and links to the gate evidence", () => {
    render(
      <MemoryRouter>
        <SafetyBanner />
      </MemoryRouter>,
    );

    expect(screen.getByText(/Paper supervision only/)).toHaveTextContent(
      "Paper supervision only \u00b7 no engine promoted",
    );
    expect(
      screen.getByText(
        "Walk-forward failed 7 of 9 gates on 2026-11-12. The native EA stays in PAPER; live starts are refused.",
      ),
    ).toBeInTheDocument();

    const link = screen.getByRole("link", { name: "Read the evidence" });
    expect(link).toHaveAttribute("href", "/backtests");
  });
});
