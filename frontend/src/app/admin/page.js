"use client";
import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { ArrowRight, ClipboardList, Database, MapPin, ShieldCheck, Users, LogOut, Wrench, Store } from "lucide-react";
import Brand from "@/components/Brand";
import { useAuth } from "@/components/AuthProvider";
import { endUserSession } from "@/lib/auth";
import { getShelters, getAdminRequests } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { toast } from "sonner";
import ColdWaveAlertBanner from "@/components/ColdWaveAlertBanner";
import OvercrowdingAlertBanner from "@/components/OvercrowdingAlertBanner";
import ShelterStatusChips from "@/components/ShelterStatusChips";
import ShelterContactActions from "@/components/ShelterContactActions";
import AdminNav from "@/components/AdminNav";
import { ShelterListControls, PaginationControls, filterShelterRows } from "@/components/ShelterListControls";
import { isShelterOvercrowded } from "@/lib/shelter-crowding";

const PAGE_SIZE = 10;
export default function AdminHome() {
  const { user, setUser } = useAuth();
  const [shelters, setShelters] = useState([]);
  const [requests, setRequests] = useState([]);
  const [search, setSearch] = useState("");
  const [filters, setFilters] = useState({});
  const [page, setPage] = useState(1);
  useEffect(() => {
    getShelters().then((data) => setShelters(data.items || [])).catch((error) => toast.error(error.message));
    getAdminRequests().then((data) => setRequests(data.items || [])).catch((error) => toast.error(`Could not load admin overview: ${error.message}`));
  }, []);
  async function signOut() { await endUserSession(); setUser(null); window.location.href = "/"; }
  const filteredShelters = useMemo(() => filterShelterRows(shelters, search, filters), [shelters, search, filters]);
  const visibleShelters = filteredShelters.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE);
  const pending = requests.filter((item) => !["CHECKED_IN", "COMPLETED", "CANCELLED", "EXPIRED", "CHECKED_OUT"].includes(item.status)).length;
  const needsAttention = shelters.filter((s) => s.amenity_ttl_stale || s.food_status === "NONE" || s.health_hygiene_status === "ILLNESS_RISK" || isShelterOvercrowded(s) || s.amenity_status === "OUT_OF_SERVICE").length;
  const setFilter = (key, value) => { setPage(1); setFilters((old) => ({ ...old, [key]: value })); };
  return <main className="app-screen min-h-screen space-y-6 overflow-x-hidden p-5 pb-28">
    <header className="flex min-w-0 flex-wrap items-center justify-between gap-2"><div className="min-w-0 shrink-0"><Brand/></div><div className="ml-auto flex min-w-0 flex-wrap items-center justify-end gap-1.5"><Button asChild size="sm" variant="outline" className="shrink-0 px-2"><Link href="/marketplace"><Store size={14} className="mr-1"/><span className="hidden min-[380px]:inline">Marketplace</span><span className="min-[380px]:hidden">Market</span></Link></Button><Button variant="ghost" size="sm" className="shrink-0 px-2 text-rose-700" onClick={signOut} aria-label="Sign out"><LogOut size={15}/><span className="hidden min-[380px]:inline">Sign out</span><span className="min-[380px]:hidden">Exit</span></Button></div></header>
    <Badge variant="secondary" className="mt-6">ADMIN WORKSPACE</Badge>
    <h1 className="mt-3 text-2xl font-bold text-[#203c32]">Control room</h1>
    <p className="mt-2 text-sm text-muted-foreground">Welcome{user?.name ? `, ${user.name}` : ""}. Coordinate shelter operations, requests and supply readiness.</p>
    <div className="mt-4 grid grid-cols-1 gap-2 sm:grid-cols-3">
      <Button asChild variant="outline" className="h-auto justify-start p-3"><Link href="/admin/explore"><MapPin size={16} className="mr-2"/>Shelter registry<ArrowRight className="ml-auto" size={14}/></Link></Button>
      <Button asChild variant="accent" className="h-auto justify-start p-3"><Link href="/admin/requests"><Users size={16} className="mr-2"/>All requests & activity<ArrowRight className="ml-auto" size={14}/></Link></Button>
      <Button asChild variant="outline" className="h-auto justify-start p-3"><Link href="/admin/operations"><Wrench size={16} className="mr-2"/>Amenity operations<ArrowRight className="ml-auto" size={14}/></Link></Button>
    </div>
    <div className="-mx-5 mt-3"><ColdWaveAlertBanner/><OvercrowdingAlertBanner shelters={shelters}/></div>
    <div className="mt-5 grid grid-cols-2 gap-3">
      <Link href="/admin/explore" className="block"><Card className="h-full transition hover:-translate-y-0.5 hover:shadow-md"><CardContent className="p-4"><MapPin size={18} className="text-primary"/><b className="mt-3 block text-2xl text-[#30473a]">{shelters.length}</b><span className="text-[10px] text-muted-foreground">Shelters loaded · Open registry</span></CardContent></Card></Link>
      <Link href="/admin/requests" className="block"><Card className="h-full transition hover:-translate-y-0.5 hover:shadow-md"><CardContent className="p-4"><ClipboardList size={18} className="text-primary"/><b className="mt-3 block text-2xl text-[#30473a]">{requests.length}</b><span className="text-[10px] text-muted-foreground">All requests & activity</span></CardContent></Card></Link>
      <Link href="/admin/operations" className="col-span-2 block"><Card className="transition hover:-translate-y-0.5 hover:shadow-md"><CardContent className="flex items-center justify-between p-4"><div><p className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground">Needs attention</p><b className="mt-1 block text-2xl text-[#30473a]">{needsAttention}</b><span className="text-[10px] text-muted-foreground">Shelters with stale, critical or crowded conditions</span></div><Badge variant={needsAttention ? "warning" : "success"}>Open operations <ArrowRight size={12} className="ml-1"/></Badge></CardContent></Card></Link>
    </div>
    <section className="mt-6"><div className="mb-2 flex items-center justify-between"><div><p className="eyebrow">COLD-WAVE READINESS</p><h2 className="text-sm font-bold text-[#203c32]">Shelter supply watch</h2></div><Badge variant="secondary">{shelters.length} shelters</Badge></div><div className="grid grid-cols-3 gap-2"><Card><CardContent className="p-3"><b className="block text-xl text-[#30473a]">{shelters.filter((s) => s.blankets_available === false).length}</b><span className="text-[9px] text-muted-foreground">Missing blankets</span></CardContent></Card><Card><CardContent className="p-3"><b className="block text-xl text-[#30473a]">{shelters.filter((s) => s.food_status === "NONE").length}</b><span className="text-[9px] text-muted-foreground">No food reported</span></CardContent></Card><Card><CardContent className="p-3"><b className="block text-xl text-[#30473a]">{shelters.filter((s) => isShelterOvercrowded(s)).length}</b><span className="text-[9px] text-muted-foreground">85%+ occupied or no free beds</span></CardContent></Card></div></section>
    <section className="mt-6"><div className="mb-3"><p className="eyebrow">LIVE SHELTER CONDITIONS</p><h2 className="text-sm font-bold text-[#203c32]">Find a shelter</h2></div><ShelterListControls search={search} onSearchChange={(v) => { setSearch(v); setPage(1); }} filters={filters} onFilterChange={setFilter} onReset={() => { setSearch(""); setFilters({}); setPage(1); }}/><div className="mt-3 space-y-2">{visibleShelters.map((shelter) => <Card key={shelter.shelter_id} className="transition hover:shadow-md"><CardContent className="p-3"><div className="flex items-center justify-between gap-2"><Link href={`/admin/shelters/${encodeURIComponent(shelter.shelter_id)}`} className="min-w-0 truncate text-xs font-semibold hover:underline">{shelter.name}</Link><Badge variant={shelter.amenity_ttl_stale ? "warning" : "success"}>{shelter.amenity_ttl_stale ? "Stale pulse" : "Current pulse"}</Badge></div><ShelterStatusChips shelter={shelter} className="mt-2"/><p className="mt-2 text-[10px] text-muted-foreground">{shelter.available_beds ?? 0} available · {shelter.occupied_beds ?? 0} occupied</p><div className="mt-2 border-t pt-2"><ShelterContactActions shelter={shelter} compact/></div></CardContent></Card>)}</div><PaginationControls page={page} pageSize={PAGE_SIZE} total={filteredShelters.length} onPageChange={setPage}/></section>
    <Card className="mt-6 border-0 bg-[#173e32] text-white"><CardContent className="p-4"><div className="flex items-center gap-2"><Database size={17}/><b className="text-sm">Persistent operations</b></div><p className="mt-2 text-xs leading-5 text-white/70">Cognito groups control administrator access. Shelter inventory, incidents, stays, marketplace requests and audit events are stored in DynamoDB.</p><div className="mt-3 flex items-center gap-2 text-[10px] text-[#c2d9ca]"><ShieldCheck size={13}/> Signed-in role: {user?.role || "loading"}</div></CardContent></Card>
    <AdminNav/>
  </main>;
}
