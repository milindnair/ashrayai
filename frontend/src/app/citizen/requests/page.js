"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowLeft, BedDouble, CheckCircle2, Clock3, FileText } from "lucide-react";
import BottomNav from "@/components/BottomNav";
import { getRequests } from "@/lib/api";
import { getSession } from "@/lib/auth";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { toast } from "sonner";

const stages = ["SUBMITTED", "UNDER_REVIEW", "MATCHED", "RESERVED", "RESCUE_ASSIGNED", "ARRIVED", "CHECKED_IN"];
const labels = { SUBMITTED: "Request submitted", UNDER_REVIEW: "Being reviewed", MATCHED: "Shelter matched", RESERVED: "Beds reserved", RESCUE_ASSIGNED: "Rescue assigned", ARRIVED: "Arrived at shelter", CHECKED_IN: "Checked in", CANCELLED: "Cancelled", COMPLETED: "Completed", EXPIRED: "Expired" };
function statusStep(status) { const idx = stages.indexOf(status); return idx < 0 ? 0 : idx; }

export default function RequestsPage() {
  const [items, setItems] = useState([]); const [loading, setLoading] = useState(true);
  useEffect(() => { const user = getSession(); getRequests(user?.user_id || "citizen-demo-user").then((d) => setItems(d.items || [])).catch((e) => { toast.error(`Could not load requests: ${e.message}`); }).finally(() => setLoading(false)); }, []);
  return <main className="app-screen min-h-screen pb-28">
    <header className="flex items-center gap-3 px-5 pt-5 pb-4"><Button asChild variant="outline" size="icon" className="rounded-full bg-white"><Link href="/citizen/profile" aria-label="Back to profile"><ArrowLeft/></Link></Button><div><p className="eyebrow">YOUR ACTIVITY</p><h1 className="text-lg font-bold text-[#203c32]">Past requests</h1></div></header>
    <div className="px-5"><p className="text-sm leading-5 text-muted-foreground">Follow each request from submission through shelter allocation and arrival.</p></div>
    {loading ? <div className="mx-5 mt-5 space-y-3"><Skeleton className="h-36"/><Skeleton className="h-36"/></div> : !items.length ? <div className="mx-5 mt-8 empty-state"><FileText size={25}/><p className="mt-2 text-sm font-bold">No requests yet</p><p className="mt-1 text-xs">Your shelter requests and emergency reports will appear here.</p><Button asChild variant="link" className="mt-3"><Link href="/citizen/report">Create a request <span aria-hidden>→</span></Link></Button></div> : <div className="mx-5 mt-5 space-y-4">{items.map((item) => {
      const status = item.status || "SUBMITTED"; const current = statusStep(status); const cancelled = ["CANCELLED", "EXPIRED"].includes(status);
      return <Card key={item.id || item.incident_id || item.reservation_id}><CardContent className="p-4">
        <div className="flex items-start justify-between gap-2"><div className="min-w-0"><Badge variant="secondary">{item.type === "reservation" ? "Shelter request" : "Emergency request"}</Badge><h2 className="mt-2 text-sm font-bold text-[#2b4236]">{item.shelter_name || item.transcript?.slice(0, 48) || `Request ${String(item.id || "").slice(-6)}`}</h2><p className="mt-1 text-[10px] text-muted-foreground">{item.created_at ? new Date(item.created_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" }) : "Date unavailable"}</p></div><Badge className="shrink-0" variant={cancelled ? "destructive" : status === "CHECKED_IN" ? "success" : "warning"}>{labels[status] || status.replaceAll("_", " ")}</Badge></div>
        {(item.type === "reservation" || item.shelter_name) && <div className="mt-3 flex gap-3 rounded-xl bg-muted p-3"><BedDouble size={16} className="mt-0.5 text-primary"/><div><p className="text-xs font-bold text-[#46594b]">{item.beds_requested} bed(s) requested</p><p className="mt-0.5 text-[10px] text-muted-foreground">{item.shelter_name || item.shelter_id}</p>{item.reservation_id && <p className="mt-1 text-[9px] text-muted-foreground">Reservation {item.reservation_id}</p>}</div></div>}
        {!cancelled && <div className="mt-5"><div className="flex items-center justify-between">{stages.map((s, i) => <span key={s} className={`h-2 flex-1 rounded-full ${i <= current ? "bg-primary" : "bg-[#e9ece6]"} ${i ? "ml-1" : ""}`}/>)}</div><div className="mt-2 flex items-center justify-between text-[9px] text-muted-foreground"><span>Submitted</span><span>Checked in</span></div><div className="mt-3 flex items-center gap-2 text-xs font-semibold text-primary"><CheckCircle2 size={14}/>{labels[status] || status}</div></div>}
        {item.type === "incident" && item.transcript && <p className="mt-3 line-clamp-2 text-xs leading-5 text-muted-foreground">“{item.transcript}”</p>}
        {item.allocation_message && <p className="mt-3 rounded-lg bg-amber-50 p-3 text-[11px] leading-5 text-amber-800">{item.allocation_message}</p>}
      </CardContent></Card>;
    })}</div>}
    <div className="mx-5 mt-5 flex items-start gap-2 text-[10px] leading-4 text-muted-foreground"><Clock3 size={13} className="mt-0.5"/> Status updates depend on shelter and response-team confirmations. A submitted request does not mean a bed has been reserved.</div><BottomNav/>
  </main>;
}
