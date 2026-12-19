"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { ArrowLeft, ArrowRight, BedDouble, CheckCircle2, Clock3, Droplets, Heart, Loader2, MapPin, ShieldCheck, ShowerHead, Toilet, Users } from "lucide-react";
import { createReservation, getShelter } from "@/lib/api";
import { getSession } from "@/lib/auth";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";

import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { toast } from "sonner";
import AshrayLoader from "@/components/AshrayLoader";

export default function ShelterHomePage() {
  const { shelterId } = useParams(); const router = useRouter();
  const [shelter, setShelter] = useState(null); const [loading, setLoading] = useState(true);
  const [showRequest, setShowRequest] = useState(false); const [favorite, setFavorite] = useState(false); const [beds, setBeds] = useState("1"); const [groupType, setGroupType] = useState("individual"); const [notes, setNotes] = useState(""); const [submitting, setSubmitting] = useState(false);
  useEffect(() => { getShelter(shelterId).then(setShelter).catch((e) => toast.error(`Could not load shelter: ${e.message}`)).finally(() => setLoading(false)); setFavorite(localStorage.getItem(`ashray_favorite_${shelterId}`) === "true"); }, [shelterId]);
  async function reserve() {
    setSubmitting(true);
    try { toast.loading("Checking live availability and reserving beds…", { id: "shelter-reserve" }); const user = getSession(); const result = await createReservation({ shelter_id: shelterId, user_id: user?.user_id || "citizen-demo-user", user_name: user?.name || "Demo User", beds_requested: Number(beds), group_type: groupType, notes }); toast.success(`${result.beds_reserved} bed(s) reserved at ${result.shelter_name || shelter.name}`, { id: "shelter-reserve" }); router.push(`/citizen/requests?reservation=${encodeURIComponent(result.reservation_id)}`); }
    catch (e) { toast.error(e.message, { id: "shelter-reserve" }); getShelter(shelterId).then(setShelter).catch(() => {}); setSubmitting(false); }
  }
  if (loading) return <main className="app-screen min-h-screen p-5"><AshrayLoader label="Loading shelter details" /></main>;
  if (!shelter) return <main className="app-screen min-h-screen p-5"><Button asChild variant="outline"><Link href="/citizen/explore"><ArrowLeft/> Back to shelters</Link></Button><p className="mt-6 text-sm text-rose-700">Shelter not found. Please try again.</p></main>;
  const available = Number(shelter.available_beds ?? Math.max(0, Number(shelter.verified_capacity || 0) - Number(shelter.occupied_beds || 0) - Number(shelter.reserved_beds || 0) - Number(shelter.unavailable_beds || 0)));
  const amenities = [{ label: "Toilet", ok: shelter.toilet_working, icon: Toilet }, { label: "Drinking water", ok: shelter.drinking_water, icon: Droplets }, { label: "Women safe", ok: shelter.women_safe, icon: ShieldCheck }, { label: "Family space", ok: shelter.family_accommodation, icon: Users }, { label: "Blankets", ok: shelter.blankets_available, icon: Heart }, { label: "Bathing", ok: shelter.bathing_facility, icon: ShowerHead }];
  const simulated = shelter.source === "SIMULATED_DEMO_DATA";
  return <main className="app-screen min-h-screen pb-10">
    <header className="flex items-center gap-3 px-5 pt-5 pb-4"><Button asChild variant="outline" size="icon" className="rounded-full bg-white"><Link href="/citizen/explore" aria-label="Back to shelters"><ArrowLeft/></Link></Button><div><p className="eyebrow">SHELTER DETAILS</p><h1 className="text-lg font-bold text-[#203c32]">Shelter home</h1></div><Button onClick={() => { const next = !favorite; setFavorite(next); localStorage.setItem(`ashray_favorite_${shelterId}`, String(next)); }} variant="outline" size="icon" aria-label={favorite ? "Remove from saved shelters" : "Save shelter"} className="ml-auto rounded-full bg-white"><Heart size={17} fill={favorite ? "#dd9364" : "none"} stroke={favorite ? "#dd9364" : "currentColor"}/></Button></header>
    <div className="mx-5 overflow-hidden rounded-[24px] bg-[#e9eee7]"><div className="relative flex h-40 items-end bg-[radial-gradient(circle_at_80%_15%,#d4e0d4,transparent_40%),linear-gradient(135deg,#dbe7dc,#edf0e8)] p-4"><Badge variant="secondary" className="border-white/60 bg-white/90 text-[#3d7255]">{shelter.category || "Night shelter"}</Badge><Badge variant={simulated ? "warning" : shelter.verified ? "success" : "secondary"} className="ml-auto bg-white/90">{simulated ? "Demo data · simulated verification" : shelter.verified ? "Verified shelter" : "Verification pending"}</Badge></div></div>
    <section className="px-5 pt-4"><h2 className="text-[22px] font-bold leading-7 text-[#203c32]">{shelter.name}</h2><p className="mt-2 flex items-start gap-1.5 text-xs leading-5 text-muted-foreground"><MapPin size={14} className="mt-0.5 shrink-0"/>{shelter.address || "Address not available"}</p><a href={`https://www.google.com/maps/dir/?api=1&destination=${shelter.latitude},${shelter.longitude}`} target="_blank" rel="noreferrer" className="mt-3 inline-flex items-center gap-1.5 text-xs font-bold text-primary">Get directions <ArrowRight size={13}/></a><p className="mt-3 flex items-center gap-1.5 text-[10px] text-muted-foreground"><Clock3 size={12}/> Last verified: {shelter.last_verified_at ? new Date(shelter.last_verified_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" }) : "Not recorded"}</p></section>
    <Card className="mx-5 mt-5">
      <CardContent className="p-4">
        <div className="flex items-center justify-between"><div><p className="eyebrow">{simulated ? "DEMO BED AVAILABILITY" : "VERIFIED AVAILABILITY"}</p><div className="mt-1 flex items-baseline gap-2"><span className="text-4xl font-bold tracking-tight text-primary">{available}</span><span className="text-xs font-semibold text-muted-foreground">beds available</span></div></div><div className="grid h-11 w-11 place-items-center rounded-2xl bg-secondary text-primary"><BedDouble size={21}/></div></div>
        <div className="mt-4 grid grid-cols-3 gap-2"><div className="availability-stat"><b>{shelter.verified_capacity ?? 0}</b><span>Usable capacity</span></div><div className="availability-stat"><b>{shelter.occupied_beds ?? 0}</b><span>Occupied</span></div><div className="availability-stat"><b>{shelter.reserved_beds ?? 0}</b><span>Reserved</span></div></div>
        <p className="mt-3 text-[10px] leading-4 text-muted-foreground">Paper-reported capacity: {shelter.paper_capacity ?? "Not reported"}. {simulated ? "These are illustrative demo counts, not live shelter availability." : "Only verified usable beds are offered for requests."}</p>
      </CardContent>
    </Card>
    <section className="mx-5 mt-5"><h3 className="text-sm font-bold text-[#30473a]">Facilities and safety</h3><div className="mt-3 grid grid-cols-2 gap-2">{amenities.map((a) => {const Icon = a.icon;return <Card key={a.label} className="rounded-xl shadow-none"><CardContent className="flex items-center gap-2 p-3"><Icon size={16} className={a.ok ? "text-primary" : "text-muted-foreground"}/><span className="flex-1 text-[11px] font-semibold text-[#59665b]">{a.label}</span>{a.ok ? <CheckCircle2 size={13} className="text-primary"/> : <span className="text-[9px] text-muted-foreground">Unavailable</span>}</CardContent></Card>;})}</div></section>
    <Card className="mx-5 mt-5"><CardHeader className="pb-2"><CardTitle className="text-sm">Before you request</CardTitle><CardDescription>A request is checked against the latest available bed count.</CardDescription></CardHeader><CardContent className="pt-0"><p className="text-xs leading-5 text-muted-foreground">A successful reservation temporarily holds beds. They become occupied only after the shelter confirms your arrival.</p></CardContent></Card>
    <Button onClick={() => setShowRequest(true)} disabled={available <= 0} variant="accent" size="lg" className="mx-5 mt-5 w-[calc(100%-40px)] text-[#263c31]">{available > 0 ? "Request shelter accommodation" : "No verified beds available"} <ArrowRight/></Button>
    <Dialog open={showRequest} onOpenChange={setShowRequest}>
      <DialogContent className="bottom-0 top-auto max-h-[88dvh] w-full max-w-[520px] translate-y-0 overflow-y-auto rounded-b-none rounded-t-3xl sm:bottom-auto sm:top-1/2 sm:rounded-2xl sm:-translate-y-1/2">
        <DialogHeader><DialogTitle>Request a bed</DialogTitle><DialogDescription>{shelter.name} · {available} verified beds currently free. This request is confirmed only after the backend successfully reserves capacity.</DialogDescription></DialogHeader>
        <div className="space-y-4 py-2">
          <div className="space-y-2"><Label htmlFor="beds-requested">Number of people</Label><Input id="beds-requested" type="number" min="1" max={Math.max(1, available)} value={beds} onChange={(e) => setBeds(e.target.value)}/></div>
          <div className="space-y-2"><Label>Group type</Label><Select value={groupType} onValueChange={setGroupType}><SelectTrigger><SelectValue/></SelectTrigger><SelectContent><SelectItem value="individual">Individual</SelectItem><SelectItem value="family">Family</SelectItem><SelectItem value="women">Women</SelectItem><SelectItem value="elderly">Elderly group</SelectItem></SelectContent></Select></div>
          <div className="space-y-2"><Label htmlFor="booking-notes">Additional requirements</Label><Textarea id="booking-notes" rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Accessibility, family needs, etc."/></div>
        </div>
        <DialogFooter><Button variant="outline" onClick={() => setShowRequest(false)}>Cancel</Button><Button variant="accent" disabled={submitting || !beds || Number(beds) < 1 || Number(beds) > available} onClick={reserve}>{submitting ? <><Loader2 className="animate-spin"/> Reserving beds…</> : "Confirm bed request"}</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  </main>;
}
