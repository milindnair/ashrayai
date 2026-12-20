"use client";

import { useEffect, useState } from "react";
import { ChevronDown, ChevronUp, Clock3, RefreshCw, ShieldCheck } from "lucide-react";
import { getShelterTimeline, getIncidentTimeline } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";

const ROLE_LABELS = {
  admin: "Administrator",
  volunteer: "Volunteer",
  agent: "AI allocation",
  system: "System",
  citizen: "Citizen",
  operator: "Operator",
};

function signed(value) {
  const number = Number(value || 0);
  return number > 0 ? `+${number}` : String(number);
}

/** Format untrusted API timestamps without depending on dateStyle/timeStyle support. */
export function formatTimelineTimestamp(timestamp) {
  if (timestamp === null || timestamp === undefined || timestamp === "") {
    return "Timestamp unavailable";
  }

  let parsed;
  try {
    const milliseconds = typeof timestamp === "number"
      ? timestamp
      : Date.parse(String(timestamp));
    parsed = new Date(milliseconds);
    if (!Number.isFinite(parsed.getTime())) return "Timestamp unavailable";
  } catch {
    return "Timestamp unavailable";
  }

  try {
    return new Intl.DateTimeFormat("en-IN", {
      year: "numeric",
      month: "short",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
      timeZone: "Asia/Kolkata",
    }).format(parsed);
  } catch {
    try {
      const fallback = parsed.toLocaleString("en-IN");
      if (fallback && fallback !== "Invalid Date") return fallback;
    } catch {
      // Keep falling back; some embedded browsers have incomplete locale data.
    }
    try {
      return parsed.toISOString();
    } catch {
      return "Timestamp unavailable";
    }
  }
}

function BedDelta({ delta }) {
  if (!delta) return null;
  const rows = [
    ["Available", delta.available_beds],
    ["Occupied", delta.occupied_beds],
    ["Reserved", delta.reserved_beds],
  ].filter(([, value]) => Number(value || 0) !== 0);
  if (!rows.length) return null;
  return <div className="mt-2 flex flex-wrap gap-1.5" aria-label="Bed count deltas">
    {rows.map(([label, value]) => <span key={label} className="rounded-md bg-[#f1f5ef] px-2 py-1 text-[10px] font-semibold text-[#355747]">{label} {signed(value)}</span>)}
  </div>;
}

export default function TriageHandoffTimeline({ shelterId, incidentId, defaultOpen = false, compact = false }) {
  const [open, setOpen] = useState(defaultOpen);
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function load() {
    if (!shelterId && !incidentId) return;
    setLoading(true);
    setError("");
    try {
      const result = incidentId ? await getIncidentTimeline(incidentId) : await getShelterTimeline(shelterId);
      setItems(result.items || []);
    } catch (err) {
      setError(err.message || "Could not load the operational timeline");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (open && (shelterId || incidentId)) load();
    // The timeline is explicitly refreshed when opened; do not poll audit history.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, shelterId, incidentId]);

  if (!shelterId && !incidentId) return null;
  return <section className={`rounded-xl border bg-white ${compact ? "p-3" : "p-4"}`}>
    <div className="flex min-w-0 flex-wrap items-center justify-between gap-2">
      <div className="flex min-w-0 items-center gap-2">
        <ShieldCheck size={16} className="shrink-0 text-primary"/>
        <div className="min-w-0">
          <h3 className="text-sm font-bold text-[#294337]">Triage &amp; Handoff Timeline</h3>
          <p className="text-[10px] text-muted-foreground">Shelter decisions, operator actions and bed movements</p>
        </div>
      </div>
      <Button type="button" size="sm" variant="outline" onClick={() => setOpen((value) => !value)} aria-expanded={open}>
        {open ? "Hide timeline" : "View timeline"}
        {open ? <ChevronUp size={14} className="ml-1"/> : <ChevronDown size={14} className="ml-1"/>}
      </Button>
    </div>
    {open && <div className="mt-4 space-y-3">
      <div className="flex justify-end"><Button type="button" variant="ghost" size="sm" className="h-7 px-2 text-[10px]" onClick={load} disabled={loading}><RefreshCw size={12} className={`mr-1 ${loading ? "animate-spin" : ""}`}/> Refresh</Button></div>
      {loading && <div className="space-y-2"><div className="h-14 animate-pulse rounded-lg bg-muted"/><div className="h-14 animate-pulse rounded-lg bg-muted"/></div>}
      {!loading && error && <p role="alert" className="rounded-lg bg-rose-50 p-3 text-xs text-rose-800">{error}</p>}
      {!loading && !error && !items.length && <p className="rounded-lg border border-dashed p-4 text-center text-xs text-muted-foreground">No triage or handoff events recorded for this request or shelter yet.</p>}
      {!loading && !error && items.map((event, index) => <article key={`${event.event_type}-${event.timestamp}-${index}`} className="relative border-l-2 border-[#dce9dd] pl-3">
        <div className="absolute -left-[5px] top-1 h-2 w-2 rounded-full bg-[#438463] ring-2 ring-white"/>
        <div className="flex min-w-0 flex-wrap items-start justify-between gap-2">
          <div className="min-w-0"><p className="text-xs font-semibold text-[#30483a]">{event.title}</p>{event.shelter_name && <p className="mt-0.5 text-[10px] text-muted-foreground">{event.shelter_name}</p>}</div>
          {event.source && <Badge variant={event.source === "AUTO_FULL_CAPACITY" ? "warning" : "secondary"}>{event.source === "AUTO_FULL_CAPACITY" ? "Automatic SOS" : "Manual SOS"}</Badge>}
        </div>
        {event.summary && <p className="mt-1 text-[11px] leading-4 text-muted-foreground">{event.summary}</p>}
        <p className="mt-1 text-[10px] font-medium text-[#52675a]">{event.actor_name} · {ROLE_LABELS[event.actor_role] || event.actor_role}</p>
        <p className="mt-1 flex items-center gap-1 text-[10px] text-muted-foreground"><Clock3 size={11}/><time dateTime={event.timestamp || undefined} title={event.timestamp || undefined}>{formatTimelineTimestamp(event.timestamp)}</time></p>
        <BedDelta delta={event.bed_delta}/>
        {!!event.selection_basis?.length && <div className="mt-2 rounded-lg bg-[#f7f9f5] p-2"><p className="text-[9px] font-bold uppercase tracking-wider text-[#66806e]">Why this shelter / routing basis</p><ul className="mt-1 list-disc space-y-1 pl-4 text-[10px] leading-4 text-[#52675a]">{event.selection_basis.map((basis, basisIndex) => <li key={basisIndex}>{basis}</li>)}</ul></div>}
        {event.reason && <p className="mt-1 text-[10px] text-muted-foreground">Reason: {event.reason}</p>}
      </article>)}
      <p className="border-t pt-2 text-[9px] leading-4 text-muted-foreground">Privacy: this feed contains operational attribution and aggregate bed movements only. Guest names, contact details, emails, Cognito identifiers, transcripts and personal notes are excluded.</p>
    </div>}
  </section>;
}
