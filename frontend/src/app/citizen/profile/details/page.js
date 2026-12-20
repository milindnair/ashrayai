"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowLeft, Mail, Phone, ShieldCheck, UserRound, Save, Languages } from "lucide-react";
import { getMyProfile, updateMyProfile } from "@/lib/api";
import { useAuth } from "@/components/AuthProvider";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { toast } from "sonner";

export default function ProfileDetailsPage() {
  const { user, setUser } = useAuth();
  const [profile, setProfile] = useState(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  useEffect(() => {
    getMyProfile().then((data) => setProfile(data)).catch((error) => toast.error(`Could not load profile: ${error.message}`)).finally(() => setLoading(false));
  }, []);
  function change(field, value) { setProfile((current) => ({ ...(current || {}), [field]: value })); }
  async function save() {
    setSaving(true);
    try {
      const updated = await updateMyProfile({
        display_name: profile?.display_name || "",
        phone: profile?.phone || "",
        preferred_language: profile?.preferred_language || "en",
        emergency_contact: profile?.emergency_contact || "",
      });
      setProfile(updated);
      if (user) setUser({ ...user, name: updated.display_name, preferred_language: updated.preferred_language });
      toast.success("Your profile has been saved");
    } catch (error) { toast.error(`Could not save profile: ${error.message}`); }
    finally { setSaving(false); }
  }
  return <main className="app-screen min-h-screen space-y-6 overflow-x-hidden p-5 pb-10"><header className="flex items-center gap-3"><Button asChild variant="outline" size="icon" className="rounded-full bg-white"><Link href="/citizen/profile" aria-label="Back to profile"><ArrowLeft/></Link></Button><div><p className="eyebrow">ACCOUNT DETAILS</p><h1 className="text-lg font-bold text-[#203c32]">My profile</h1></div></header>
    <Card className="mt-6"><CardContent className="flex flex-col items-center p-6"><Avatar className="h-16 w-16"><AvatarFallback className="bg-secondary text-primary"><UserRound size={28}/></AvatarFallback></Avatar><h2 className="mt-3 text-lg font-bold text-[#30473a]">{profile?.display_name || user?.name || user?.email?.split("@")[0] || "Your profile"}</h2><Badge className="mt-2 capitalize" variant="secondary">{profile?.cognito_group || user?.cognito_group || profile?.role || user?.role || "citizen"} account</Badge></CardContent></Card>
    {loading ? <Card className="mt-4"><CardContent className="space-y-3 p-4"><Skeleton className="h-10"/><Skeleton className="h-10"/><Skeleton className="h-10"/></CardContent></Card> : <Card className="mt-4"><CardContent className="space-y-4 p-4"><div className="space-y-2"><Label htmlFor="profile-name">Full name</Label><Input id="profile-name" value={profile?.display_name || ""} onChange={(event) => change("display_name", event.target.value)} placeholder="Your name"/></div>
      <div className="space-y-2"><Label htmlFor="profile-email">Email address</Label><div className="relative"><Mail size={15} className="absolute left-3 top-3 text-muted-foreground"/><Input id="profile-email" value={profile?.email || ""} readOnly className="pl-9"/></div><p className="text-[10px] text-muted-foreground">Email is managed by your Cognito identity and cannot be changed here.</p></div>
      <div className="space-y-2"><Label htmlFor="profile-phone">Phone number</Label><div className="relative"><Phone size={15} className="absolute left-3 top-3 text-muted-foreground"/><Input id="profile-phone" type="tel" value={profile?.phone || ""} onChange={(event) => change("phone", event.target.value)} placeholder="Add a contact number" className="pl-9"/></div></div>
      <div className="space-y-2"><Label htmlFor="profile-emergency">Emergency contact</Label><Input id="profile-emergency" value={profile?.emergency_contact || ""} onChange={(event) => change("emergency_contact", event.target.value)} placeholder="Name or phone number"/></div>
      <div className="space-y-2"><Label>Preferred language</Label><Select value={profile?.preferred_language || "en"} onValueChange={(value) => change("preferred_language", value)}><SelectTrigger><SelectValue placeholder="Choose language"/></SelectTrigger><SelectContent><SelectItem value="en">English</SelectItem><SelectItem value="hi">Hindi</SelectItem></SelectContent></Select></div>
      <Button onClick={save} disabled={saving} variant="accent" className="w-full">{saving ? "Saving profile…" : <>Save profile <Save/></>}</Button>
    </CardContent></Card>}
    <p className="mt-4 flex items-start gap-2 text-[10px] leading-5 text-muted-foreground"><ShieldCheck size={13} className="mt-1 shrink-0"/> Your profile is linked to your signed-in account. The backend uses the Cognito subject as the account key and does not accept a user ID supplied by the browser.</p>
  </main>;
}
