"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowLeft, ClipboardList, Database, MapPin, ShieldCheck, Users } from "lucide-react";
import Brand from "@/components/Brand";
import { getSession, clearSession } from "@/lib/auth";
import { getShelters, getRequests } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";

export default function AdminHome() {
  const [user, setUser] = useState(null); const [shelters, setShelters] = useState(0); const [requests, setRequests] = useState(0);
  useEffect(() => { setUser(getSession()); getShelters().then((d) => setShelters((d.items || []).length)).catch(() => {}); getRequests("all").then((d) => setRequests((d.items || []).length)).catch(() => {}); }, []);
  return <main className="app-screen min-h-screen p-5"><header className="flex items-center justify-between"><Brand/><Button variant="ghost" size="sm" className="text-rose-700" onClick={() => { clearSession(); window.location.href = "/"; }}>Sign out</Button></header>
    <Badge variant="secondary" className="mt-8">ADMIN WORKSPACE</Badge><h1 className="mt-3 text-2xl font-bold text-[#203c32]">Control room</h1><p className="mt-2 text-sm text-muted-foreground">Welcome{user?.name ? `, ${user.name}` : ""}. Operations overview.</p>
    <div className="mt-6 grid grid-cols-2 gap-3"><Card><CardContent className="p-4"><MapPin size={18} className="text-primary"/><b className="mt-3 block text-2xl text-[#30473a]">{shelters}</b><span className="text-[10px] text-muted-foreground">Shelters loaded</span></CardContent></Card><Card><CardContent className="p-4"><ClipboardList size={18} className="text-primary"/><b className="mt-3 block text-2xl text-[#30473a]">{requests}</b><span className="text-[10px] text-muted-foreground">Requests loaded</span></CardContent></Card></div>
    <div className="mt-5 space-y-3"><Button asChild variant="outline" className="h-auto w-full justify-start p-4"><Link href="/citizen/explore"><span className="settings-icon"><MapPin size={17}/></span><span className="flex-1 text-left"><b className="block text-xs">Shelter registry</b><small className="text-[10px] text-muted-foreground">Open map and shelter details</small></span><ArrowLeft size={16} className="rotate-180"/></Link></Button><Button asChild variant="outline" className="h-auto w-full justify-start p-4"><Link href="/citizen/requests"><span className="settings-icon"><Users size={17}/></span><span className="flex-1 text-left"><b className="block text-xs">Requests overview</b><small className="text-[10px] text-muted-foreground">View demo citizen requests</small></span><ArrowLeft size={16} className="rotate-180"/></Link></Button></div>
    <Card className="mt-5 border-0 bg-[#173e32] text-white"><CardContent className="p-4"><div className="flex items-center gap-2"><Database size={17}/><b className="text-sm">AWS-backed data</b></div><p className="mt-2 text-xs leading-5 text-white/70">The admin role selector is demo-only. Add Cognito authentication and server-side admin authorization before exposing operational actions.</p><div className="mt-3 flex items-center gap-2 text-[10px] text-[#c2d9ca]"><ShieldCheck size={13}/> Role-based access control not yet enforced</div></CardContent></Card>
  </main>;
}
