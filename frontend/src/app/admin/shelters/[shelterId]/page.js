"use client";
import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft, Download, RefreshCw, Search, Users } from "lucide-react";
import { toast } from "sonner";
import { getShelter, getAdminShelterStays, downloadAdminShelterStaysCsv, checkoutShelterStay, checkoutReservation, updateShelterContact } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import ShelterStatusChips from "@/components/ShelterStatusChips";
import ShelterPhoto from "@/components/ShelterPhoto";
import ShelterContactActions from "@/components/ShelterContactActions";
import AdminNav from "@/components/AdminNav";
import { PaginationControls } from "@/components/ShelterListControls";
import { Skeleton } from "@/components/ui/skeleton";
import TriageHandoffTimeline from "@/components/TriageHandoffTimeline";

export default function AdminShelterRosterPage() {
  const { shelterId } = useParams();
  const [shelter, setShelter] = useState(null);
  const [stays, setStays] = useState([]);
  const [status, setStatus] = useState("ALL");
  const [fromDate, setFromDate] = useState("");
  const [toDate, setToDate] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState("");
  const [contactPhone, setContactPhone] = useState("");
  const [contactName, setContactName] = useState("");
  async function load() {
    setLoading(true);
    try { const [s, r] = await Promise.all([getShelter(shelterId), getAdminShelterStays(shelterId, status)]); setShelter(s); setContactPhone(s.contact_phone || ""); setContactName(s.contact_name || ""); setStays(r.items || []); }
    catch (error) { toast.error(`Could not load shelter roster: ${error.message}`); }
    finally { setLoading(false); }
  }
  useEffect(() => { if (shelterId) load(); }, [shelterId, status]);
  const filteredStays = useMemo(() => {
    const q = search.trim().toLowerCase();
    return stays.filter((stay) => {
      const text = [stay.display_name, stay.stay_id, stay.gender, stay.home_state, stay.reason, stay.recorded_by_role, stay.status].filter(Boolean).join(" ").toLowerCase();
      if (q && !text.includes(q)) return false;
      const rawDate = stay.checked_in_at || stay.created_at || "";
      const date = rawDate ? new Date(rawDate).toISOString().slice(0, 10) : "";
      if (fromDate && date && date < fromDate) return false;
      if (toDate && date && date > toDate) return false;
      return true;
    });
  }, [stays, search, fromDate, toDate]);
  const pageSize = 10;
  const visibleStays = filteredStays.slice((page - 1) * pageSize, page * pageSize);

  async function exportCsv() {
    if (fromDate && toDate && fromDate > toDate) return toast.error("From date must be before or equal to To date");
    setBusy("export"); try { await downloadAdminShelterStaysCsv(shelterId, fromDate, toDate); toast.success("Shelter stay CSV downloaded"); }
    catch (error) { toast.error(error.message); } finally { setBusy(""); }
  }
  async function saveContact(event) { event.preventDefault(); try { await updateShelterContact(shelterId, { contact_phone: contactPhone, contact_name: contactName }); toast.success("Shelter duty contact saved and verified"); await load(); } catch (error) { toast.error(error.message); } }
  async function checkout(stay) {
    setBusy(stay.stay_id); try { if (stay.source === "RESERVATION" || stay.reservation_id) await checkoutReservation(stay.reservation_id || stay.stay_id); else await checkoutShelterStay(shelterId, stay.stay_id, { note: "Checked out by admin from shelter roster" }); toast.success("Stay checked out and inventory updated"); await load(); }
    catch (error) { toast.error(error.message); } finally { setBusy(""); }
  }
  if (loading && !shelter) return <main className="app-screen min-h-screen overflow-x-hidden p-5"><p className="mb-3 text-sm font-semibold">Loading shelter roster and latest check-ins…</p><Skeleton className="h-40 w-full rounded-xl"/><Skeleton className="mt-4 h-12 w-full"/><Skeleton className="mt-2 h-24 w-full"/><Skeleton className="mt-2 h-24 w-full"/></main>;
  return <main className="app-screen min-h-screen space-y-6 overflow-x-hidden pb-28">
    <header className="flex flex-wrap items-center justify-between gap-3 px-5 pt-7 pb-5"><div className="flex min-w-0 items-center gap-3"><Button asChild variant="outline" size="icon"><Link href="/admin"><ArrowLeft/></Link></Button><div><p className="eyebrow">CONTROL ROOM · SHELTER</p><h1 className="text-lg font-bold text-[#203c32]">Occupant roster</h1></div></div><Button variant="outline" size="icon" onClick={load} aria-label="Refresh roster"><RefreshCw size={15}/></Button></header>
    {shelter && <><Card className="mx-5 overflow-hidden"><div className="h-36 bg-muted"><ShelterPhoto shelter={shelter} className="h-full w-full object-cover"/></div><CardContent className="p-4"><h2 className="text-base font-bold text-[#203c32]">{shelter.name}</h2><p className="mt-1 text-xs text-muted-foreground">{shelter.address || shelter.ns_code || shelterId}</p><div className="mt-3 grid grid-cols-3 gap-2 text-center"><div><b className="block text-xl">{shelter.occupied_beds ?? 0}</b><span className="text-[10px] text-muted-foreground">Occupied</span></div><div><b className="block text-xl">{shelter.reserved_beds ?? 0}</b><span className="text-[10px] text-muted-foreground">Reserved</span></div><div><b className="block text-xl">{shelter.available_beds ?? 0}</b><span className="text-[10px] text-muted-foreground">Available</span></div></div><ShelterStatusChips shelter={shelter} className="mt-3"/><div className="mt-4 space-y-3 rounded-lg bg-muted p-3 text-xs"><ShelterContactActions shelter={shelter}/><form onSubmit={saveContact} className="grid grid-cols-1 gap-2 sm:grid-cols-[1fr_1fr_auto]"><input className="h-9 min-w-0 rounded-md border bg-white px-2 text-xs" value={contactName} onChange={(e) => setContactName(e.target.value)} placeholder="Duty contact name"/><input className="h-9 min-w-0 rounded-md border bg-white px-2 text-xs" value={contactPhone} onChange={(e) => setContactPhone(e.target.value)} placeholder="Verified phone number" required minLength={7}/><Button size="sm" type="submit">Save contact</Button></form></div></CardContent></Card>
    <div className="mx-5"><TriageHandoffTimeline shelterId={shelterId} defaultOpen/></div>
    <section className="mx-5 mt-6"><div className="flex items-center gap-2"><Users size={17}/><div><h2 className="text-sm font-bold">Current occupants & past stays</h2><p className="text-[10px] text-muted-foreground">Walk-in register entries recorded at this shelter.</p></div><Badge className="ml-auto" variant="secondary">{stays.length}</Badge></div>
      <div className="mt-3 grid grid-cols-2 gap-2"><label className="text-[10px] text-muted-foreground">From date<input type="date" value={fromDate} onChange={(e) => { setFromDate(e.target.value); setPage(1); }} className="mt-1 h-10 w-full rounded-md border bg-white px-2 text-xs"/></label><label className="text-[10px] text-muted-foreground">To date<input type="date" value={toDate} onChange={(e) => { setToDate(e.target.value); setPage(1); }} className="mt-1 h-10 w-full rounded-md border bg-white px-2 text-xs"/></label></div>
      <div className="mt-3 flex flex-wrap items-center gap-2"><select className="h-9 rounded-md border bg-white px-2 text-xs" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}><option value="ALL">All stays</option><option value="CHECKED_IN">Currently checked in</option><option value="CHECKED_OUT">Checked out</option></select><Button size="sm" variant="outline" onClick={exportCsv} disabled={busy === "export"}><Download size={14} className="mr-1"/>{busy === "export" ? "Preparing…" : "Download CSV"}</Button></div>
      <div className="mt-3 flex items-center gap-2 rounded-xl border bg-white px-3"><Search size={15} className="shrink-0 text-muted-foreground"/><input aria-label="Search shelter stays" className="h-10 min-w-0 flex-1 bg-transparent text-xs outline-none" value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} placeholder="Search guest, stay ID, gender, origin or notes"/><Badge variant="secondary">{filteredStays.length}</Badge></div>
      <div className="mt-4 space-y-2">{visibleStays.map((stay) => <Card key={stay.stay_id}><CardContent className="p-3"><div className="flex items-start justify-between gap-2"><div className="min-w-0"><p className="text-xs font-semibold">{stay.display_name || "Walk-in guest"}</p><p className="mt-1 text-[10px] text-muted-foreground">{stay.stay_id} · {stay.beds || 1} bed(s)</p></div><Badge variant={stay.status === "CHECKED_IN" ? "success" : "secondary"}>{stay.status}</Badge></div><div className="mt-2 grid grid-cols-2 gap-2 text-[10px] text-muted-foreground"><span>Age: {stay.approx_age ?? "Not recorded"}</span><span>Gender: {stay.gender || "Not recorded"}</span><span>Home state: {stay.home_state || "Not recorded"}</span><span className="col-span-2">Checked in by: {stay.recorded_by_name || stay.recorded_by_display_name || stay.recorded_by_email || (stay.recorded_by_role ? stay.recorded_by_role[0].toUpperCase()+stay.recorded_by_role.slice(1) : "Operator")} ({stay.recorded_by_role || "operator"})</span></div>{stay.reason && <p className="mt-2 text-xs text-muted-foreground">{stay.reason}</p>}{stay.status === "CHECKED_IN" && <Button size="sm" variant="outline" className="mt-3" disabled={busy === stay.stay_id} onClick={() => checkout(stay)}>{busy === stay.stay_id ? "Saving…" : "Check out guest"}</Button>}</CardContent></Card>)}{!visibleStays.length && <div className="rounded-xl border border-dashed p-6 text-center text-xs text-muted-foreground">No stays match this view.</div>}</div>
      <PaginationControls page={page} pageSize={pageSize} total={filteredStays.length} onPageChange={setPage} itemLabel="stays"/>
    </section></>}
    <AdminNav/>
  </main>;
}
