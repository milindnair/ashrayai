"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowLeft, Mail, MapPin, Phone, ShieldCheck, UserRound } from "lucide-react";
import { getSession } from "@/lib/auth";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";

export default function ProfileDetailsPage() {
  const [user, setUser] = useState(null);
  useEffect(() => setUser(getSession()), []);
  const fields = [
    { icon: UserRound, title: "Name", value: user?.name || "Not provided" },
    { icon: ShieldCheck, title: "Account role", value: user?.role || "citizen", capitalize: true },
    { icon: Mail, title: "Email", value: "Not collected in demo login" },
    { icon: Phone, title: "Phone", value: "Not collected in demo login" },
    { icon: MapPin, title: "Saved location", value: "Location is requested when you create a report" },
  ];
  return <main className="app-screen min-h-screen p-5"><header className="flex items-center gap-3"><Button asChild variant="outline" size="icon" className="rounded-full bg-white"><Link href="/citizen/profile" aria-label="Back to profile"><ArrowLeft/></Link></Button><div><p className="eyebrow">ACCOUNT DETAILS</p><h1 className="text-lg font-bold text-[#203c32]">My profile</h1></div></header>
    <Card className="mt-6"><CardContent className="flex flex-col items-center p-6"><Avatar className="h-16 w-16"><AvatarFallback className="bg-secondary text-primary"><UserRound size={28}/></AvatarFallback></Avatar><h2 className="mt-3 text-lg font-bold text-[#30473a]">{user?.name || "AshrayAI User"}</h2><Badge className="mt-2" variant="secondary">{user?.role || "citizen"} · Demo account</Badge></CardContent></Card>
    <Card className="mt-4"><CardContent className="p-4"><p className="eyebrow">PROFILE INFORMATION</p>{fields.map((field) => {const Icon = field.icon;return <div key={field.title} className="settings-row"><span className="settings-icon"><Icon size={16}/></span><span className="flex-1"><b>{field.title}</b><small className={field.capitalize ? "capitalize" : ""}>{field.value}</small></span></div>;})}</CardContent></Card>
    <p className="mt-4 text-[10px] leading-5 text-muted-foreground">This demo profile is stored in this browser only. Production accounts should use Cognito and server-verified user identity.</p></main>;
}
