"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowLeft, BedDouble, CheckCircle2, Clock3, FileText, MapPin, ShieldCheck, Truck } from "lucide-react";
import BottomNav from "@/components/BottomNav";
import { getRequests, reportArrival } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { toast } from "sonner";
import { getAshrayLocation } from "@/lib/map-constants";

const volunteerStages = [
  { key: "SUBMITTED", label: "Submitted" }, { key: "RESERVED", label: "Shelter reserved" },
  { key: "RESCUE_ASSIGNED", label: "Volunteer assigned" }, { key: "PICKED_UP", label: "Picked up" },
  { key: "ARRIVAL_REPORTED", label: "At shelter" }, { key: "CHECKED_IN", label: "Admin check-in" },
  { key: "COMPLETED", label: "Completed" },
];
const selfStages = [
  { key: "SUBMITTED", label: "Submitted" }, { key: "RESERVED", label: "Shelter reserved" },
  { key: "ARRIVAL_REPORTED", label: "At shelter" }, { key: "CHECKED_IN", label: "Admin check-in" },
  { key: "COMPLETED", label: "Completed" },
];
const labels = {
  SUBMITTED: "Request submitted", UNDER_REVIEW: "Being reviewed", MATCHED: "Shelter matched",
  RESERVED: "Beds reserved", RESCUE_ASSIGNED: "Volunteer assigned", PICKED_UP: "Citizen picked up",
  ARRIVED: "Arrived at shelter", ARRIVAL_REPORTED: "Arrival reported · admin confirmation pending",
  CHECKED_IN: "Shelter check-in confirmed", COMPLETED: "Completed", CANCELLED: "Cancelled", EXPIRED: "Expired",
};
function journeyFor(item) {
  const hasVolunteer = Boolean(item.volunteer_id);
  const stages = hasVolunteer ? volunteerStages : selfStages;
  const status = item.status || "SUBMITTED";
  const aliases = { MATCHED: "RESERVED", ARRIVED: "ARRIVAL_REPORTED" };
  const effective = aliases[status] || status;
  let current = stages.findIndex((stage) => stage.key === effective);
  if (status === "UNDER_REVIEW") current = 0;
  if (current < 0) current = status === "COMPLETED" ? stages.length - 1 : 0;
  return { stages, current, completed: status === "COMPLETED" };
}
async function getArrivalCoordinates() {
  try {
    const point = await getAshrayLocation({ timeout: 7000, maximumAge: 30000 });
    return { latitude: point.latitude, longitude: point.longitude };
  } catch {
    return {};
  }
}

export default function RequestsPage() {
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [arrivalBusy, setArrivalBusy] = useState("");
  async function load() {
    try { const data = await getRequests(); setItems(data.items || []); }
    catch (error) { toast.error(`Could not load requests: ${error.message}`); }
    finally { setLoading(false); }
  }
  useEffect(() => { load(); const timer = setInterval(load, 20000); return () => clearInterval(timer); }, []);

  async function reportDirectArrival(item) {
    const reservationId = item.reservation_id;
    if (!reservationId) return;
    setArrivalBusy(reservationId);
    try {
      const coordinates = await getArrivalCoordinates();
      const result = await reportArrival(reservationId, coordinates);
      toast.success(result.message || "Arrival reported to shelter staff");
      await load();
    } catch (error) { toast.error(error.message || "Could not report your arrival"); }
    finally { setArrivalBusy(""); }
  }

  return <main className="app-screen min-h-screen space-y-6 overflow-x-hidden pb-28">
    <header className="flex items-center gap-3 px-5 pt-5 pb-4"><Button asChild variant="outline" size="icon" className="rounded-full bg-white"><Link href="/citizen/profile" aria-label="Back to profile"><ArrowLeft/></Link></Button><div><p className="eyebrow">YOUR ACTIVITY</p><h1 className="text-lg font-bold text-[#203c32]">Past requests</h1></div></header>
    <div className="px-5"><p className="text-sm leading-5 text-muted-foreground">Follow your request through shelter allocation, volunteer pickup and staff check-in.</p></div>
    {loading ? <div className="mx-5 mt-5 space-y-3"><Skeleton className="h-40"/><Skeleton className="h-40"/></div> : !items.length ? <div className="mx-5 mt-8 empty-state"><FileText size={25}/><p className="mt-2 text-sm font-bold">No requests yet</p><p className="mt-1 text-xs">Your emergency reports will appear here.</p><Button asChild variant="link" className="mt-3"><Link href="/citizen/report">Create a request <span aria-hidden>→</span></Link></Button></div> : <div className="mx-5 mt-5 space-y-4">{items.map((item) => {
      const status = item.status || "SUBMITTED";
      const journey = journeyFor(item);
      const cancelled = ["CANCELLED", "EXPIRED"].includes(status);
      const reservationId = item.reservation_id || (item.type === "reservation" ? item.id : "");
      return <Card key={item.id || item.incident_id || item.reservation_id}><CardContent className="p-4">
        <div className="flex items-start justify-between gap-2"><div className="min-w-0"><Badge variant="secondary">Emergency request</Badge><h2 className="mt-2 text-sm font-bold text-[#2b4236]">{item.shelter_name || item.transcript?.slice(0, 48) || `Request ${String(item.id || "").slice(-6)}`}</h2><p className="mt-1 text-[10px] text-muted-foreground">{item.created_at ? new Date(item.created_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" }) : "Date unavailable"}</p></div><Badge className="shrink-0" variant={cancelled ? "destructive" : ["CHECKED_IN", "COMPLETED"].includes(status) ? "success" : "warning"}>{labels[status] || status.replaceAll("_", " ")}</Badge></div>
        {(item.shelter_name || reservationId) && <div className="mt-3 flex gap-3 rounded-xl bg-muted p-3"><BedDouble size={16} className="mt-0.5 text-primary"/><div><p className="text-xs font-bold text-[#46594b]">{item.beds_requested || item.group_size || 1} bed(s) reserved/requested</p><p className="mt-0.5 text-[10px] text-muted-foreground">{item.shelter_name || item.shelter_id || "Shelter matching in progress"}</p>{reservationId && <p className="mt-1 text-[9px] text-muted-foreground">Reservation {reservationId}</p>}</div></div>}
        {item.volunteer_name && <div className="mt-3 flex items-center gap-2 rounded-lg border border-[#dce8dd] bg-[#f6faf6] p-3"><Truck size={15} className="text-primary"/><div><p className="text-xs font-semibold text-[#31483a]">{item.volunteer_name} is responding</p><p className="mt-0.5 text-[10px] text-muted-foreground">Your request has been accepted by a nearby volunteer.</p></div></div>}
        {!cancelled && <div className="mt-5"><div className="flex items-center gap-1">{journey.stages.map((stage, index) => <span key={stage.key} title={stage.label} className={`h-2 flex-1 rounded-full transition-colors ${index <= journey.current ? "bg-primary" : "bg-[#e9ece6]"}`}/>)}</div><div className="mt-2 flex items-start justify-between gap-2 text-[9px] text-muted-foreground"><span>{journey.stages[0].label}</span><span className="text-right">{journey.stages[journey.stages.length - 1].label}</span></div><div className={`mt-3 flex items-center gap-2 text-xs font-semibold ${journey.completed ? "text-emerald-700" : "text-primary"}`}><CheckCircle2 size={14}/>{journey.completed ? "All response steps completed" : (labels[status] || status)}</div></div>}
        {item.transcript && <p className="mt-3 line-clamp-2 text-xs leading-5 text-muted-foreground">“{item.transcript}”</p>}
        {item.allocation_message && <p className="mt-3 rounded-lg bg-amber-50 p-3 text-[11px] leading-5 text-amber-800">{item.allocation_message}</p>}
        {item.location_warning && <p className="mt-3 rounded-lg bg-amber-50 p-3 text-[11px] leading-5 text-amber-800">Location note: {item.location_warning}</p>}
        {reservationId && status === "RESERVED" && !item.volunteer_id && <div className="mt-4 rounded-xl border border-[#dce8dd] bg-[#f7faf6] p-3"><div className="flex items-start gap-2"><MapPin size={15} className="mt-0.5 text-primary"/><div><p className="text-xs font-semibold text-[#30473a]">Going to the shelter yourself?</p><p className="mt-1 text-[10px] leading-4 text-muted-foreground">You can report your arrival when you reach the shelter. Staff will confirm your check-in.</p></div></div><Button className="mt-3 w-full" variant="accent" onClick={() => reportDirectArrival(item)} disabled={arrivalBusy === reservationId}>{arrivalBusy === reservationId ? "Reporting arrival…" : "I've arrived at the shelter"}</Button></div>}
        {status === "RESCUE_ASSIGNED" && <div className="mt-4 rounded-xl bg-blue-50 p-3 text-blue-900"><p className="text-xs font-semibold">A volunteer has accepted your request.</p><p className="mt-1 text-[10px] leading-4">They are preparing to pick you up.</p></div>}
        {status === "PICKED_UP" && <div className="mt-4 rounded-xl bg-blue-50 p-3 text-blue-900"><p className="text-xs font-semibold">You have been picked up.</p><p className="mt-1 text-[10px] leading-4">Your volunteer is taking you to the matched shelter.</p></div>}
        {status === "ARRIVAL_REPORTED" && <div className="mt-4 flex items-start gap-2 rounded-xl bg-amber-50 p-3 text-amber-900"><ShieldCheck size={16} className="mt-0.5 shrink-0"/><div><p className="text-xs font-semibold">Arrived at shelter · staff confirmation pending</p><p className="mt-1 text-[10px] leading-4">The control room has been notified. Your beds remain reserved until staff confirm physical check-in.</p></div></div>}
        {status === "CHECKED_IN" && <div className="mt-4 rounded-xl bg-emerald-50 p-3 text-emerald-800"><p className="text-xs font-semibold">Shelter staff confirmed your check-in.</p><p className="mt-1 text-[10px] leading-4">The response team will close the request once the handoff is complete.</p></div>}
        {status === "COMPLETED" && <div className="mt-4 flex items-center gap-2 rounded-xl bg-emerald-50 p-3 text-emerald-800"><CheckCircle2 size={16}/><p className="text-xs font-semibold">Your shelter response has been completed.</p></div>}
      </CardContent></Card>;
    })}</div>}
    <div className="mx-5 mt-5 flex items-start gap-2 text-[10px] leading-4 text-muted-foreground"><Clock3 size={13} className="mt-0.5"/> Request status refreshes automatically. Shelter staff confirm physical check-in and close the response.</div><BottomNav/>
  </main>;
}
