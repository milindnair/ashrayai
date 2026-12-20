"use client";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { ShieldCheck, HeartHandshake, Users, ArrowRight, SunSnow, UserRound, Check, LockKeyhole, Globe2 } from "lucide-react";
import Brand from "@/components/Brand";
import { beginCognitoSignIn, isCognitoConfigured, isLocalPreviewAuthEnabled, saveSession } from "@/lib/auth";
import { useAuth } from "@/components/AuthProvider";
import { getMyProfile } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { toast } from "sonner";

const previewRoles = [
  { id: "citizen", label: "Citizen", detail: "Find a safe shelter or request help", icon: UserRound },
  { id: "volunteer", label: "Volunteer", detail: "Verify shelters and support field teams", icon: HeartHandshake },
  { id: "admin", label: "Admin", detail: "Coordinate shelters and rescue requests", icon: ShieldCheck },
];

function destination(role) {
  return role === "admin" ? "/admin" : role === "volunteer" ? "/volunteer" : "/citizen";
}

export default function LoginPage() {
  const [role, setRole] = useState("citizen");
  const [working, setWorking] = useState(false);
  const router = useRouter();
  const { user, loading, setUser } = useAuth();
  useEffect(() => { if (!loading && user) router.replace(destination(user.role)); }, [loading, user, router]);

  async function continueWithCognito() {
    setWorking(true);
    try { await beginCognitoSignIn(); }
    catch (error) { toast.error(error.message || "Could not start secure sign-in"); setWorking(false); }
  }

  async function enterPreview() {
    const previewUser = {
      user_id: `preview-${role}-local`,
      name: role === "admin" ? "Preview Administrator" : role === "volunteer" ? "Preview Volunteer" : "Preview Citizen",
      email: `${role}@preview.ashrayai.local`, role, groups: [role], is_preview: true,
    };
    saveSession(previewUser);
    setUser(previewUser);
    // Create the matching local profile row, just as Cognito sign-in syncs
    // a registered user record on first authentication.
    try { await getMyProfile(); } catch { /* local API can be started after the UI */ }
    router.replace(destination(role));
  }

  return <main className="login-page">
    <section className="login-left">
      <div className="relative z-10 flex h-full flex-col justify-between p-7 sm:p-10">
        <Brand light />
        <div className="max-w-md pb-8">
          <Badge variant="outline" className="border-white/20 bg-white/10 text-white"><SunSnow size={13}/> Winter response network</Badge>
          <h1 className="mt-6 text-4xl font-bold leading-[1.08] tracking-tight text-white sm:text-5xl">A safer night<br/>starts with <span className="text-[#efbd7d]">a shelter.</span></h1>
          <p className="mt-5 max-w-sm text-sm leading-6 text-white/75">One connected place to find verified shelter, ask for help and coordinate support during cold nights.</p>
          <div className="mt-9 flex flex-wrap items-center gap-5 text-xs text-white/70"><span className="flex items-center gap-2"><ShieldCheck size={15}/> Ground-verified</span><span className="flex items-center gap-2"><Users size={15}/> Community powered</span></div>
        </div>
        <p className="text-[10px] tracking-wide text-white/45">ASHRAYAI · WINTER RESPONSE NETWORK</p>
      </div>
    </section>
    <section className="login-right">
      <div className="w-full max-w-[430px]">
        <div className="mb-8 lg:hidden"><Brand/></div>
        <p className="eyebrow">WELCOME TO ASHRAYAI</p>
        <h2 className="mt-2 text-3xl font-bold tracking-tight text-[#203c32]">Sign in securely</h2>
        <p className="mt-2 text-sm leading-6 text-muted-foreground">Your account keeps your requests, shelter reservations and updates together.</p>
        {isCognitoConfigured ? <Card className="mt-7 border-[#e8e8e0] shadow-sm"><CardContent className="space-y-4 p-5">
          <div className="flex items-start gap-3 rounded-xl bg-[#f5f8f4] p-4"><span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-white text-primary shadow-sm"><LockKeyhole size={19}/></span><div><p className="text-sm font-semibold text-[#2b4337]">Amazon Cognito sign-in</p><p className="mt-1 text-xs leading-5 text-muted-foreground">Use your registered email or an identity provider enabled by your organization. Password recovery and verification are handled securely by Cognito.</p></div></div>
          <Button size="lg" variant="accent" className="w-full" onClick={continueWithCognito} disabled={working}>{working ? "Connecting securely…" : <>Continue to sign in <ArrowRight/></>}</Button>
          <p className="text-center text-[10px] leading-5 text-muted-foreground"><ShieldCheck size={12} className="mr-1 inline"/> Your role is assigned by your AshrayAI account. Selecting a role in the browser cannot grant administrator access.</p>
        </CardContent></Card> : isLocalPreviewAuthEnabled ? <Card className="mt-7 border-amber-200 shadow-sm"><CardContent className="space-y-5 p-5">
          <Badge variant="warning">Local role preview</Badge>
          <p className="text-xs leading-5 text-muted-foreground">Choose a role to preview the interface locally. This access is for development only and must not be enabled in a public deployment.</p>
          <div className="space-y-3">{previewRoles.map((item) => { const Icon = item.icon; const selected = role === item.id; return <button type="button" key={item.id} onClick={() => setRole(item.id)} aria-pressed={selected} className={`role-option ${selected ? "selected" : ""}`}><span className="role-icon"><Icon size={19}/></span><span className="min-w-0 flex-1 text-left"><b className="block text-sm text-[#263d33]">{item.label}</b><small className="mt-0.5 block text-xs text-[#848b83]">{item.detail}</small></span><span className={`grid h-5 w-5 place-items-center rounded-full border ${selected ? "border-primary bg-primary text-white" : "border-[#cbd1c8] bg-white"}`}>{selected && <Check size={12}/>}</span></button>; })}</div>
          <Button size="lg" variant="accent" className="w-full" onClick={enterPreview}>Open preview <ArrowRight/></Button>
        </CardContent></Card> : <Card className="mt-7"><CardContent className="p-5"><div className="flex items-center gap-3"><Globe2 className="text-primary"/><div><p className="text-sm font-semibold">Authentication is not configured</p><p className="mt-1 text-xs leading-5 text-muted-foreground">Add Cognito settings to frontend/.env.local, or enable local preview access for development.</p></div></div></CardContent></Card>}
        <p className="mt-5 text-center text-[10px] leading-5 text-[#9a9d95]">By continuing, you agree to use AshrayAI only to request or coordinate legitimate emergency assistance.</p>
      </div>
    </section>
  </main>;
}
