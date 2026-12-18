import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";

import { jsonResponse } from "../test/helpers";
import { useSymbols } from "./useSymbols";

function wrapperFor(client: QueryClient) {
  return function Wrapper({ children }: { children: ReactNode }) {
    return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  };
}

function newClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: false } } });
}

describe("useSymbols", () => {
  it("returns fallbacks while loading, then configured symbols, default, fallbacks", async () => {
    const pending: { resolve?: (value: Response) => void } = {};
    const fetchMock = vi.fn(
      () =>
        new Promise<Response>((resolve) => {
          pending.resolve = resolve;
        }),
    );
    vi.stubGlobal("fetch", fetchMock);
    const client = newClient();

    const { result } = renderHook(() => useSymbols(), { wrapper: wrapperFor(client) });

    expect(result.current).toEqual(["XAUUSD", "EURUSD", "GBPUSD"]);

    pending.resolve?.(
      jsonResponse({
        settings: { trading: { symbol: "usdjpy", symbols: ["eurusd", "gbpusd"] } },
        meta: {},
      }),
    );

    await waitFor(() =>
      expect(result.current).toEqual(["EURUSD", "GBPUSD", "USDJPY", "XAUUSD"]),
    );
    expect(fetchMock).toHaveBeenCalledWith("/api/v1/settings", expect.objectContaining({
      method: "GET",
    }));
  });

  it("normalises, dedupes and filters configured symbols and falls back on blank defaults", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        jsonResponse({
          settings: {
            trading: {
              symbol: "   ",
              symbols: [" eurusd ", "EURUSD", "", null, 42, "gbpusd", " xauusd "],
            },
          },
          meta: {},
        }),
      ),
    );
    const client = newClient();

    const { result } = renderHook(() => useSymbols(), { wrapper: wrapperFor(client) });

    await waitFor(() =>
      expect(result.current).toEqual(["EURUSD", "GBPUSD", "XAUUSD"]),
    );
    expect(result.current).not.toContain("");
    expect(result.current).not.toContain("NULL");
    expect(result.current).not.toContain("42");
  });

  it("ignores non-array symbol settings and keeps a custom default symbol", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        jsonResponse({
          settings: { trading: { symbol: " usdjpy ", symbols: "eurusd" } },
          meta: {},
        }),
      ),
    );
    const client = newClient();

    const { result } = renderHook(() => useSymbols(), { wrapper: wrapperFor(client) });

    await waitFor(() =>
      expect(result.current).toEqual(["USDJPY", "XAUUSD", "EURUSD", "GBPUSD"]),
    );
  });
});
