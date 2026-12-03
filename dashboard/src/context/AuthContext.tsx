import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { ApiError, apiClient, setUnauthorizedHandler } from "../api/client";
import type { UserProfile } from "../types/api";

interface AuthContextValue {
  token: string | null;
  user: UserProfile | null;
  loading: boolean;
  login: (username: string, password: string) => Promise<void>;
  logout: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);
const TOKEN_KEY = "chahia_stockflow_token";

export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(() => sessionStorage.getItem(TOKEN_KEY));
  const [user, setUser] = useState<UserProfile | null>(null);
  const [loading, setLoading] = useState<boolean>(Boolean(token));
  const skipNextEffectRef = useRef(false);

  const logout = useCallback(() => {
    const curToken = sessionStorage.getItem(TOKEN_KEY);
    if (curToken) {
      void apiClient.logout(curToken);
    }
    sessionStorage.removeItem(TOKEN_KEY);
    setToken(null);
    setUser(null);
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(logout);
    return () => setUnauthorizedHandler(null);
  }, [logout]);

  useEffect(() => {
    if (!token) {
      setUser(null);
      setLoading(false);
      return;
    }
    if (skipNextEffectRef.current) {
      skipNextEffectRef.current = false;
      return;
    }
    let cancelled = false;
    setLoading(true);
    apiClient
      .me(token)
      .then((profile) => {
        if (!cancelled) setUser(profile);
      })
      .catch((err) => {
        if (cancelled) return;
        // Clear token only on auth rejection; keep session during transient restarts
        if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
          sessionStorage.removeItem(TOKEN_KEY);
          setToken(null);
          setUser(null);
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [token]);

  const login = async (username: string, password: string) => {
    const tok = await apiClient.login(username, password);
    const profile = await apiClient.me(tok.access_token);
    if (profile.role_name === "worker") {
      await apiClient.logout(tok.access_token);
      throw new Error(
        "Cet espace est réservé au Chef de Dépôt et aux Administrateurs. Utilisez l'application mobile magasinier."
      );
    }
    skipNextEffectRef.current = true;
    sessionStorage.setItem(TOKEN_KEY, tok.access_token);
    setToken(tok.access_token);
    setUser(profile);
  };

  return (
    <AuthContext.Provider value={{ token, user, loading, login, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
