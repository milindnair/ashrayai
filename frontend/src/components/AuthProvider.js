"use client";
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { usePathname } from "next/navigation";
import { Hub } from "aws-amplify/utils";
import { fetchAuthSession, getCurrentUser } from "aws-amplify/auth";
import {
  clearSession, configureCognito, getRoleFromGroups, getSession, isCognitoConfigured,
  isDemoAuthEnabled, saveSession,
} from "@/lib/auth";
import AshrayLoader from "@/components/AshrayLoader";

const AuthContext = createContext(null);
const API = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

function routeProfile(profile, fallback) {
  return {
    ...fallback,
    ...(profile || {}),
    user_id: fallback.user_id,
    name: profile?.display_name || fallback.name,
    role: fallback.role,
    email: fallback.email || profile?.email || "",
    is_demo: fallback.is_demo,
  };
}

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    if (isCognitoConfigured) {
      configureCognito();
      try {
        const [cognitoUser, session] = await Promise.all([getCurrentUser(), fetchAuthSession()]);
        const idClaims = session.tokens?.idToken?.payload || {};
        const accessClaims = session.tokens?.accessToken?.payload || {};
        const groups = idClaims["cognito:groups"] || accessClaims["cognito:groups"] || [];
        const fallback = {
          user_id: idClaims.sub || cognitoUser.userId,
          username: cognitoUser.username,
          name: idClaims.name || idClaims.preferred_username || idClaims.email || cognitoUser.username,
          email: idClaims.email || "",
          role: getRoleFromGroups(groups),
          groups,
          is_demo: false,
        };
        const bearer = session.tokens?.accessToken?.toString();
        let profile = null;
        if (bearer) {
          try {
            const response = await fetch(`${API}/api/profile/me`, { headers: { Authorization: `Bearer ${bearer}` }, cache: "no-store" });
            if (response.ok) profile = await response.json();
          } catch { /* Profile sync can retry when the user opens Profile. */ }
        }
        const next = routeProfile(profile, fallback);
        saveSession(next);
        setUser(next);
        return next;
      } catch {
        clearSession();
        setUser(null);
        return null;
      }
    }
    if (isDemoAuthEnabled) {
      const demo = getSession();
      setUser(demo?.is_demo ? demo : null);
      return demo?.is_demo ? demo : null;
    }
    setUser(null);
    return null;
  }, []);

  useEffect(() => {
    if (isCognitoConfigured) configureCognito();
    refresh().finally(() => setLoading(false));
    const stop = Hub.listen("auth", ({ payload }) => {
      if (["signedIn", "signInWithRedirect", "tokenRefresh"].includes(payload?.event)) {
        refresh().finally(() => setLoading(false));
      }
      if (payload?.event === "signedOut") {
        clearSession();
        setUser(null);
      }
    });
    return () => stop();
  }, [refresh]);

  const value = useMemo(() => ({ user, loading, refresh, setUser }), [user, loading, refresh]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used within AuthProvider");
  return context;
}

export function AuthGate({ children }) {
  const { user, loading } = useAuth();
  const path = usePathname();
  useEffect(() => {
    if (loading || !path || path === "/" || path === "/auth/callback") return;
    if (!user) {
      window.location.replace("/");
      return;
    }
    if (path.startsWith("/admin") && user.role !== "admin") {
      window.location.replace(user.role === "volunteer" ? "/volunteer" : "/citizen");
      return;
    }
    if (path.startsWith("/volunteer") && !["volunteer", "admin"].includes(user.role)) {
      window.location.replace("/citizen");
      return;
    }
  }, [loading, path, user]);

  if (path && path !== "/" && path !== "/auth/callback" && (loading || !user || (path.startsWith("/admin") && user.role !== "admin") || (path.startsWith("/volunteer") && !["volunteer", "admin"].includes(user.role)))) {
    return <main className="app-screen min-h-screen"><AshrayLoader label="Securing your AshrayAI session" /></main>;
  }
  return children;
}
