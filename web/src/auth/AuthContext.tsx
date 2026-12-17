import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

import { api, getToken, setToken } from "../lib/api";

type AuthStatus = "checking" | "authenticated" | "anonymous";

interface AuthContextValue {
  status: AuthStatus;
  token: string | null;
  authRequired: boolean;
  login: (token: string) => Promise<void>;
  logout: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setLocalToken] = useState<string | null>(() => getToken());
  const [status, setStatus] = useState<AuthStatus>("checking");
  const [authRequired, setAuthRequired] = useState(true);

  useEffect(() => {
    let cancelled = false;
    api
      .me()
      .then((session) => {
        if (cancelled) return;
        setAuthRequired(session.auth_required !== false);
        setStatus("authenticated");
      })
      .catch((error: { status?: number }) => {
        if (cancelled) return;
        if (error.status === 401) {
          setToken(null);
          setLocalToken(null);
          setAuthRequired(true);
          setStatus("anonymous");
        } else if (token) {
          // The API is unreachable but the token is still present. Let the
          // shell load and show its own connection error rather than looping
          // back to the login screen.
          setAuthRequired(true);
          setStatus("authenticated");
        } else {
          setAuthRequired(true);
          setStatus("anonymous");
        }
      });
    return () => {
      cancelled = true;
    };
  }, [token]);

  useEffect(
    () =>
      api.onUnauthorized(() => {
        setLocalToken(null);
        setStatus("anonymous");
      }),
    [],
  );

  const login = useCallback(async (value: string) => {
    await api.login(value);
    setToken(value);
    setLocalToken(value);
    setStatus("authenticated");
  }, []);

  const logout = useCallback(() => {
    setToken(null);
    setLocalToken(null);
    setStatus("anonymous");
  }, []);

  const value = useMemo(
    () => ({ status, token, authRequired, login, logout }),
    [status, token, authRequired, login, logout],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used inside AuthProvider");
  return context;
}
