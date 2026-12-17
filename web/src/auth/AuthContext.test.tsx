import { render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { AuthProvider, useAuth } from "./AuthContext";
import { jsonResponse } from "../test/helpers";

function Probe() {
  const { status, token, authRequired } = useAuth();
  return <div data-testid="auth-state">{`${status}:${token ?? "none"}:${String(authRequired)}`}</div>;
}

function fetchMock(handler: (url: string, init?: RequestInit) => Response) {
  const mock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
    return handler(url, init);
  });
  vi.stubGlobal("fetch", mock);
  return mock;
}

describe("AuthProvider", () => {
  it("enters the console without a token when the backend disables auth", async () => {
    const mock = fetchMock(() =>
      jsonResponse({
        authenticated: true,
        auth_required: false,
        mode: "dry-run",
        token_file: "state/dashboard_token.txt",
      }),
    );

    render(
      <AuthProvider>
        <Probe />
      </AuthProvider>,
    );

    expect(await screen.findByTestId("auth-state")).toHaveTextContent("authenticated:none:false");
    const [, init] = mock.mock.calls[0];
    const headers = (init?.headers ?? {}) as Record<string, string>;
    expect(headers.Authorization).toBeUndefined();
  });

  it("stays anonymous and asks for the token when the backend requires auth", async () => {
    fetchMock(() =>
      jsonResponse(
        { error: { code: "unauthorized", message: "a valid dashboard bearer token is required" } },
        401,
      ),
    );

    render(
      <AuthProvider>
        <Probe />
      </AuthProvider>,
    );

    await waitFor(() => {
      expect(screen.getByTestId("auth-state")).toHaveTextContent("anonymous:none:true");
    });
  });
});
