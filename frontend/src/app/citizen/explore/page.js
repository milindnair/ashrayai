"use client";
import dynamic from "next/dynamic";
import { useEffect, useMemo, useState } from "react";
import { ArrowLeft, List, Map as MapIcon, MapPin, Search, SlidersHorizontal } from "lucide-react";
import { toast } from "sonner";
import AshrayLoader from "@/components/AshrayLoader";
import { ASHRAY_DEMO_MAP_CENTER } from "@/lib/map-constants";
import Link from "next/link";
import BottomNav from "@/components/BottomNav";
import ShelterCard from "@/components/ShelterCard";
import { getShelters } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Skeleton } from "@/components/ui/skeleton";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";

const ShelterMap = dynamic(() => import("@/components/ShelterMap"), { ssr: false, loading: () => <AshrayLoader compact label="Loading shelter map" /> });

export default function ExplorePage() {
  const [shelters, setShelters] = useState([]); const [center] = useState(ASHRAY_DEMO_MAP_CENTER); const [search, setSearch] = useState(""); const [view, setView] = useState("map"); const [availableOnly, setAvailableOnly] = useState(false); const [loading, setLoading] = useState(true);
  useEffect(() => { getShelters().then((d) => setShelters(d.items || d.shelters || d)).catch((e) => { toast.error(`Could not load shelters: ${e.message}`); }).finally(() => setLoading(false)); }, []);
  const filtered = useMemo(() => shelters.filter((s) => `${s.name} ${s.address} ${s.category}`.toLowerCase().includes(search.toLowerCase()) && (!availableOnly || Number(s.available_beds ?? 0) > 0)), [shelters, search, availableOnly]);
  function openShelter(s) { window.location.href = `/citizen/shelters/${s.shelter_id || s.id}`; }
  return <main className="app-screen min-h-screen pb-28">
    <header className="flex items-center gap-3 px-5 pt-5 pb-4"><Button asChild variant="outline" size="icon" className="rounded-full bg-white"><Link href="/citizen" aria-label="Back to home"><ArrowLeft/></Link></Button><div><p className="eyebrow">DISCOVER SAFE PLACES</p><h1 className="text-lg font-bold text-[#203c32]">Shelter discovery</h1></div><Badge variant="secondary" className="ml-auto">{filtered.length} results</Badge></header>
    <Card className="mx-5"><CardContent className="flex items-center gap-2 p-2 pl-3"><Search size={17} className="shrink-0 text-muted-foreground"/><Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search by shelter or area" aria-label="Search shelters" className="h-10 border-0 bg-transparent shadow-none focus-visible:ring-0"/><Button onClick={() => setAvailableOnly((v) => !v)} variant={availableOnly ? "secondary" : "ghost"} size="icon" aria-label="Toggle available shelters only" title="Toggle available shelters only"><SlidersHorizontal size={17}/></Button></CardContent></Card>
    <div className="mx-5 mt-3 flex items-center justify-between gap-3"><div className="flex items-center gap-2"><Checkbox id="available-only" checked={availableOnly} onCheckedChange={(v) => setAvailableOnly(v === true)}/><Label htmlFor="available-only" className="text-xs text-muted-foreground">Available beds only</Label></div><Tabs value={view} onValueChange={setView}><TabsList><TabsTrigger value="map"><MapIcon size={14}/> Map</TabsTrigger><TabsTrigger value="list"><List size={14}/> List</TabsTrigger></TabsList></Tabs></div>
    
    {view === "map" ? <>
      <div className="mx-5 mt-4"><div className="overflow-hidden rounded-2xl border"><ShelterMap shelters={filtered} center={center} onSelect={openShelter}/></div><p className="mt-2 text-[9px] text-muted-foreground">The map opens on the Delhi shelter cluster and fits the available shelter markers.</p><div className="mt-2 flex flex-wrap gap-3 text-[9px] text-muted-foreground"><span className="flex items-center gap-1"><i className="h-2 w-2 rounded-full bg-[#278664]"/> More than 5 beds</span><span className="flex items-center gap-1"><i className="h-2 w-2 rounded-full bg-[#d28c3e]"/> 1–5 beds</span><span className="flex items-center gap-1"><i className="h-2 w-2 rounded-full bg-[#c45f55]"/> No beds available</span></div></div>
      <div className="mx-5 mt-4"><div className="mb-3 flex items-center justify-between"><h2 className="text-sm font-bold text-[#2e4438]">Shelters in this area</h2><span className="text-[10px] text-muted-foreground">Tap a card for details</span></div>{loading ? <div className="space-y-3"><Skeleton className="h-28"/><Skeleton className="h-28"/></div> : <div className="space-y-3">{filtered.slice(0, 4).map((s) => <ShelterCard key={s.shelter_id || s.id} shelter={s}/>)}</div>}</div>
    </> : <div className="mx-5 mt-4 space-y-3">{loading ? <div className="space-y-3"><Skeleton className="h-28"/><Skeleton className="h-28"/></div> : filtered.map((s) => <ShelterCard key={s.shelter_id || s.id} shelter={s}/>)}</div>}
    {!loading && filtered.length === 0 && <div className="mx-5 mt-8 empty-state"><MapPin size={23}/><p className="mt-2 text-sm font-bold">No shelters match that search</p><p className="mt-1 text-xs">Try another name or turn off the available-beds filter.</p></div>}
    <BottomNav/>
  </main>;
}
