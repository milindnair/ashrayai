"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowRight, ClipboardList, Database, MapPin, ShieldCheck, Users, LogOut } from "lucide-react";
import Brand from "@/components/Brand";
import { useAuth } from "@/components/AuthProvider";
import { endUserSession } from "@/lib/auth";
import { getShelters, getAdminRequests } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { toast } from "sonner";

export default function AdminHome() {
  const { user, setUser } = useAuth();
  const [shelters, setShelters] = useState(0);
  const [requests, setRequests] = useState(0);
  const [pending, setPending] = useState(0);
  useEffect(() => {
    getShelters().then((data) => setShelters((data.items || []).length)).catch((error) => toast.error(error.message));
    getAdminRequests().then((data) => {
      const items = data.items || [];
      setRequests(items.length);
      setPending(items.filter((item) => !["CHECKED_IN", "COMPLETED", "CANCELLED", "EXPIRED"].includes(item.status)).length);
    }).catch((error) => toast.error(`Could not load admin overview: ${error.message}`));
  }, []);
  async function signOut() { await endUserSession(); setUser(null); window.location.href = "/"; }
  return <main className="app-screen min-h-screen p-5">
    <header className="flex items-center justify-between"><Brand/><Button variant="ghost" size="sm" className="text-rose-700" onClick={signOut}><LogOut size={15}/> Sign out</Button></header>
    <Badge variant="secondary" className="mt-8">ADMIN WORKSPACE</Badge>
    <h1 className="mt-3 text-2xl font-bold text-[#203c32]">Control room</h1>
    <p className="mt-2 text-sm text-muted-foreground">Welcome{user?.name ? `, ${user.name}` : ""}. Review requests across all registered citizens.</p>
    <div className="mt-6 grid grid-cols-2 gap-3">
      <Card><CardContent className="p-4"><MapPin size={18} className="text-primary"/><b className="mt-3 block text-2xl text-[#30473a]">{shelters}</b><span className="text-[10px] text-muted-foreground">Shelters loaded</span></CardContent></Card>
      <Card><CardContent className="p-4"><ClipboardList size={18} className="text-primary"/><b className="mt-3 block text-2xl text-[#30473a]">{requests}</b><span className="text-[10px] text-muted-foreground">All citizen requests</span></CardContent></Card>
      <Card className="col-span-2"><CardContent className="flex items-center justify-between p-4"><div><p className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground">Active work queue</p><b className="mt-1 block text-2xl text-[#30473a]">{pending}</b></div><Badge variant="warning">Needs attention</Badge></CardContent></Card>
    </div>
    <div className="mt-5 space-y-3">
      <Button asChild variant="outline" className="h-auto w-full justify-start p-4"><Link href="/citizen/explore"><span className="settings-icon"><MapPin size={17}/></span><span className="flex-1 text-left"><b className="block text-xs">Shelter registry</b><small className="text-[10px] text-muted-foreground">Open map and shelter details</small></span><ArrowRight size={16}/></Link></Button>
      <Button asChild variant="accent" className="h-auto w-full justify-start p-4"><Link href="/admin/requests"><span className="grid h-9 w-9 place-items-center rounded-xl bg-white/20"><Users size={17}/></span><span className="flex-1 text-left"><b className="block text-xs">All citizen requests</b><small className="text-[10px] opacity-75">Review requests, arrival reports and check-ins</small></span><ArrowRight size={16}/></Link></Button>
    </div>
    <Card className="mt-5 border-0 bg-[#173e32] text-white"><CardContent className="p-4"><div className="flex items-center gap-2"><Database size={17}/><b className="text-sm">Persistent accounts and requests</b></div><p className="mt-2 text-xs leading-5 text-white/70">Cognito groups control administrator access. User profiles, incidents and bed reservations are stored in DynamoDB when the AWS tables are configured.</p><div className="mt-3 flex items-center gap-2 text-[10px] text-[#c2d9ca]"><ShieldCheck size={13}/> Signed-in role: {user?.role || "loading"}</div></CardContent></Card>
  </main>;
}
