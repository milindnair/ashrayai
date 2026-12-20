"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowLeft, BedDouble, CheckCircle2, Clock3, MapPin, RefreshCw, ShieldCheck, UserRound } from "lucide-react";
import { getAdminRequests, adminConfirmCheckIn, adminUpdateIncidentStatus } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { toast } from "sonner";

const statusLabel = {
  SUBMITTED: "Submitted", UNDER_REVIEW: "Under review", MATCHED: "Shelter matched", RESERVED: "Beds reserved",
  RESCUE_ASSIGNED: "Rescue assigned", ARRIVED: "Arrived", ARRIVAL_REPORTED: "Arrival reported", CHECKED_IN: "Checked in",
  COMPLETED: "Completed", CANCELLED: "Cancelled", EXPIRED: "Expired",
};

export default function AdminRequestsPage() {
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState("");
  const [filter, setFilter] = useState("ALL");

  async function load() {
    try {
      const data = await getAdminRequests();
      setItems(data.items || []);
    } catch (error) { toast.error(`Could not load all requests: ${error.message}`); }
    finally { setLoading(false); }
  }
  useEffect(() => { load(); }, []);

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

  const visible = items.filter((item) => filter === "ALL" || item.status === filter);
  return <main className="app-screen min-h-screen pb-10">
    <header className="flex items-center justify-between px-5 pt-5 pb-4"><div className="flex items-center gap-3"><Button asChild variant="outline" size="icon" className="rounded-full bg-white"><Link href="/admin"><ArrowLeft/></Link></Button><div><p className="eyebrow">CONTROL ROOM</p><h1 className="text-lg font-bold text-[#203c32]">All requests</h1></div></div><Button variant="outline" size="icon" onClick={() => { setLoading(true); load(); }} aria-label="Refresh requests"><RefreshCw size={16}/></Button></header>
    <div className="px-5"><p className="text-sm leading-5 text-muted-foreground">Requests from every registered citizen. Personal request history remains private under the citizen account.</p></div>
    <div className="mt-4 flex gap-2 overflow-x-auto px-5 pb-1">{[{v:"ALL",l:"All"},{v:"UNDER_REVIEW",l:"Review"},{v:"RESERVED",l:"Reserved"},{v:"ARRIVAL_REPORTED",l:"Arrivals"},{v:"CHECKED_IN",l:"Checked in"}].map((option) => <Button key={option.v} size="sm" variant={filter === option.v ? "default" : "outline"} onClick={() => setFilter(option.v)}>{option.l}</Button>)}</div>
    {loading ? <div className="mx-5 mt-5 space-y-3"><Skeleton className="h-48"/><Skeleton className="h-48"/></div> : !visible.length ? <div className="mx-5 mt-8 rounded-2xl border border-dashed p-8 text-center"><CheckCircle2 className="mx-auto text-primary"/><p className="mt-2 text-sm font-semibold text-[#344a3c]">No requests in this view</p><p className="mt-1 text-xs text-muted-foreground">Try another status filter or refresh the queue.</p></div> : <div className="mx-5 mt-5 space-y-4">{visible.map((item) => {
      const reservationId = item.reservation_id || (item.type === "reservation" ? item.id : null);
      const incidentId = item.incident_id || (item.type === "incident" ? item.id : null);
      return <Card key={item.id}><CardContent className="p-4">
        <div className="flex items-start justify-between gap-2"><div className="min-w-0"><Badge variant="secondary">{item.type === "reservation" ? "Direct shelter reservation" : "Emergency request"}</Badge><h2 className="mt-2 text-sm font-bold text-[#2b4236]">{item.user_name || "Citizen account"}</h2><p className="mt-1 truncate text-[10px] text-muted-foreground">{item.user_email || item.user_id || "User details unavailable"}</p></div><Badge variant={item.status === "CHECKED_IN" ? "success" : item.status === "CANCELLED" ? "destructive" : "warning"}>{statusLabel[item.status] || item.status}</Badge></div>
        <div className="mt-3 grid grid-cols-2 gap-2 rounded-xl bg-muted p-3"><div><p className="text-[9px] uppercase tracking-wider text-muted-foreground">People / beds</p><p className="mt-1 text-xs font-semibold text-[#3b5143]">{item.group_size || item.beds_requested || 1}</p></div><div><p className="text-[9px] uppercase tracking-wider text-muted-foreground">Group type</p><p className="mt-1 text-xs font-semibold capitalize text-[#3b5143]">{item.group_type || "Individual"}</p></div><div className="col-span-2"><p className="text-[9px] uppercase tracking-wider text-muted-foreground">Reported location</p><p className="mt-1 flex items-center gap-1 text-xs text-[#3b5143]"><MapPin size={12}/>{item.location_label || "Not provided"}</p></div></div>
        {item.transcript && <div className="mt-3 rounded-lg border p-3"><p className="text-[9px] font-bold uppercase tracking-wider text-muted-foreground">Citizen message</p><p className="mt-1 text-xs leading-5 text-[#425548]">{item.transcript}</p></div>}
        {(item.shelter_name || item.shelter_id) && <div className="mt-3 flex items-start gap-2 rounded-lg bg-[#f3f7f3] p-3"><BedDouble size={15} className="mt-0.5 text-primary"/><div><p className="text-xs font-semibold text-[#31483a]">{item.shelter_name || item.shelter_id}</p><p className="mt-1 text-[10px] text-muted-foreground">Reservation: {reservationId || "Not linked"}</p></div></div>}
        <p className="mt-3 flex items-center gap-1 text-[10px] text-muted-foreground"><Clock3 size={12}/>{item.created_at ? new Date(item.created_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" }) : "Date unavailable"}</p>
        <div className="mt-4 flex flex-wrap gap-2">
          {incidentId && ["SUBMITTED", "UNDER_REVIEW"].includes(item.status) && <Button size="sm" variant="outline" disabled={busy === `${incidentId}:UNDER_REVIEW`} onClick={() => updateStatus(item, "UNDER_REVIEW")}>Mark reviewing</Button>}
          {incidentId && ["SUBMITTED", "UNDER_REVIEW", "RESERVED"].includes(item.status) && <Button size="sm" variant="outline" disabled={busy === `${incidentId}:RESCUE_ASSIGNED`} onClick={() => updateStatus(item, "RESCUE_ASSIGNED")}>Mark rescue assigned</Button>}
          {item.status === "ARRIVAL_REPORTED" && reservationId && <Button size="sm" variant="accent" disabled={busy === reservationId} onClick={() => confirmCheckIn(item)}>{busy === reservationId ? "Confirming…" : "Confirm physical check-in"}</Button>}
          {incidentId && ["CHECKED_IN", "RESCUE_ASSIGNED", "ARRIVED"].includes(item.status) && <Button size="sm" variant="outline" disabled={busy === `${incidentId}:COMPLETED`} onClick={() => updateStatus(item, "COMPLETED")}>Complete request</Button>}
        </div>
      </CardContent></Card>;
    })}</div>}
    <div className="mx-5 mt-5 flex items-start gap-2 text-[10px] leading-4 text-muted-foreground"><ShieldCheck size={13} className="mt-0.5 shrink-0"/> This screen is served by the administrator-only API. Accounts must belong to a Cognito admin group; a browser role selector cannot grant this permission.</div>
  </main>;
}
