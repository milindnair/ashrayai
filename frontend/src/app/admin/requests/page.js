"use client";
import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { ArrowLeft, BedDouble, CheckCircle2, Clock3, MapPin, RefreshCw, Search, ShieldCheck } from "lucide-react";
import { getAdminRequests, adminConfirmCheckIn, adminCompleteIncident, adminUpdateIncidentStatus, checkoutReservation, checkoutShelterStay } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import TriageHandoffTimeline from "@/components/TriageHandoffTimeline";
import { PaginationControls } from "@/components/ShelterListControls";
import AdminNav from "@/components/AdminNav";
import { toast } from "sonner";

const PAGE_SIZE = 10;
const statusLabel = {
  SUBMITTED: "Submitted", UNDER_REVIEW: "Under review", MATCHED: "Shelter matched", RESERVED: "Beds reserved",
  RESCUE_ASSIGNED: "Volunteer assigned", PICKED_UP: "Citizen picked up", ARRIVED: "Arrived", ARRIVAL_REPORTED: "Arrival reported", CHECKED_IN: "Checked in",
  COMPLETED: "Completed", CHECKED_OUT: "Checked out", CANCELLED: "Cancelled", EXPIRED: "Expired", NOT_FOUND: "Not found / hold released",
};

function requestSearchText(item) {
  return [
    item.id, item.incident_id, item.reservation_id, item.stay_id, item.user_name, item.display_name,
    item.user_email, item.user_id, item.location_label, item.location_query, item.transcript,
    item.shelter_name, item.shelter_id, item.volunteer_name, item.volunteer_id, item.status,
    item.group_type, item.reason, item.home_state,
  ].filter(Boolean).join(" ").toLowerCase();
}

export default function AdminRequestsPage() {
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState("");
  const [filter, setFilter] = useState("ALL");
  const [typeFilter, setTypeFilter] = useState("ALL");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);

  async function load(showLoader = false) {
    if (showLoader) setLoading(true);
    try {
      const data = await getAdminRequests();
      setItems(data.items || []);
    } catch (error) { toast.error(`Could not load all requests: ${error.message}`); }
    finally { setLoading(false); }
  }
  useEffect(() => { load(true); const timer = setInterval(() => load(false), 8000); return () => clearInterval(timer); }, []);

  async function updateStatus(item, status) {
    const incidentId = item.incident_id || (item.type === "incident" ? item.id : null);
    if (!incidentId) return toast.error("This record has no linked incident to update");
    const key = `${incidentId}:${status}`;
    setBusy(key);
    try {
      await adminUpdateIncidentStatus(incidentId, status);
      toast.success(`Request updated: ${statusLabel[status] || status}`);
      await load();
    } catch (error) { toast.error(error.message); }
    finally { setBusy(""); }
  }

  async function confirmCheckIn(item) {
    const reservationId = item.reservation_id || (item.type === "reservation" ? item.id : null);
    if (!reservationId) return;
    setBusy(reservationId);
    try {
      await adminConfirmCheckIn(reservationId);
      toast.success("Shelter check-in confirmed and bed inventory updated");
      await load();
    } catch (error) { toast.error(error.message); }
    finally { setBusy(""); }
  }

  async function checkOut(item) {
    if (item.type === "walkin") {
      setBusy(item.stay_id);
      try { await checkoutShelterStay(item.shelter_id, item.stay_id, { note: "Checked out by admin from all requests" }); toast.success("Walk-in guest checked out"); await load(); }
      catch (error) { toast.error(error.message); }
      finally { setBusy(""); }
      return;
    }
    const reservationId = item.reservation_id || (item.type === "reservation" ? item.id : null);
    if (!reservationId) return;
    setBusy(`${reservationId}:checkout`);
    try { await checkoutReservation(reservationId); toast.success("Guest checked out and bed inventory released"); await load(); }
    catch (error) { toast.error(error.message); }
    finally { setBusy(""); }
  }

  async function completeRequest(item) {
    const incidentId = item.incident_id || item.id;
    if (!incidentId) return;
    setBusy(`${incidentId}:complete`);
    try {
      await adminCompleteIncident(incidentId);
      toast.success("Response marked completed");
      await load();
    } catch (error) { toast.error(error.message); }
    finally { setBusy(""); }
  }

  const filteredItems = useMemo(() => items.filter((item) => {
    const typeMatches = typeFilter === "ALL" || (typeFilter === "INCIDENTS" ? item.type === "incident" || item.type === "reservation" : item.type === "walkin");
    const statusMatches = filter === "ALL" || item.status === filter;
    const q = search.trim().toLowerCase();
    return typeMatches && statusMatches && (!q || requestSearchText(item).includes(q));
  }), [items, typeFilter, filter, search]);
  const pageCount = Math.max(1, Math.ceil(filteredItems.length / PAGE_SIZE));
  const safePage = Math.min(page, pageCount);
  const visible = filteredItems.slice((safePage - 1) * PAGE_SIZE, safePage * PAGE_SIZE);

  return <main className="app-screen min-h-screen space-y-6 overflow-x-hidden pb-28">
    <header className="flex min-w-0 flex-wrap items-center justify-between gap-2 px-5 pt-5 pb-4"><div className="flex items-center gap-3"><Button asChild variant="outline" size="icon" className="rounded-full bg-white"><Link href="/admin"><ArrowLeft/></Link></Button><div><p className="eyebrow">CONTROL ROOM</p><h1 className="text-lg font-bold text-[#203c32]">All requests</h1></div></div><Button variant="outline" size="icon" onClick={() => load(true)} aria-label="Refresh requests"><RefreshCw size={16}/></Button></header>
    <div className="px-5"><p className="text-sm leading-5 text-muted-foreground">Unified operations feed: citizen incidents, reservations and volunteer-recorded walk-in shelter entries. Volunteer check-ins appear here with the confirmer and timestamp.</p></div>
    <div className="mx-5 mt-4 flex items-center gap-2 rounded-xl border bg-white px-3"><Search size={16} className="shrink-0 text-muted-foreground"/><input aria-label="Search all requests" value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} placeholder="Search person, location, shelter, volunteer or ID" className="h-10 min-w-0 flex-1 bg-transparent text-xs outline-none"/><span className="text-[10px] text-muted-foreground">{filteredItems.length}</span></div>
    <div className="mt-4 flex gap-2 overflow-x-auto px-5 pb-1">{[{v:"ALL",l:"All activity"},{v:"INCIDENTS",l:"Incidents"},{v:"WALKINS",l:"Walk-in check-ins"}].map((option) => <Button key={option.v} size="sm" variant={typeFilter === option.v ? "default" : "outline"} onClick={() => { setTypeFilter(option.v); setPage(1); }}>{option.l}</Button>)}</div>
    <div className="mt-3 flex gap-2 overflow-x-auto px-5 pb-1">{[{v:"ALL",l:"All"},{v:"UNDER_REVIEW",l:"Review"},{v:"RESERVED",l:"Reserved"},{v:"RESCUE_ASSIGNED",l:"Volunteer assigned"},{v:"PICKED_UP",l:"Picked up"},{v:"ARRIVAL_REPORTED",l:"Arrivals"},{v:"CHECKED_IN",l:"Checked in"},{v:"CHECKED_OUT",l:"Checked out"},{v:"COMPLETED",l:"Completed"},{v:"NOT_FOUND",l:"Not found"}].map((option) => <Button key={option.v} size="sm" variant={filter === option.v ? "default" : "outline"} onClick={() => { setFilter(option.v); setPage(1); }}>{option.l}</Button>)}</div>
    {loading ? <div className="mx-5 mt-5 space-y-3"><Skeleton className="h-48"/><Skeleton className="h-48"/></div> : !visible.length ? <div className="mx-5 mt-8 rounded-2xl border border-dashed p-8 text-center"><CheckCircle2 className="mx-auto text-primary"/><p className="mt-2 text-sm font-semibold text-[#344a3c]">No requests in this view</p><p className="mt-1 text-xs text-muted-foreground">Try another search or status filter.</p></div> : <div className="mx-5 mt-5 space-y-4">{visible.map((item) => {
      const reservationId = item.reservation_id || (item.type === "reservation" ? item.id : null);
      const incidentId = item.incident_id || (item.type === "incident" ? item.id : null);
      return <Card key={`${item.type}:${item.id}`}><CardContent className="p-4">
        <div className="flex items-start justify-between gap-2"><div className="min-w-0"><Badge variant="secondary">{item.type === "walkin" ? "Walk-in register check-in" : item.type === "reservation" ? "Direct shelter reservation" : "Citizen emergency request"}</Badge><h2 className="mt-2 text-sm font-bold text-[#2b4236]">{item.type === "walkin" ? (item.display_name || "Walk-in guest") : (item.user_name || "Citizen account")}</h2><p className="mt-1 truncate text-[10px] text-muted-foreground">{item.type === "walkin" ? `Recorded by ${item.recorded_by_role || "operator"}` : (item.user_email || item.user_id || "User details unavailable")}</p></div><Badge variant={item.status === "CHECKED_IN" || item.status === "COMPLETED" ? "success" : item.status === "CANCELLED" ? "destructive" : "warning"}>{statusLabel[item.status] || item.status}</Badge></div>
        <div className="mt-3 grid grid-cols-2 gap-2 rounded-xl bg-muted p-3"><div><p className="text-[9px] uppercase tracking-wider text-muted-foreground">People / beds</p><p className="mt-1 text-xs font-semibold text-[#3b5143]">{item.group_size || item.beds_requested || 1}</p></div><div><p className="text-[9px] uppercase tracking-wider text-muted-foreground">{item.type === "walkin" ? "Approx. age" : "Group type"}</p><p className="mt-1 text-xs font-semibold capitalize text-[#3b5143]">{item.type === "walkin" ? (item.approx_age ?? "Not recorded") : (item.group_type || "Individual")}</p></div><div className="col-span-2"><p className="text-[9px] uppercase tracking-wider text-muted-foreground">{item.type === "walkin" ? "Shelter register" : "Reported location"}</p><p className="mt-1 flex items-center gap-1 text-xs text-[#3b5143]"><MapPin size={12}/>{item.type === "walkin" ? (item.shelter_name || item.shelter_id) : (item.location_label || "Not provided")}</p></div></div>
        {item.type === "walkin" && <div className="mt-3 rounded-lg border p-3"><p className="text-[9px] font-bold uppercase tracking-wider text-muted-foreground">Walk-in details</p><p className="mt-1 text-xs text-[#425548]">{[item.gender, item.home_state, item.reason].filter(Boolean).join(" · ") || "No additional details recorded"}</p></div>}
        {item.transcript && <div className="mt-3 rounded-lg border p-3"><p className="text-[9px] font-bold uppercase tracking-wider text-muted-foreground">Citizen message</p><p className="mt-1 text-xs leading-5 text-[#425548]">{item.transcript}</p></div>}
        {(item.shelter_name || item.shelter_id) && <div className="mt-3 flex items-start gap-2 rounded-lg bg-[#f3f7f3] p-3"><BedDouble size={15} className="mt-0.5 text-primary"/><div><p className="text-xs font-semibold text-[#31483a]">{item.shelter_name || item.shelter_id}</p><p className="mt-1 text-[10px] text-muted-foreground">Reservation: {reservationId || "Not linked"}</p></div></div>}
        {item.type === "incident" && (item.selection_basis?.length > 0 || item.allocation_message || item.agent_mode) && <details open className="mt-3 rounded-lg border border-[#dce8dd] bg-[#f7faf7] p-3"><summary className="cursor-pointer text-xs font-semibold text-[#294337]">Why was this shelter allocated?</summary>{item.shelter_name && <p className="mt-2 text-xs font-semibold text-[#344a3c]">Selected shelter: {item.shelter_name}</p>}{item.selection_basis?.length > 0 ? <ul className="mt-2 list-disc space-y-1 pl-4 text-[11px] leading-5 text-[#526257]">{item.selection_basis.slice(0, 9).map((reason, index) => <li key={index}>{reason}</li>)}</ul> : <p className="mt-2 text-[11px] leading-5 text-[#526257]">{item.allocation_message || "The request is awaiting a completed allocation explanation."}</p>}{item.allocation_shortlist?.length > 0 && <div className="mt-3 border-t pt-2"><p className="text-[10px] font-bold uppercase tracking-wide text-muted-foreground">Shelters evaluated</p><div className="mt-2 space-y-2">{item.allocation_shortlist.slice(0, 4).map((candidate, index) => <div key={candidate.shelter_id || index} className="rounded-md bg-white p-2 text-[10px] text-[#526257]"><p className="font-semibold text-[#344a3c]">{candidate.name || candidate.shelter_id}{candidate.shelter_id === item.shelter_id ? " · Selected" : ""}</p><p className="mt-1">{candidate.available_beds ?? "?"} free beds · {candidate.distance_km == null ? "distance unavailable" : `${candidate.distance_km} km`} · {candidate.occupancy_pct ?? "?"}% occupancy</p><p className="mt-1">Hygiene: {candidate.health_hygiene_status || "unreported"} · Food: {candidate.food_status || "unreported"} · Amenities: {candidate.amenity_status || "unreported"}</p></div>)}</div></div>}{item.agent_mode && <p className="mt-2 text-[10px] text-muted-foreground">Allocation mode: {item.agent_mode}</p>}</details>}
        {item.location_warning && <div className="mt-3 rounded-lg bg-amber-50 p-3 text-[11px] leading-5 text-amber-800">Location needs review: {item.location_warning}</div>}
        {(item.latitude != null && item.longitude != null) && <div className="mt-2 flex items-center justify-between gap-2"><span className="text-[10px] text-muted-foreground">Incident GPS: {Number(item.latitude).toFixed(4)}, {Number(item.longitude).toFixed(4)}{item.allocation_distance_km != null ? ` · ${item.allocation_distance_km} km from matched shelter` : " · shelter distance unavailable"}</span><a className="text-[10px] font-semibold text-primary underline" href={`https://www.google.com/maps/search/?api=1&query=${item.latitude},${item.longitude}`} target="_blank" rel="noreferrer">Open location</a></div>}
        {item.volunteer_name && <div className="mt-3 flex items-center gap-2 rounded-lg border border-[#dce8dd] bg-[#f6faf6] p-3"><ShieldCheck size={15} className="text-primary"/><div><p className="text-xs font-semibold text-[#31483a]">Volunteer: {item.volunteer_name}</p><p className="mt-1 text-[10px] text-muted-foreground">{item.pickup_started_at ? `Picked up ${new Date(item.pickup_started_at).toLocaleString("en-IN")}` : "Accepted the response request"}</p></div></div>}
        {item.checked_in_at && <div className="mt-3 rounded-lg border border-emerald-200 bg-emerald-50 p-3"><p className="text-xs font-semibold text-emerald-900">Physical check-in confirmed</p><p className="mt-1 text-[10px] text-emerald-800">{item.checked_in_by_name || item.checked_in_by_role || "Operator"} · {new Date(item.checked_in_at).toLocaleString("en-IN")}</p></div>}
        <p className="mt-3 flex items-center gap-1 text-[10px] text-muted-foreground"><Clock3 size={12}/>{item.created_at ? new Date(item.created_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" }) : "Date unavailable"}</p>
        <div className="mt-3"><TriageHandoffTimeline shelterId={item.shelter_id || item.matched_shelter_id} incidentId={incidentId} compact/></div>
        <div className="mt-4 flex flex-wrap gap-2">
          {incidentId && item.status === "SUBMITTED" && <Button size="sm" variant="outline" disabled={busy === `${incidentId}:UNDER_REVIEW`} onClick={() => updateStatus(item, "UNDER_REVIEW")}>Mark reviewing</Button>}
          {item.type === "walkin" && item.status === "CHECKED_IN" && <Button size="sm" variant="outline" disabled={busy === item.stay_id} onClick={() => checkOut(item)}>{busy === item.stay_id ? "Checking out…" : "Check out walk-in"}</Button>}
          {item.type !== "walkin" && item.status === "ARRIVAL_REPORTED" && reservationId && <Button size="sm" variant="accent" disabled={busy === reservationId} onClick={() => confirmCheckIn(item)}>{busy === reservationId ? "Confirming…" : "Confirm physical check-in"}</Button>}
          {["CHECKED_IN", "COMPLETED"].includes(item.status) && ["CHECKED_IN", "COMPLETED"].includes(item.reservation_status) && reservationId && <Button size="sm" variant="outline" disabled={busy === `${reservationId}:checkout`} onClick={() => checkOut(item)}>{busy === `${reservationId}:checkout` ? "Checking out…" : "Check out guest"}</Button>}
          {item.status === "CHECKED_IN" && incidentId && <Button size="sm" variant="default" disabled={busy === `${incidentId}:complete`} onClick={() => completeRequest(item)}>{busy === `${incidentId}:complete` ? "Completing…" : "Complete request"}</Button>}
          {item.status === "CHECKED_OUT" && incidentId && <Button size="sm" variant="default" disabled={busy === `${incidentId}:complete`} onClick={() => completeRequest(item)}>{busy === `${incidentId}:complete` ? "Completing…" : "Complete request"}</Button>}
        </div>
      </CardContent></Card>;
    })}</div>}
    {!loading && filteredItems.length > 0 && <div className="mx-5 mt-4"><PaginationControls page={safePage} pageSize={PAGE_SIZE} total={filteredItems.length} onPageChange={setPage} itemLabel="requests"/></div>}
    <div className="mx-5 mt-5 flex items-start gap-2 text-[10px] leading-4 text-muted-foreground"><ShieldCheck size={13} className="mt-0.5 shrink-0"/> This screen is served by the administrator-only API. Accounts must belong to a Cognito admin group; a browser role selector cannot grant this permission.</div>
    <AdminNav />
  </main>;
}
