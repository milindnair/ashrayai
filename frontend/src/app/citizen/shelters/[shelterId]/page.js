"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft, BedDouble, CheckCircle2, Clock3, Droplets, ExternalLink, Heart, MapPin, MapPinned, ShieldCheck, ShowerHead, Toilet, Accessibility, AlertTriangle } from "lucide-react";
import { getShelter } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { toast } from "sonner";
import AshrayLoader from "@/components/AshrayLoader";
import ShelterPhoto from "@/components/ShelterPhoto";
import ShelterContactActions from "@/components/ShelterContactActions";

export default function ShelterHomePage() {
  const { shelterId } = useParams();
  const [shelter, setShelter] = useState(null);
  const [loading, setLoading] = useState(true);
  const [favorite, setFavorite] = useState(false);

  useEffect(() => {
    getShelter(shelterId).then(setShelter)
      .catch((error) => toast.error(`Could not load shelter details: ${error.message}`))
      .finally(() => setLoading(false));
    setFavorite(localStorage.getItem(`ashray_favorite_${shelterId}`) === "true");
  }, [shelterId]);

  if (loading) return <main className="app-screen min-h-screen p-5"><AshrayLoader label="Loading shelter details"/></main>;
  if (!shelter) return <main className="app-screen min-h-screen p-5"><Button asChild variant="outline"><Link href="/citizen/explore"><ArrowLeft/> Back to shelters</Link></Button><p className="mt-6 text-sm text-rose-700">Shelter not found. Please try again.</p></main>;

  const available = Number(shelter.available_beds ?? 0);
  const fieldVerified = shelter.trust_label === "Field Verified";
  const amenityStale = shelter.amenity_ttl_stale !== false;
  const amenities = [
    { label: "Toilet", ok: shelter.toilet_working, icon: Toilet },
    { label: "Drinking water", ok: shelter.drinking_water, icon: Droplets },
    { label: "Blankets", ok: shelter.blankets_available, icon: Heart },
    { label: "Bathing facility", ok: shelter.bathing_facility, icon: ShowerHead },
    { label: "Accessibility", ok: shelter.accessibility_friendly, icon: Accessibility },
    { label: "Women-safe", ok: shelter.women_safe, icon: ShieldCheck },
  ];
  const destination = Number.isFinite(Number(shelter.latitude)) && Number.isFinite(Number(shelter.longitude))
    ? `${shelter.latitude},${shelter.longitude}` : `${shelter.name}, ${shelter.address || "New Delhi"}`;
  const directionsUrl = `https://www.google.com/maps/dir/?api=1&destination=${encodeURIComponent(destination)}&travelmode=walking`;
  const mapSearchUrl = `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(`${shelter.name}, ${shelter.address || ""}`)}`;

  return <main className="app-screen min-h-screen space-y-6 overflow-x-hidden pb-28">
    <header className="flex flex-wrap items-center gap-3 px-5 pt-7 pb-6">
      <Button asChild variant="outline" size="icon" className="rounded-full bg-white"><Link href="/citizen/explore" aria-label="Back to shelters"><ArrowLeft/></Link></Button>
      <div className="min-w-0 flex-1"><p className="eyebrow">SHELTER INFORMATION</p><h1 className="text-xl font-bold leading-7 text-[#203c32]">Shelter details</h1></div>
      <Button onClick={() => { const next = !favorite; setFavorite(next); localStorage.setItem(`ashray_favorite_${shelterId}`, String(next)); }} variant="outline" size="icon" aria-label={favorite ? "Remove saved shelter" : "Save shelter"} className="ml-auto rounded-full bg-white"><Heart size={17} fill={favorite ? "#dd9364" : "none"} stroke={favorite ? "#dd9364" : "currentColor"}/></Button>
    </header>
    <div className="relative mx-5 h-48 overflow-hidden rounded-[24px] bg-[#e9eee7]">
      <ShelterPhoto shelter={shelter} priority className="h-full w-full object-cover"/>
      <div className="absolute inset-x-0 bottom-0 flex items-end justify-between gap-2 bg-gradient-to-t from-black/55 to-transparent p-4 pt-10">
        <Badge variant="secondary" className="border-white/60 bg-white/90 text-[#3d7255]">{shelter.shelter_type || shelter.category || "Night shelter"}</Badge>
        <Badge variant={fieldVerified ? "success" : "warning"} className="bg-white/95">{fieldVerified ? "Field Verified" : "Indicative"}</Badge>
      </div>
    </div>
    <section className="px-5 pt-4">
      <h2 className="text-[22px] font-bold leading-7 text-[#203c32]">{shelter.name}</h2>
      <p className="mt-2 flex items-start gap-1.5 text-xs leading-5 text-muted-foreground"><MapPin size={14} className="mt-0.5 shrink-0"/>{shelter.address || "Address not available"}</p>
      <div className="mt-3 grid grid-cols-2 gap-2">
        <Button asChild variant="accent" size="sm" className="w-full text-[#263c31]"><a href={directionsUrl} target="_blank" rel="noreferrer"><MapPinned size={14}/> Get directions</a></Button>
        <Button asChild variant="outline" size="sm" className="w-full"><a href={mapSearchUrl} target="_blank" rel="noreferrer"><ExternalLink size={14}/> Open in Maps</a></Button>
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-2 text-[10px] text-muted-foreground">
        <span className="flex items-center gap-1"><Clock3 size={12}/> Last field update: {shelter.amenity_updated_at ? new Date(shelter.amenity_updated_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" }) : "Not recorded"}</span>
        <Badge variant={amenityStale ? "warning" : "success"}>{amenityStale ? `Amenity check overdue (${shelter.amenity_stale_after_hours || 18}h+)` : "Recent field check"}</Badge>
      </div>
    </section>

    <Card className="mx-5 mt-5">
      <CardContent className="p-4">
        <div className="flex items-center justify-between"><div><p className="eyebrow">{fieldVerified ? "FIELD-VERIFIED COUNTERS" : "INDICATIVE COUNTERS"}</p><div className="mt-1 flex items-baseline gap-2"><span className="text-4xl font-bold tracking-tight text-primary">{available}</span><span className="text-xs font-semibold text-muted-foreground">beds shown available</span></div></div><div className="grid h-11 w-11 place-items-center rounded-2xl bg-secondary text-primary"><BedDouble size={21}/></div></div>
        <div className="mt-4 grid grid-cols-3 gap-2"><div className="availability-stat"><b>{shelter.verified_capacity ?? shelter.total_capacity ?? 0}</b><span>Capacity</span></div><div className="availability-stat"><b>{shelter.occupied_beds ?? 0}</b><span>Occupied</span></div><div className="availability-stat"><b>{shelter.reserved_beds ?? 0}</b><span>Reserved</span></div></div>
        <p className="mt-3 text-[10px] leading-4 text-muted-foreground">{fieldVerified ? "These counters are from the app inventory and are supported by a recent field update." : "These figures are indicative. Please treat them as a reference, not a confirmed bed allocation."}</p>
      </CardContent>
    </Card>

    <section className="mx-5 mt-6">
      <div className="flex items-center justify-between gap-2"><h3 className="text-sm font-bold text-[#30473a]">Amenities and facilities</h3><Badge variant={shelter.amenity_status === "OUT_OF_SERVICE" ? "destructive" : shelter.amenity_status === "DEGRADED" ? "warning" : "secondary"}>{shelter.amenity_status || "Status unknown"}</Badge></div>
      <div className="mt-3 grid grid-cols-2 gap-2">{amenities.map((amenity) => { const Icon = amenity.icon; const unknown = amenity.ok == null; return <Card key={amenity.label} className="rounded-xl shadow-none"><CardContent className="flex items-center gap-2 p-3"><Icon size={16} className={amenity.ok === true ? "text-primary" : "text-muted-foreground"}/><span className="flex-1 text-[11px] font-semibold text-[#59665b]">{amenity.label}</span>{unknown ? <span className="text-[9px] text-muted-foreground">Unknown</span> : amenity.ok ? <CheckCircle2 size={13} className="text-primary"/> : <span className="text-[9px] text-rose-700">Unavailable</span>}</CardContent></Card>; })}</div>
      {amenityStale && <p className="mt-3 flex items-start gap-2 rounded-lg bg-amber-50 p-3 text-[10px] leading-4 text-amber-900"><AlertTriangle size={14} className="mt-0.5 shrink-0"/>Amenity details have not been refreshed recently. A field operator should confirm them before relying on this information.</p>}
    </section>

    <Card className="mx-5 mt-6"><CardHeader className="pb-2"><CardTitle className="text-sm">Shelter and volunteer contacts</CardTitle><CardDescription>Use verified contact numbers to coordinate arrival, capacity and handoff details.</CardDescription></CardHeader><CardContent className="pt-0"><ShelterContactActions shelter={shelter}/></CardContent></Card>

    <Card className="mx-5 mt-6"><CardHeader className="pb-2"><CardTitle className="text-sm">Help someone reach this shelter</CardTitle><CardDescription>This page is for discovery and sharing information. Accommodation is coordinated by field volunteers and the control room.</CardDescription></CardHeader><CardContent className="pt-0"><p className="text-xs leading-5 text-muted-foreground">If you have found someone who needs shelter, share their landmark, situation and optional on-site location snapshot with the response team. A volunteer or caretaker will coordinate the next steps.</p><Button asChild variant="accent" className="mt-3 h-auto w-full max-w-full whitespace-normal break-words px-3 py-3 text-center leading-5 text-[#263c31]"><Link href="/citizen/report" className="block min-w-0 max-w-full whitespace-normal break-words">Share a location tip with the response team</Link></Button></CardContent></Card>
  </main>;
}
