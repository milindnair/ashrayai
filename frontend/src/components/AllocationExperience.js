"use client";
import { Activity, CheckCircle2, Circle, Loader2, MapPin, Search, ShieldCheck, Sparkles, Users } from "lucide-react";

const iconByStep = {
  intake: Users,
  transcription: Activity,
  triage: Users,
  triage_agent: Sparkles,
  photo_extraction: Activity,
  location_resolution: MapPin,
  shelter_search: Search,
  allocation_agent: Sparkles,
  sanitation_check: ShieldCheck,
  reservation: ShieldCheck,
  complete: CheckCircle2,
};

function EventStatus({ status }) {
  if (status === "in_progress") return <Loader2 className="h-4 w-4 animate-spin text-emerald-700" />;
  if (status === "completed") return <CheckCircle2 className="h-4 w-4 text-emerald-700" />;
  if (status === "blocked" || status === "failed") return <Circle className="h-4 w-4 text-amber-600" />;
  return <Circle className="h-4 w-4 text-slate-400" />;
}

export default function AllocationExperience({
  mode = "matching",
  currentMessage = "Reading your request and preparing the shelter search",
  events = [],
  shelterName = "",
  message = "",
  agentMode = "strands_groq_pending",
}) {
  const complete = mode === "matched" || mode === "review";
  const matched = mode === "matched";
  const latestEvents = events.slice(-6).reverse();
  const candidateEvent = [...events].reverse().find((event) => event.step === "shelter_search" && event.details?.candidate_count != null);
  const candidateCount = candidateEvent?.details?.candidate_count;
  const reservationEvent = [...events].reverse().find((event) => event.step === "reservation" && event.status === "completed");
  const selectionBasis = reservationEvent?.details?.selection_basis || [];
  const modeLabel = String(agentMode || "").startsWith("strands_groq")
    ? "STRANDS + GROQ AGENTS"
    : agentMode === "hybrid_fallback" ? "SAFE FALLBACK MATCHING" : "LIVE MATCHING WORKFLOW";
  const heading = complete
    ? (matched ? "Shelter secured" : "Request sent for review")
    : "Finding the right shelter";
  const liveMessage = complete ? (message || currentMessage) : currentMessage;

  return (
    <section className="agent-activity-panel" role="status" aria-live="polite" aria-label="Live shelter allocation activity">
      <div className="agent-activity-topline">
        <div className="agent-activity-brand">
          <span className={`agent-activity-mark ${complete ? "agent-activity-mark-done" : ""}`}>
            {complete ? (matched ? <ShieldCheck size={17} /> : <Activity size={17} />) : <Sparkles size={17} />}
          </span>
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <span className="agent-activity-kicker">ASHRAYAI</span>
              <span className={`agent-live-pill ${complete ? "agent-live-pill-done" : ""}`}>
                <i /> {complete ? "UPDATE" : modeLabel}
              </span>
            </div>
            <h2 className="agent-activity-title">{heading}</h2>
          </div>
        </div>
        {!complete && <span className="agent-thinking-dots" aria-label="Agents working"><i/><i/><i/></span>}
      </div>

      <div className={`agent-current-message ${complete ? "agent-current-message-done" : ""}`}>
        <span className="agent-current-indicator">{complete ? <CheckCircle2 size={17}/> : <span/>}</span>
        <div className="min-w-0 flex-1">
          <p key={liveMessage} className="agent-current-text">{liveMessage}</p>
          {!complete && <p className="agent-current-subtext">Hang tight. We’re checking verified capacity, safety and suitability.</p>}
          {complete && matched && shelterName && <p className="agent-current-subtext">Matched shelter: {shelterName}</p>}
        </div>
      </div>

      {candidateCount != null && (
        <div className="agent-result-chip"><Search size={13}/><b>{candidateCount}</b> compatible shelter {candidateCount === 1 ? "option" : "options"} found</div>
      )}

      {complete && matched && selectionBasis.length > 0 && (
        <div className="agent-selection-basis">
          <p>WHY THIS SHELTER</p>
          <div>{selectionBasis.slice(0, 4).map((factor) => <span key={factor}><CheckCircle2 size={11}/>{factor}</span>)}</div>
        </div>
      )}

      <div className="agent-event-heading"><Activity size={13}/> LIVE AGENT ACTIVITY</div>
      <div className="agent-event-list">
        {latestEvents.length ? latestEvents.map((event, index) => {
          const Icon = iconByStep[event.step] || Activity;
          return (
            <div className={`agent-event-row ${event.status === "in_progress" ? "agent-event-row-active" : ""}`} key={event.event_id || `${event.step}-${index}`}>
              <span className="agent-event-icon"><EventStatus status={event.status}/></span>
              <div className="min-w-0 flex-1">
                <p>{event.message || event.step}</p>
                {event.details?.shelter_name && event.step === "sanitation_check" && <small>{event.details.shelter_name}</small>}
                {event.details?.shortlist?.length > 0 && <small>Shortlist: {event.details.shortlist.slice(0, 2).map((item) => item.name).filter(Boolean).join(" · ")}</small>}
              </div>
              <Icon className="agent-event-trailing" size={14}/>
            </div>
          );
        }) : (
          <div className="agent-event-row agent-event-row-active"><span className="agent-event-icon"><Loader2 className="h-4 w-4 animate-spin text-emerald-700"/></span><p>Preparing the matching workflow…</p></div>
        )}
      </div>
      <div className="agent-activity-footer">
        <span>{complete ? "Your request status has been updated." : "Live updates from the intake and allocation agents"}</span>
        <span>{complete ? "Updated" : "Working"}</span>
      </div>
    </section>
  );
}
