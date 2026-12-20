"use client";
import { useEffect } from "react";
import { useRouter } from "next/navigation";
import AshrayLoader from "@/components/AshrayLoader";
import { useAuth } from "@/components/AuthProvider";

export default function AuthCallbackPage() {
  const router = useRouter();
  const { user, loading, refresh } = useAuth();
  useEffect(() => {
    let active = true;
    (async () => {
      const next = user || await refresh();
      if (!active) return;
      if (next) router.replace(next.role === "admin" ? "/admin" : next.role === "volunteer" ? "/volunteer" : "/citizen");
      else if (!loading) router.replace("/");
    })();
    return () => { active = false; };
  }, [user, loading, refresh, router]);
  return <main className="app-screen min-h-screen"><AshrayLoader label="Completing secure sign-in" /></main>;
}
