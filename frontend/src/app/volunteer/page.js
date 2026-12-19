"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { ArrowLeft, Camera, ClipboardCheck, MapPin, QrCode, ShieldCheck } from "lucide-react";
import Brand from "@/components/Brand";
import { getSession, clearSession } from "@/lib/auth";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";

export default function VolunteerHome() {
  const [user, setUser] = useState(null); useEffect(() => setUser(getSession()), []);
  return <main className="app-screen min-h-screen p-5"><header className="flex items-center justify-between"><Brand/><Button variant="ghost" size="sm" className="text-rose-700" onClick={() => { clearSession(); window.location.href = "/"; }}>Sign out</Button></header>
    <Badge className="mt-8" variant="secondary">VOLUNTEER FIELD MODE</Badge><h1 className="mt-3 text-2xl font-bold text-[#203c32]">Hello{user?.name ? `, ${user.name}` : " there"}.</h1><p className="mt-2 text-sm text-muted-foreground">Your field tools will help keep shelter information current.</p>
    <div className="mt-6 grid grid-cols-2 gap-3"><Card><CardContent className="p-4"><ClipboardCheck size={20} className="text-primary"/><b className="mt-3 block text-sm text-[#34483b]">My tasks</b><span className="mt-1 block text-[10px] text-muted-foreground">Verification queue</span></CardContent></Card><Card><CardContent className="p-4"><QrCode size={20} className="text-primary"/><b className="mt-3 block text-sm text-[#34483b]">Scan shelter QR</b><span className="mt-1 block text-[10px] text-muted-foreground">Open field verification</span></CardContent></Card></div>
    <Button asChild variant="outline" className="mt-5 h-auto w-full justify-start p-4"><Link href="/citizen/explore"><MapPin className="text-primary"/><span className="flex-1 text-left"><b className="block text-sm text-[#374b3e]">Shelter map</b><small className="text-[10px] text-muted-foreground">View registered shelters</small></span><ArrowLeft size={16} className="rotate-180 text-muted-foreground"/></Link></Button>
    <Card className="mt-5 border-0 bg-[#173e32] text-white"><CardContent className="p-4"><div className="flex items-center gap-2"><ShieldCheck size={17}/><b className="text-sm">Next build step</b></div><p className="mt-2 text-xs leading-5 text-white/70">This starter includes the volunteer role entry. Task assignment, QR verification and evidence review are not part of this citizen-flow implementation yet.</p></CardContent></Card>
  </main>;
}
