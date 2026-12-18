import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ToastProvider, useToast } from "./Toast";

type Tone = "success" | "error" | "info";

function Pusher({ tone, title, detail }: { tone: Tone; title: string; detail?: string }) {
  const toast = useToast();
  return (
    <button type="button" onClick={() => toast.push(tone, title, detail)}>
      Push
    </button>
  );
}

function Burst() {
  const toast = useToast();
  return (
    <button
      type="button"
      onClick={() => {
        for (let index = 1; index <= 5; index += 1) {
          toast.push("info", `toast ${index}`);
        }
      }}
    >
      Burst
    </button>
  );
}

function OutsideProvider() {
  useToast();
  return null;
}

describe("ToastProvider", () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it("shows children and dismisses a toast manually", () => {
    render(
      <ToastProvider>
        <Pusher tone="success" title="Saved" detail="Settings updated" />
        <p>page content</p>
      </ToastProvider>,
    );

    expect(screen.getByText("page content")).toBeInTheDocument();
    expect(screen.queryByRole("status")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Push" }));

    const toast = screen.getByRole("status");
    expect(toast).toHaveTextContent("Saved");
    expect(toast).toHaveTextContent("Settings updated");

    fireEvent.click(screen.getByRole("button", { name: "Dismiss notification" }));
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });

  it("auto-dismisses success/info after 5.5s and errors after 9s", () => {
    vi.useFakeTimers();

    const { rerender } = render(
      <ToastProvider>
        <Pusher tone="success" title="Done" />
      </ToastProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Push" }));
    expect(screen.getByRole("status")).toHaveTextContent("Done");

    act(() => {
      vi.advanceTimersByTime(5499);
    });
    expect(screen.getByRole("status")).toBeInTheDocument();
    act(() => {
      vi.advanceTimersByTime(1);
    });
    expect(screen.queryByRole("status")).not.toBeInTheDocument();

    rerender(
      <ToastProvider>
        <Pusher tone="error" title="Failed" detail="HTTP 503" />
      </ToastProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Push" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Failed");
    expect(screen.getByRole("alert")).toHaveTextContent("HTTP 503");

    act(() => {
      vi.advanceTimersByTime(5500);
    });
    expect(screen.getByRole("alert")).toBeInTheDocument();
    act(() => {
      vi.advanceTimersByTime(3500);
    });
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();

    rerender(
      <ToastProvider>
        <Pusher tone="info" title="Heads up" />
      </ToastProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Push" }));
    expect(screen.getByRole("status")).toHaveTextContent("Heads up");
    act(() => {
      vi.advanceTimersByTime(5500);
    });
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });

  it("caps the stack at four toasts and keeps the newest ones", () => {
    vi.useFakeTimers();

    render(
      <ToastProvider>
        <Burst />
      </ToastProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Burst" }));

    expect(screen.getAllByRole("status")).toHaveLength(4);
    expect(screen.queryByText("toast 1")).not.toBeInTheDocument();
    for (const title of ["toast 2", "toast 3", "toast 4", "toast 5"]) {
      expect(screen.getByText(title)).toBeInTheDocument();
    }

    act(() => {
      vi.advanceTimersByTime(5500);
    });
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });

  it("throws when useToast is called outside the provider", () => {
    const consoleError = vi.spyOn(console, "error").mockImplementation(() => {});

    expect(() => render(<OutsideProvider />)).toThrow("useToast must be used inside ToastProvider");
    consoleError.mockRestore();
  });
});
