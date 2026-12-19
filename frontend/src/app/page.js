"use client";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { ShieldCheck, HeartHandshake, Users, ArrowRight, SunSnow, UserRound, Check } from "lucide-react";
import Brand from "@/components/Brand";
import { saveSession } from "@/lib/auth";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";

const roles = [
  { id: "citizen", label: "Citizen", detail: "Find a safe shelter or request help", icon: UserRound },
  { id: "volunteer", label: "Volunteer", detail: "Verify shelters and support field teams", icon: HeartHandshake },
  { id: "admin", label: "Admin", detail: "Coordinate shelters and rescue requests", icon: ShieldCheck },
];

export default function LoginPage() {
  const [role, setRole] = useState("citizen");
  const [name, setName] = useState("");
  const router = useRouter();
  function enter(e) {
    e?.preventDefault();
    const user = { user_id: `${role}-${(name.trim() || "demo-user").toLowerCase().replace(/[^a-z0-9]+/g, "-")}`, name: name.trim() || "Demo User", role };
    saveSession(user);
    router.push(role === "citizen" ? "/citizen" : `/${role}`);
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
        <p className="text-[10px] tracking-wide text-white/45">ASHRAYAI · WINTER RESPONSE DEMO</p>
      </div>
    </section>
    <section className="login-right">
      <form onSubmit={enter} className="w-full max-w-[430px]">
        <div className="mb-8 lg:hidden"><Brand/></div>
        <p className="eyebrow">WELCOME TO ASHRAYAI</p>
        <h2 className="mt-2 text-3xl font-bold tracking-tight text-[#203c32]">Sign in to continue</h2>
        <p className="mt-2 text-sm leading-6 text-muted-foreground">Choose how you are using AshrayAI today.</p>
        <Card className="mt-7 border-[#e8e8e0] shadow-sm">
          <CardContent className="space-y-5 p-5">
            <div className="space-y-2"><Label htmlFor="display-name">Your name</Label><Input id="display-name" value={name} onChange={(e) => setName(e.target.value)} placeholder="Enter your name" autoComplete="name" /></div>
            <div className="space-y-3"><Label>Continue as</Label>
              {roles.map((r) => { const Icon = r.icon; const selected = role === r.id; return <button type="button" key={r.id} onClick={() => setRole(r.id)} aria-pressed={selected} className={`role-option ${selected ? "selected" : ""}`}>
                <span className="role-icon"><Icon size={19}/></span>
                <span className="min-w-0 flex-1 text-left"><b className="block text-sm text-[#263d33]">{r.label}</b><small className="mt-0.5 block text-xs text-[#848b83]">{r.detail}</small></span>
                <span className={`grid h-5 w-5 place-items-center rounded-full border ${selected ? "border-primary bg-primary text-white" : "border-[#cbd1c8] bg-white"}`}>{selected && <Check size={12}/>}</span>
              </button>; })}
            </div>
            <Button type="submit" size="lg" variant="accent" className="w-full">Continue <ArrowRight/></Button>
          </CardContent>
        </Card>
        <p className="mt-4 flex items-start gap-2 text-center text-[10px] leading-5 text-[#9a9d95]"><ShieldCheck size={13} className="mt-1 shrink-0"/> Demo sign-in only. Add Amazon Cognito or your identity provider before production use.</p>
      </form>
    </section>
  </main>;
}
