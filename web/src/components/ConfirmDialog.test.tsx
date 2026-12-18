import { fireEvent, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { ConfirmDialog } from "./ConfirmDialog";
import { renderWithProviders } from "../test/helpers";

function dialogProps(overrides: Partial<Parameters<typeof ConfirmDialog>[0]> = {}) {
  return {
    open: true,
    title: "Close every bot position",
    description: "This sends real market orders on the demo account.",
    confirmLabel: "Send close orders",
    tone: "danger" as const,
    requireText: "CLOSE ALL",
    busy: false,
    onConfirm: vi.fn(),
    onCancel: vi.fn(),
    ...overrides,
  };
}

describe("ConfirmDialog", () => {
  it("requires the exact typed phrase before confirming", async () => {
    const props = dialogProps();
    renderWithProviders(<ConfirmDialog {...props} />);

    const dialog = screen.getByRole("dialog");
    const confirm = screen.getByRole("button", { name: "Send close orders" });
    expect(confirm).toBeDisabled();
    expect(dialog).toHaveAttribute("aria-modal", "true");
    expect(dialog).toHaveAttribute("aria-labelledby", "confirm-title");
    expect(dialog).toHaveAttribute("aria-describedby", "confirm-description");

    const input = screen.getByRole("textbox");
    fireEvent.change(input, { target: { value: "close all" } });
    expect(confirm).toBeDisabled();
    fireEvent.change(input, { target: { value: "CLOSE ALL " } });
    expect(confirm).toBeEnabled();

    fireEvent.click(confirm);
    expect(props.onConfirm).toHaveBeenCalledTimes(1);
    expect(props.onCancel).not.toHaveBeenCalled();
  });

  it("cancels from the button, backdrop or Escape when not busy", () => {
    const props = dialogProps({ requireText: undefined });
    renderWithProviders(<ConfirmDialog {...props} />);

    const confirm = screen.getByRole("button", { name: "Send close orders" });
    expect(confirm).toBeEnabled();

    const dialog = screen.getByRole("dialog");
    fireEvent.mouseDown(dialog.parentElement as HTMLElement);
    expect(props.onCancel).toHaveBeenCalledTimes(1);

    fireEvent.keyDown(window, { key: "Escape" });
    expect(props.onCancel).toHaveBeenCalledTimes(2);

    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(props.onCancel).toHaveBeenCalledTimes(3);
    fireEvent.click(screen.getByRole("button", { name: "Close dialog" }));
    expect(props.onCancel).toHaveBeenCalledTimes(4);
  });

  it("locks every dismissal path while busy", () => {
    const props = dialogProps({ busy: true });
    renderWithProviders(<ConfirmDialog {...props} />);

    expect(screen.getByRole("button", { name: "Working…" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Cancel" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Close dialog" })).toBeDisabled();
    expect(screen.getByRole("textbox")).toBeDisabled();

    fireEvent.keyDown(window, { key: "Escape" });
    fireEvent.mouseDown(screen.getByRole("dialog").parentElement as HTMLElement);
    expect(props.onCancel).not.toHaveBeenCalled();
    expect(props.onConfirm).not.toHaveBeenCalled();
  });

  it("renders nothing while closed and clears the typed phrase on reopen", () => {
    const props = dialogProps();
    const { rerender } = renderWithProviders(<ConfirmDialog {...props} open={false} />);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    rerender(<ConfirmDialog {...props} open />);
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "CLOSE ALL" } });
    expect(screen.getByRole("button", { name: "Send close orders" })).toBeEnabled();

    rerender(<ConfirmDialog {...props} open={false} />);
    rerender(<ConfirmDialog {...props} open />);
    expect(screen.getByRole("textbox")).toHaveValue("");
    expect(screen.getByRole("button", { name: "Send close orders" })).toBeDisabled();
  });
});
