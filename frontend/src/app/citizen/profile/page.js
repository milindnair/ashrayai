"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ChevronRight, CircleHelp, FileClock, Languages, LogOut, ShieldCheck, UserRound } from "lucide-react";
import TopBar from "@/components/TopBar";
import BottomNav from "@/components/BottomNav";
import { endUserSession } from "@/lib/auth";
import { useAuth } from "@/components/AuthProvider";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";

export default function ProfilePage() {
  const { user, setUser } = useAuth();
  const router = useRouter();
  async function signOut() { await endUserSession(); setUser(null); router.replace("/"); }
  const menu = [
    { href: "/citizen/profile/details", icon: UserRound, title: "View my profile", description: "Personal information and preferences" },
    { href: "/citizen/requests", icon: FileClock, title: "Past requests", description: "Check status and progress of your requests" },
  ];
  return <main className="app-screen min-h-screen space-y-6 overflow-x-hidden pb-28"><TopBar notification={false}/><div className="px-5 pt-2"><p className="eyebrow">YOUR ACCOUNT</p><h1 className="mt-1 text-2xl font-bold text-[#203c32]">Profile</h1></div>
    <Card className="mx-5 mt-5 overflow-hidden border-0 bg-[#173e32] text-white"><CardContent className="flex items-center gap-4 p-5"><Avatar className="h-14 w-14 border border-white/20"><AvatarFallback className="bg-white/15 text-lg font-bold text-white">{(user?.name || user?.email || "U").slice(0,1).toUpperCase()}</AvatarFallback></Avatar><div className="min-w-0"><h2 className="text-lg font-bold">{user?.name || user?.email?.split("@")[0] || "Your profile"}</h2><p className="mt-0.5 text-xs capitalize text-white/65">{user?.role || "citizen"} account</p><p className="mt-1 truncate text-[10px] text-white/55">{user?.email || ""}</p></div><Badge variant="outline" className="ml-auto border-white/20 bg-white/10 text-white">{user?.cognito_group || user?.role || "Citizen"}</Badge></CardContent></Card>
    <Card className="mx-5 mt-6 overflow-hidden">
      {menu.map((item) => { const Icon = item.icon; return <Button key={item.href} asChild variant="ghost" className="h-auto w-full justify-start rounded-none px-4 py-4 text-left hover:bg-muted"><Link href={item.href}><span className="settings-icon"><Icon size={17}/></span><span className="min-w-0 flex-1"><b className="block text-xs text-[#3c5143]">{item.title}</b><small className="mt-1 block text-[10px] text-muted-foreground">{item.description}</small></span><ChevronRight size={17} className="text-muted-foreground"/></Link></Button>; })}
      <div className="settings-row"><span className="settings-icon"><Languages size={17}/></span><span className="flex-1"><b>Language</b><small>English · Hindi support in voice intake</small></span><Badge variant="secondary">{user?.preferred_language === "hi" ? "Hindi" : "English"}</Badge></div>
      <div className="settings-row"><span className="settings-icon"><CircleHelp size={17}/></span><span className="flex-1"><b>Help and support</b><small>Learn how AshrayAI works</small></span><ChevronRight size={17}/></div>
    </Card>
    <Button onClick={signOut} variant="outline" className="mx-5 mt-5 w-[calc(100%-40px)] border-rose-200 bg-rose-50 text-rose-700 hover:bg-rose-100"><LogOut/> Sign out</Button>
    <div className="px-5 pt-6 text-center text-[10px] text-[#a3a69e]">AshrayAI · Helping people find a safer night <ShieldCheck size={11} className="ml-1 inline"/></div><BottomNav/></main>;
}
