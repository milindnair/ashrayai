"use client";
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { usePathname } from "next/navigation";
import { Hub } from "aws-amplify/utils";
import { fetchAuthSession, getCurrentUser } from "aws-amplify/auth";
import {
  clearSession, configureCognito, getRoleFromGroups, getSession, isCognitoConfigured,
  isLocalPreviewAuthEnabled, saveSession,
} from "@/lib/auth";
import AshrayLoader from "@/components/AshrayLoader";
import { toast } from "sonner";

const AuthContext = createContext(null);
const API = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

function cleanDisplayName(value) {
  const name = String(value || "").trim();
  const compact = name.toLowerCase().replace(/[^a-z0-9]/g, "");
  if (!name || ["ashrayaiuser", "ashrayai"].includes(compact)) return "";
  return name;
}

function routeProfile(profile, fallback) {
  const groups = profile?.cognito_groups?.length ? profile.cognito_groups : (fallback.groups || []);
  const groupRole = getRoleFromGroups(groups);
  const displayName = cleanDisplayName(profile?.display_name) || cleanDisplayName(fallback.name)
    || String(profile?.email || fallback.email || "").split("@", 1)[0]
    || fallback.username || "Your profile";
  return {
    ...fallback,
    ...(profile || {}),
    user_id: fallback.user_id,
    name: displayName,
    role: groupRole || profile?.role || fallback.role || "citizen",
    groups,
    email: fallback.email || profile?.email || "",
    is_preview: fallback.is_preview,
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
          name: idClaims.name || idClaims.preferred_username || [idClaims.given_name, idClaims.family_name].filter(Boolean).join(" ") || String(idClaims.email || "").split("@", 1)[0] || cognitoUser.username,
          email: idClaims.email || "",
          role: getRoleFromGroups(groups),
          groups,
          is_preview: false,
        };
        const bearer = session.tokens?.accessToken?.toString();
        let profile = null;
        if (bearer) {
          try {
            const response = await fetch(`${API}/api/profile/me`, { headers: { Authorization: `Bearer ${bearer}` }, cache: "no-store" });
            if (!response.ok) {
              let detail = "Your account could not be provisioned. Check the backend Cognito and DynamoDB permissions.";
              try { const body = await response.json(); detail = body.detail || detail; } catch { /* response body may be empty */ }
              const syncError = new Error(detail);
              syncError.code = "PROFILE_SYNC_FAILED";
              throw syncError;
            }
            profile = await response.json();
          } catch (error) {
            if (error?.code === "PROFILE_SYNC_FAILED") throw error;
            const syncError = new Error("Could not connect to AshrayAI to finish setting up your account.");
            syncError.code = "PROFILE_SYNC_FAILED";
            throw syncError;
          }
        } else {
          const syncError = new Error("No valid sign-in token is available. Please sign in again.");
          syncError.code = "PROFILE_SYNC_FAILED";
          throw syncError;
        }
        const next = routeProfile(profile, fallback);
        saveSession(next);
        setUser(next);
        return next;
      } catch (error) {
        clearSession();
        setUser(null);
        if (error?.code === "PROFILE_SYNC_FAILED") toast.error(error.message, { duration: 6500 });
        return null;
      }
    }
    if (isLocalPreviewAuthEnabled) {
      const preview = getSession();
      setUser(preview?.is_preview ? preview : null);
      return preview?.is_preview ? preview : null;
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
    if (path.startsWith("/volunteer") && user.role !== "volunteer") {
      window.location.replace(user.role === "admin" ? "/admin" : "/citizen");
      return;
    }
  }, [loading, path, user]);

  if (path && path !== "/" && path !== "/auth/callback" && (loading || !user || (path.startsWith("/admin") && user.role !== "admin") || (path.startsWith("/volunteer") && user.role !== "volunteer"))) {
    return <main className="app-screen min-h-screen"><AshrayLoader label="Securing your AshrayAI session" /></main>;
  }
  return children;
}
