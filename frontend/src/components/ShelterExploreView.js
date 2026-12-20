"use client";
import dynamic from "next/dynamic";
import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { ArrowLeft, List, Map as MapIcon, MapPin, Store } from "lucide-react";
import { toast } from "sonner";
import AshrayLoader from "@/components/AshrayLoader";
import { ASHRAY_MAP_CENTER } from "@/lib/map-constants";
import ShelterCard from "@/components/ShelterCard";
import { getShelters } from "@/lib/api";
import { ShelterListControls, PaginationControls, filterShelterRows } from "@/components/ShelterListControls";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Skeleton } from "@/components/ui/skeleton";
import AdminNav from "@/components/AdminNav";
import { isShelterOvercrowded } from "@/lib/shelter-crowding";

const ShelterMap = dynamic(() => import("@/components/ShelterMap"), { ssr: false, loading: () => <AshrayLoader compact label="Loading shelter map" /> });
const PAGE_SIZE = 10;

export default function ShelterExploreView({ isAdmin = false, overcrowdedOnly = false }) {
  const [shelters, setShelters] = useState([]);
  const [search, setSearch] = useState("");
  const [filters, setFilters] = useState(() => overcrowdedOnly ? { crowding_level: "CROWDED" } : {});
  const [view, setView] = useState(() => overcrowdedOnly ? "list" : "map");
  const [availableOnly, setAvailableOnly] = useState(false);
  const [loading, setLoading] = useState(true);
  const [page, setPage] = useState(1);
  useEffect(() => { getShelters().then((d) => setShelters(d.items || d.shelters || d || [])).catch((e) => toast.error(`Could not load shelters: ${e.message}`)).finally(() => setLoading(false)); }, []);
  const filtered = useMemo(() => filterShelterRows(shelters, search, filters).filter((s) => !availableOnly || Number(s.available_beds ?? 0) > 0).filter((s) => !overcrowdedOnly || isShelterOvercrowded(s)), [shelters, search, filters, availableOnly, overcrowdedOnly]);
  const pages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const visible = filtered.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE);
  function setFilter(key, value) { setPage(1); setFilters((old) => ({ ...old, [key]: value })); }
  function openShelter(s) { window.location.href = isAdmin ? `/admin/shelters/${encodeURIComponent(s.shelter_id || s.id)}` : `/citizen/shelters/${encodeURIComponent(s.shelter_id || s.id)}`; }
  const base = isAdmin ? "/admin" : "/citizen";
  return <main className="app-screen min-h-screen space-y-6 overflow-x-hidden pb-28">
    <header className="flex min-w-0 flex-wrap items-center gap-3 px-5 pt-5 pb-4"><Button asChild variant="outline" size="icon" className="rounded-full bg-white"><Link href={base} aria-label="Back"><ArrowLeft/></Link></Button><div className="min-w-0"><p className="eyebrow">{isAdmin ? "CONTROL ROOM REGISTRY" : "DISCOVER SAFE PLACES"}</p><h1 className="text-lg font-bold text-[#203c32]">{overcrowdedOnly ? "Overcrowded / At-Risk Shelters" : "Shelter discovery"}</h1></div>{isAdmin && <Button asChild size="sm" variant="outline" className="ml-auto"><Link href="/marketplace"><Store size={13} className="mr-1"/>Marketplace</Link></Button>}<Badge variant="secondary" className={isAdmin ? "" : "ml-auto"}>{filtered.length} results</Badge></header>
    <div className="mx-5"><ShelterListControls search={search} onSearchChange={(v) => { setSearch(v); setPage(1); }} filters={filters} onFilterChange={setFilter} onReset={() => { setSearch(""); setFilters(overcrowdedOnly ? { crowding_level: "CROWDED" } : {}); setAvailableOnly(false); setPage(1); }}/></div>
    <div className="mx-5 mt-3 flex flex-wrap items-center justify-between gap-3"><label className="flex items-center gap-2 text-xs text-muted-foreground"><input type="checkbox" checked={availableOnly} onChange={(e) => { setAvailableOnly(e.target.checked); setPage(1); }}/> Available beds only</label><Tabs value={view} onValueChange={setView}><TabsList><TabsTrigger value="map"><MapIcon size={14}/> Map</TabsTrigger><TabsTrigger value="list"><List size={14}/> List</TabsTrigger></TabsList></Tabs></div>
    {view === "map" && <><div className="mx-5 mt-4"><div className="overflow-hidden rounded-2xl border"><ShelterMap shelters={filtered} center={ASHRAY_MAP_CENTER} onSelect={openShelter}/></div><p className="mt-2 text-[9px] text-muted-foreground">Map pins show all shelters matching the current filters. The card list below is paginated.</p></div><div className="mx-5 mt-4 flex items-center justify-between"><h2 className="text-sm font-bold text-[#2e4438]">Shelters in this area</h2><span className="text-[10px] text-muted-foreground">{filtered.length} matching</span></div></>}
    {loading ? <div className="mx-5 mt-4 space-y-3"><Skeleton className="h-28"/><Skeleton className="h-28"/></div> : !visible.length ? <div className="mx-5 mt-8 rounded-2xl border border-dashed p-8 text-center"><MapPin className="mx-auto text-primary"/><p className="mt-2 text-sm font-bold">No shelters match these filters</p><p className="mt-1 text-xs text-muted-foreground">Try a different name, NS code or amenity filter.</p></div> : <div className="mx-5 mt-4 space-y-3">{visible.map((s) => <ShelterCard key={s.shelter_id || s.id} shelter={s} href={isAdmin ? `/admin/shelters/${encodeURIComponent(s.shelter_id || s.id)}` : undefined}/>)}</div>}
    {!loading && <div className="mx-5"><PaginationControls page={page} pageSize={PAGE_SIZE} total={filtered.length} onPageChange={setPage}/></div>}
    {isAdmin && <AdminNav/>}
  </main>;
}
