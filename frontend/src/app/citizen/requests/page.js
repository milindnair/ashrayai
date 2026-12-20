"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowLeft, BedDouble, CheckCircle2, Clock3, FileText, MapPin, ShieldCheck } from "lucide-react";
import BottomNav from "@/components/BottomNav";
import { getRequests, reportArrival } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { toast } from "sonner";

const stages = ["SUBMITTED", "UNDER_REVIEW", "RESERVED", "RESCUE_ASSIGNED", "ARRIVED", "ARRIVAL_REPORTED", "CHECKED_IN"];
const labels = {
  SUBMITTED: "Request submitted", UNDER_REVIEW: "Being reviewed", MATCHED: "Shelter matched",
  RESERVED: "Beds reserved", RESCUE_ASSIGNED: "Rescue assigned", ARRIVED: "Arrived at shelter",
  ARRIVAL_REPORTED: "Arrival reported · staff confirmation pending", CHECKED_IN: "Checked in",
  CANCELLED: "Cancelled", COMPLETED: "Completed", EXPIRED: "Expired",
};
function statusStep(status) { const idx = stages.indexOf(status); return idx < 0 ? 0 : idx; }

async function getArrivalCoordinates() {
  if (!navigator.geolocation) return {};
  return new Promise((resolve) => navigator.geolocation.getCurrentPosition(
    (position) => resolve({ latitude: position.coords.latitude, longitude: position.coords.longitude }),
    () => resolve({}),
    { enableHighAccuracy: true, timeout: 7000, maximumAge: 30000 },
  ));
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
  useEffect(() => { load(); }, []);

  async function checkIn(item) {
    const reservationId = item.reservation_id || (item.type === "reservation" ? item.id : "");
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

  return <main className="app-screen min-h-screen pb-28">
    <header className="flex items-center gap-3 px-5 pt-5 pb-4"><Button asChild variant="outline" size="icon" className="rounded-full bg-white"><Link href="/citizen/profile" aria-label="Back to profile"><ArrowLeft/></Link></Button><div><p className="eyebrow">YOUR ACTIVITY</p><h1 className="text-lg font-bold text-[#203c32]">Past requests</h1></div></header>
    <div className="px-5"><p className="text-sm leading-5 text-muted-foreground">Follow each request from submission through shelter allocation and arrival.</p></div>
    {loading ? <div className="mx-5 mt-5 space-y-3"><Skeleton className="h-36"/><Skeleton className="h-36"/></div> : !items.length ? <div className="mx-5 mt-8 empty-state"><FileText size={25}/><p className="mt-2 text-sm font-bold">No requests yet</p><p className="mt-1 text-xs">Your shelter requests and emergency reports will appear here.</p><Button asChild variant="link" className="mt-3"><Link href="/citizen/report">Create a request <span aria-hidden>→</span></Link></Button></div> : <div className="mx-5 mt-5 space-y-4">{items.map((item) => {
      const status = item.status || "SUBMITTED";
      const current = statusStep(status);
      const cancelled = ["CANCELLED", "EXPIRED"].includes(status);
      const reservationId = item.reservation_id || (item.type === "reservation" ? item.id : "");
      return <Card key={item.id || item.incident_id || item.reservation_id}><CardContent className="p-4">
        <div className="flex items-start justify-between gap-2"><div className="min-w-0"><Badge variant="secondary">{item.type === "reservation" ? "Shelter request" : "Emergency request"}</Badge><h2 className="mt-2 text-sm font-bold text-[#2b4236]">{item.shelter_name || item.transcript?.slice(0, 48) || `Request ${String(item.id || "").slice(-6)}`}</h2><p className="mt-1 text-[10px] text-muted-foreground">{item.created_at ? new Date(item.created_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" }) : "Date unavailable"}</p></div><Badge className="shrink-0" variant={cancelled ? "destructive" : status === "CHECKED_IN" ? "success" : "warning"}>{labels[status] || status.replaceAll("_", " ")}</Badge></div>
        {(item.type === "reservation" || item.shelter_name) && <div className="mt-3 flex gap-3 rounded-xl bg-muted p-3"><BedDouble size={16} className="mt-0.5 text-primary"/><div><p className="text-xs font-bold text-[#46594b]">{item.beds_requested} bed(s) reserved/requested</p><p className="mt-0.5 text-[10px] text-muted-foreground">{item.shelter_name || item.shelter_id}</p>{reservationId && <p className="mt-1 text-[9px] text-muted-foreground">Reservation {reservationId}</p>}</div></div>}
        {!cancelled && <div className="mt-5"><div className="flex items-center justify-between">{stages.map((stage, index) => <span key={stage} className={`h-2 flex-1 rounded-full ${index <= current ? "bg-primary" : "bg-[#e9ece6]"} ${index ? "ml-1" : ""}`}/>)}</div><div className="mt-2 flex items-center justify-between text-[9px] text-muted-foreground"><span>Submitted</span><span>Checked in</span></div><div className="mt-3 flex items-center gap-2 text-xs font-semibold text-primary"><CheckCircle2 size={14}/>{labels[status] || status}</div></div>}
        {item.transcript && <p className="mt-3 line-clamp-2 text-xs leading-5 text-muted-foreground">“{item.transcript}”</p>}
        {item.allocation_message && <p className="mt-3 rounded-lg bg-amber-50 p-3 text-[11px] leading-5 text-amber-800">{item.allocation_message}</p>}
        {reservationId && ["RESERVED", "RESCUE_ASSIGNED", "ARRIVED"].includes(status) && <div className="mt-4 rounded-xl border border-[#dce8dd] bg-[#f7faf6] p-3"><div className="flex items-start gap-2"><MapPin size={15} className="mt-0.5 text-primary"/><div><p className="text-xs font-semibold text-[#30473a]">At the shelter?</p><p className="mt-1 text-[10px] leading-4 text-muted-foreground">Report your arrival. Shelter staff will verify it and complete your check-in.</p></div></div><Button className="mt-3 w-full" variant="accent" onClick={() => checkIn(item)} disabled={arrivalBusy === reservationId}>{arrivalBusy === reservationId ? "Reporting arrival…" : "I've arrived · Check in"}</Button></div>}
        {status === "ARRIVAL_REPORTED" && <div className="mt-4 flex items-start gap-2 rounded-xl bg-amber-50 p-3 text-amber-900"><ShieldCheck size={16} className="mt-0.5 shrink-0"/><div><p className="text-xs font-semibold">Arrival reported</p><p className="mt-1 text-[10px] leading-4">Your reserved beds remain held. Please show your reservation to shelter staff so they can confirm check-in.</p></div></div>}
        {status === "CHECKED_IN" && <div className="mt-4 flex items-center gap-2 rounded-xl bg-emerald-50 p-3 text-emerald-800"><CheckCircle2 size={16}/><p className="text-xs font-semibold">Your shelter check-in is confirmed.</p></div>}
      </CardContent></Card>;
    })}</div>}
    <div className="mx-5 mt-5 flex items-start gap-2 text-[10px] leading-4 text-muted-foreground"><Clock3 size={13} className="mt-0.5"/> A citizen arrival report is not the final occupancy check. Shelter staff confirm physical check-in so bed counts remain accurate.</div><BottomNav/>
  </main>;
}
