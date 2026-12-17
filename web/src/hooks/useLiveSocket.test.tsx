import { act, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { LiveProvider, useLive } from "./useLiveSocket";

class FakeWebSocket {
  static readonly CONNECTING = 0;
  static readonly OPEN = 1;
  static readonly CLOSING = 2;
  static readonly CLOSED = 3;
  static instances: FakeWebSocket[] = [];

  readyState = FakeWebSocket.CONNECTING;
  sent: string[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((event: { data: string }) => void) | null = null;
  onclose: ((event: { code: number }) => void) | null = null;
  onerror: (() => void) | null = null;

  constructor(readonly url: string) {
    FakeWebSocket.instances.push(this);
  }

  send(payload: string) {
    this.sent.push(payload);
  }

  close(code = 1000) {
    this.readyState = FakeWebSocket.CLOSED;
    this.onclose?.({ code });
  }
}

function Probe() {
  const { status } = useLive();
  return <div data-testid="live-status">{status}</div>;
}

describe("LiveProvider", () => {
  afterEach(() => {
    FakeWebSocket.instances = [];
  });

  it("connects without sending an auth frame when no token is required", async () => {
    vi.stubGlobal("WebSocket", FakeWebSocket as unknown as typeof WebSocket);

    render(
      <LiveProvider token={null}>
        <Probe />
      </LiveProvider>,
    );

    const socket = FakeWebSocket.instances[0];
    expect(socket.url).toContain("/api/v1/ws");
    act(() => {
      socket.onopen?.();
    });
    expect(socket.sent).toEqual([]);
    act(() => {
      socket.onmessage?.({ data: JSON.stringify({ type: "hello", auth_required: false }) });
    });
    await waitFor(() => {
      expect(screen.getByTestId("live-status")).toHaveTextContent("open");
    });
  });

  it("sends the auth frame first when a token is present", () => {
    vi.stubGlobal("WebSocket", FakeWebSocket as unknown as typeof WebSocket);

    render(
      <LiveProvider token="abc123">
        <Probe />
      </LiveProvider>,
    );

    const socket = FakeWebSocket.instances[0];
    act(() => {
      socket.onopen?.();
    });
    expect(socket.sent).toEqual([JSON.stringify({ type: "auth", token: "abc123" })]);
  });
});
