"use client";
import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { ArrowLeft, Camera, CheckCircle2, MapPin, Mic, Send, ShieldCheck, StopCircle, Trash2, UploadCloud, Loader2 } from "lucide-react";
import { createIncident, getIncidentProgress, getTranscription, startTranscription, uploadPhoto } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Label } from "@/components/ui/label";
import { Checkbox } from "@/components/ui/checkbox";
import { Badge } from "@/components/ui/badge";
import { toast } from "sonner";
import AshrayLoader from "@/components/AshrayLoader";
import AllocationExperience from "@/components/AllocationExperience";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { DEMO_FIXED_GPS_ENABLED, DEMO_FIXED_LOCATION, getAshrayLocation } from "@/lib/map-constants";

export default function IncidentIntakePage({ mode = "citizen" }) {
  const router = useRouter();
  const recorderRef = useRef(null); const streamRef = useRef(null); const chunksRef = useRef([]); const timerRef = useRef(null);
  const [recording, setRecording] = useState(false); const [seconds, setSeconds] = useState(0); const [audioUrl, setAudioUrl] = useState("");
  const [transcript, setTranscript] = useState(""); const [language, setLanguage] = useState("auto"); const [detectedLanguage, setDetectedLanguage] = useState(""); const [jobId, setJobId] = useState(""); const [transcriptionStatus, setTranscriptionStatus] = useState("idle");
  const [photo, setPhoto] = useState(null); const [photoKey, setPhotoKey] = useState(""); const [photoStatus, setPhotoStatus] = useState("idle");
  const [locationHint, setLocationHint] = useState("");
  const [reporterAtIncident, setReporterAtIncident] = useState(false);
  const [autoClaim, setAutoClaim] = useState(false);
  const [locationCaptureStatus, setLocationCaptureStatus] = useState("idle");
  const [groupSize, setGroupSize] = useState("1"); const [groupType, setGroupType] = useState("individual"); const [medical, setMedical] = useState(false); const [notes, setNotes] = useState(""); const [submitting, setSubmitting] = useState(false);
  const [allocationMode, setAllocationMode] = useState(null);
  const [allocationResult, setAllocationResult] = useState({ shelterName: "", message: "" });
  const [allocationEvents, setAllocationEvents] = useState([]);
  const [allocationMessage, setAllocationMessage] = useState("Reading your request and preparing the shelter search");
  const [allocationAgentMode, setAllocationAgentMode] = useState("strands_groq_pending");

  function notifyError(message) { if (message) toast.error(message); }

  useEffect(() => () => { clearInterval(timerRef.current); streamRef.current?.getTracks().forEach((t) => t.stop()); }, []);
  useEffect(() => {
    if (!jobId || transcriptionStatus !== "processing") return;
    let active = true;
    const poll = async () => {
      try {
        const result = await getTranscription(jobId);
        if (!active) return;
        if (result.status === "COMPLETED") { setTranscript(result.transcript || ""); setDetectedLanguage(result.language_name || result.language_code || ""); setTranscriptionStatus("completed"); toast.success(`Voice note transcribed${result.language_name ? ` (${result.language_name})` : ""}`, { id: "voice-transcription" }); }
        else if (["FAILED", "NOT_CONFIGURED", "ERROR"].includes(result.status)) { setTranscriptionStatus("manual"); notifyError(result.message || "Automatic transcription is unavailable. Please type or edit the transcript below."); }
      } catch (e) { if (active) { setTranscriptionStatus("manual"); notifyError(e.message); } }
    };
    poll(); timerRef.current = setInterval(poll, 2200);
    return () => { active = false; clearInterval(timerRef.current); };
  }, [jobId, transcriptionStatus]);

  async function captureOneTimeIncidentSnapshot() {
    if (DEMO_FIXED_GPS_ENABLED) {
      return { incident_lat: DEMO_FIXED_LOCATION.latitude, incident_lng: DEMO_FIXED_LOCATION.longitude,
        location_accuracy_m: DEMO_FIXED_LOCATION.accuracy, location_snapshot_recorded_at: new Date().toISOString() };
    }
    try {
      const point = await getAshrayLocation({ timeout: 15000, maximumAge: 0 });
      return { incident_lat: point.latitude, incident_lng: point.longitude, location_accuracy_m: point.accuracy };
    } catch (error) {
      throw new Error(`${error.message}. Allow location access or uncheck the on-site location option.`);
    }
  }
  async function startRecording() {
    
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true }); streamRef.current = stream;
      const options = MediaRecorder.isTypeSupported("audio/webm;codecs=opus") ? { mimeType: "audio/webm;codecs=opus" } : undefined;
      const recorder = new MediaRecorder(stream, options); recorderRef.current = recorder; chunksRef.current = [];
      recorder.ondataavailable = (e) => { if (e.data.size) chunksRef.current.push(e.data); };
      recorder.onstop = async () => {
        const blob = new Blob(chunksRef.current, { type: recorder.mimeType || "audio/webm" });
        setAudioUrl(URL.createObjectURL(blob)); stream.getTracks().forEach((t) => t.stop());
        setTranscriptionStatus("processing"); setJobId("");
        try { toast.loading("Transcribing voice note with Groq Whisper…", { id: "voice-transcription" }); const result = await startTranscription(blob, language, null, ""); if (result.language_name || result.language_code) setDetectedLanguage(result.language_name || result.language_code); if (result.status === "NOT_CONFIGURED") { setTranscriptionStatus("manual"); toast.error(result.message || "Groq Whisper is not configured. Type your request below.", { id: "voice-transcription" }); } else { setJobId(result.job_id); } }
        catch (e) { setTranscriptionStatus("manual"); toast.error(`Transcription could not start: ${e.message}. You can type the request manually.`, { id: "voice-transcription" }); }
      };
      recorder.start(); setRecording(true); setSeconds(0); timerRef.current = setInterval(() => setSeconds((v) => v + 1), 1000);
    } catch (e) { notifyError("Microphone permission is required to record. You can still type your request below."); }
  }
  function stopRecording() { if (recorderRef.current?.state === "recording") recorderRef.current.stop(); clearInterval(timerRef.current); setRecording(false); }
  async function choosePhoto(e) {
    const file = e.target.files?.[0]; if (!file) return;
    if (!file.type.startsWith("image/")) { notifyError("Please choose an image file."); return; }
    setPhoto(URL.createObjectURL(file)); setPhotoStatus("uploading"); setPhotoKey("");
    try { toast.loading("Uploading photo evidence…", { id: "photo-upload" }); const result = await uploadPhoto(file); setPhotoKey(result.key || ""); setPhotoStatus("uploaded"); toast.success("Photo evidence uploaded", { id: "photo-upload" }); }
    catch (err) { setPhotoStatus("local"); toast.error(`Photo could not be uploaded: ${err.message}`, { id: "photo-upload" }); }
  }
  async function submit() {
    if (reporterAtIncident) {
      setLocationCaptureStatus("capturing");
      toast.loading("Capturing a one-time incident location…", { id: "incident-location" });
    }
    setSubmitting(true);
    setAllocationMode("matching");
    setAllocationEvents([]);
    setAllocationMessage("Request received. Preparing the intake agent.");
    setAllocationAgentMode("strands_groq_pending");
    setAllocationResult({ shelterName: "", message: "" });
    toast.dismiss("incident-submit");
    try {
      let snapshot = {};
      if (reporterAtIncident) {
        snapshot = await captureOneTimeIncidentSnapshot();
        toast.success("One-time location snapshot captured", { id: "incident-location" });
      }
      const accepted = await createIncident({
        transcript: transcript.trim(), language_code: language, group_size: Number(groupSize),
        group_type: groupType, medical_need: medical, notes, location_hint: locationHint.trim(),
        reporter_at_incident: reporterAtIncident, ...snapshot,
        location_label: locationHint.trim() || (reporterAtIncident ? "Reporter-confirmed incident location" : "Landmark-based location"),
        photo_key: photoKey || null, transcription_job_id: jobId || null,
        auto_claim: mode === "volunteer" && autoClaim,
      });
      const incidentId = accepted.incident_id;
      if (!incidentId) throw new Error("The request was submitted but no tracking ID was returned.");
      setAllocationEvents(accepted.workflow || []);
      setAllocationMessage(accepted.current_message || accepted.message || "The intake agent is starting.");
      setAllocationAgentMode(accepted.agent_mode || "deterministic_fallback");

      // Poll actual backend workflow events; the UI does not invent timed milestones.
      let progress = accepted;
      const deadline = Date.now() + 150000;
      while (Date.now() < deadline) {
        if (progress.workflow_status === "COMPLETED") break;
        await new Promise((resolve) => window.setTimeout(resolve, 900));
        progress = await getIncidentProgress(incidentId);
        setAllocationEvents(progress.workflow || []);
        setAllocationMessage(progress.current_message || "The matching workflow is continuing the shelter assessment.");
        setAllocationAgentMode(progress.agent_mode || "deterministic_fallback");
      }

      const destination = mode === "volunteer"
        ? `/volunteer?created=${encodeURIComponent(incidentId)}`
        : `/citizen/requests?created=${encodeURIComponent(incidentId)}`;
      if (progress.workflow_status !== "COMPLETED") {
        toast.message("Your request is saved", { description: "Matching is taking longer than usual. You can follow the live status in your requests." });
        router.push(destination);
        return;
      }

      const result = progress.result || progress;
      const matched = ["RESERVED", "RESCUE_ASSIGNED"].includes(result.status) && result.matched_shelter;
      const finalMessage = result.message || progress.current_message || "Your request has been saved for the response team.";
      setAllocationResult({ shelterName: result.matched_shelter?.name || "", message: finalMessage });
      setAllocationMessage(finalMessage);
      setAllocationEvents(progress.workflow || []);
      setAllocationMode(matched ? "matched" : "review");
      await new Promise((resolve) => window.setTimeout(resolve, 1100));
      router.push(destination);
    } catch (e) {
      setAllocationMode(null);
      toast.error(e.message || "We could not submit your request.");
    } finally {
      setSubmitting(false);
      setLocationCaptureStatus("idle");
      toast.dismiss("incident-location");
    }
  }
  const time = `${String(Math.floor(seconds / 60)).padStart(2, "0")}:${String(seconds % 60).padStart(2, "0")}`;

  return <main className="app-screen min-h-screen space-y-6 overflow-x-hidden pb-28">
    <header className="flex min-w-0 flex-wrap items-center gap-3 px-5 pt-5 pb-4"><Button asChild variant="outline" size="icon" className="rounded-full bg-white"><Link href={mode === "volunteer" ? "/volunteer" : "/citizen"} aria-label="Back"><ArrowLeft/></Link></Button><div><p className="eyebrow">{mode === "volunteer" ? "VOLUNTEER FIELD INTAKE" : "BYSTANDER / CONCIERGE INTAKE"}</p><h1 className="text-lg font-bold text-[#203c32]">{mode === "volunteer" ? "Create a field request" : "Report someone needing support"}</h1></div><Badge variant="secondary" className="ml-auto">Step 1 of 2</Badge></header>
    <Card className="mx-5 overflow-hidden border-0 bg-[#173e32] text-white">
      <CardContent className="p-5 text-center">
        <div className="mx-auto grid h-16 w-16 place-items-center rounded-full bg-white/10 text-[#f0bd7d]"><Mic size={29}/></div>
        <h2 className="mt-4 text-[18px] font-bold">{recording ? "Listening to you…" : mode === "volunteer" ? "Describe the field situation" : "Share what you've observed"}</h2>
        <p className="mx-auto mt-1 max-w-[270px] text-xs leading-5 text-white/65">{recording ? "Speak clearly. You can stop whenever you are done." : "Describe the people who need help, the support required and the nearest landmark."}</p>
        <div className="mt-5 text-2xl font-semibold tabular-nums tracking-wider">{time}</div>
        {recording && <div className="mx-auto mt-3 flex h-7 items-center justify-center gap-1">{Array.from({ length: 23 }).map((_, i) => <span key={i} className="w-1 rounded-full bg-[#e8ad68]" style={{ height: `${7 + ((i * 11) % 17)}px`, opacity: .5 + ((i * 7) % 5) / 10 }}/>)}</div>}
        <Button onClick={recording ? stopRecording : startRecording} variant={recording ? "secondary" : "accent"} size="lg" className={`mx-auto mt-5 min-w-48 ${recording ? "text-rose-700" : "text-[#263c31]"}`}>{recording ? <><StopCircle/> Stop recording</> : <><Mic/> Start recording</>}</Button>
        <p className="mt-3 text-[10px] text-white/45">Microphone permission is requested by your browser.</p>
      </CardContent>
    </Card>

    <Card className="mx-5 mt-4">
      <CardHeader className="pb-3"><div className="flex items-start justify-between gap-3"><div><CardTitle>Voice transcription</CardTitle><CardDescription className="mt-1">Review and correct what we understood.</CardDescription></div><div className="w-36"><Select value={language} onValueChange={setLanguage}><SelectTrigger aria-label="Transcription language"><SelectValue/></SelectTrigger><SelectContent><SelectItem value="auto">Auto-detect</SelectItem><SelectItem value="en-IN">English</SelectItem><SelectItem value="hi-IN">Hindi</SelectItem></SelectContent></Select></div></div></CardHeader>
      <CardContent className="pt-0">
        {audioUrl && <audio controls src={audioUrl} className="mb-3 h-9 w-full"/>}
        {transcriptionStatus === "processing" && <AshrayLoader compact label="Transcribing voice note with Groq Whisper" />}
        {transcriptionStatus === "processing" && <Badge variant="warning" className="mb-3"><Loader2 className="animate-spin"/> Groq Whisper is processing the audio…</Badge>}
        {transcriptionStatus === "completed" && <Badge variant="success" className="mb-3"><CheckCircle2/> Transcription complete. Please review it.</Badge>}
        {detectedLanguage && <p className="mb-2 text-[11px] text-muted-foreground">Detected spoken language: <span className="font-semibold capitalize text-[#365342]">{detectedLanguage}</span></p>}
        <Textarea value={transcript} onChange={(e) => setTranscript(e.target.value)} rows={4} placeholder="Your transcript will appear here. You can also type your request manually…" className="min-h-[116px] resize-y"/>
      </CardContent>
    </Card>

    <Card className="mx-5 mt-4">
      <CardHeader className="pb-3"><div className="flex items-center gap-2"><Camera size={18} className="text-primary"/><div><CardTitle>Add a photo <span className="text-xs font-normal text-muted-foreground">(optional)</span></CardTitle><CardDescription className="mt-1">A photo of the surroundings or nearby signage can help responders find the location. Avoid unnecessary close-ups of people.</CardDescription></div></div></CardHeader>
      <CardContent className="pt-0">
        <label className="flex cursor-pointer items-center justify-center gap-2 rounded-xl border border-dashed border-[#cbd8ce] bg-[#f8faf7] px-3 py-4 text-xs font-bold text-[#3c7157] transition hover:bg-[#f0f6f0]"><UploadCloud size={16}/>{photo ? "Change photo" : "Take a photo or choose from gallery"}<input type="file" accept="image/*" capture="environment" className="hidden" onChange={choosePhoto}/></label>
        {photoStatus === "uploading" && <AshrayLoader compact label="Uploading photo evidence" />}
        {photo && <div className="mt-3 flex items-center gap-3"><img src={photo} alt="Selected evidence" className="h-16 w-16 rounded-xl object-cover"/><div className="min-w-0 flex-1"><p className="truncate text-xs font-semibold text-[#425348]">Photo added</p><p className="mt-1 text-[10px] text-muted-foreground">{photoStatus === "uploading" ? "Uploading securely…" : photoStatus === "uploaded" ? "Uploaded to storage" : "Stored on this device only"}</p></div><Button variant="ghost" size="icon-sm" onClick={() => { setPhoto(null); setPhotoKey(""); setPhotoStatus("idle"); }} aria-label="Remove photo"><Trash2 className="text-rose-600"/></Button></div>}
      </CardContent>
    </Card>

    <Card className="mx-5 mt-4">
      <CardHeader className="pb-3"><div className="flex items-center gap-2"><MapPin size={18} className="text-primary"/><div><CardTitle>Your location and group</CardTitle><CardDescription className="mt-1">This helps responders find a suitable shelter.</CardDescription></div></div></CardHeader>
      <CardContent className="space-y-4">
        <div className="space-y-2">
          <Label htmlFor="location-hint">Location / landmark of the person</Label>
          <Input id="location-hint" value={locationHint} onChange={(event) => setLocationHint(event.target.value)} placeholder="e.g. Hauz Khas Village, AIIMS Gate 3" maxLength={300}/>
          <p className="text-[10px] leading-4 text-muted-foreground">A spoken or typed landmark takes priority over device coordinates and is resolved within the Delhi shelter service area.</p>
        </div>
        <div className="rounded-xl border border-[#dce8de] bg-[#f7faf6] p-3">
          <div className="flex items-start gap-2"><Checkbox id="reporter-at-incident" checked={reporterAtIncident} onCheckedChange={(checked) => setReporterAtIncident(checked === true)} /><div className="min-w-0"><Label htmlFor="reporter-at-incident" className="text-xs font-semibold text-[#344a3c]">I am standing at the person's location right now</Label><p className="mt-1 text-[10px] leading-4 text-muted-foreground">Only when checked, the app captures a one-time GPS snapshot at submission. It is saved to this request so responders can navigate there after you leave. We do not track you continuously.</p></div></div>
          {reporterAtIncident && <p className="mt-2 flex items-center gap-1 text-[10px] text-primary"><MapPin size={12}/>{locationCaptureStatus === "capturing" ? "Capturing location…" : "A one-time location snapshot will be requested when you submit."}</p>}
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div className="space-y-2"><Label htmlFor="group-size">People needing assistance</Label><Input id="group-size" type="number" min="1" max="30" value={groupSize} onChange={(e) => setGroupSize(e.target.value)}/></div>
          <div className="space-y-2"><Label>Group type</Label><Select value={groupType} onValueChange={setGroupType}><SelectTrigger><SelectValue/></SelectTrigger><SelectContent><SelectItem value="individual">Individual</SelectItem><SelectItem value="family">Family</SelectItem><SelectItem value="women">Women</SelectItem><SelectItem value="elderly">Elderly group</SelectItem></SelectContent></Select></div>
        </div>
        <div className="flex items-center gap-2"><Checkbox id="medical" checked={medical} onCheckedChange={(value) => setMedical(value === true)}/><Label htmlFor="medical" className="text-xs font-medium text-[#536054]">Someone needs medical assistance</Label></div>
        <div className="space-y-2"><Label htmlFor="extra-notes">Additional details</Label><Textarea id="extra-notes" value={notes} onChange={(e) => setNotes(e.target.value)} rows={3} placeholder="Accessibility, family needs, landmarks, or any other details responders should know…"/></div>
      </CardContent>
    </Card>

    {mode === "volunteer" && <Card className="mx-5 mt-4 border-primary/25 bg-[#f8fbf8]"><CardContent className="p-4"><div className="flex items-start gap-2"><Checkbox id="auto-claim" checked={autoClaim} onCheckedChange={(checked) => setAutoClaim(checked === true)}/><div><Label htmlFor="auto-claim" className="text-xs font-semibold text-[#344a3c]">I will pick them up myself</Label><p className="mt-1 text-[10px] leading-4 text-muted-foreground">When a suitable shelter is reserved, this request is automatically assigned to you and appears in your active response queue.</p></div></div></CardContent></Card>}
    <div className="mx-5 mt-5 flex items-start gap-2 text-[10px] leading-4 text-muted-foreground"><ShieldCheck size={14} className="mt-0.5 shrink-0 text-primary"/> Your request and attached evidence are shared with the response team for assistance. Do not upload unrelated or sensitive documents.</div>
    <Button onClick={submit} disabled={submitting || (!transcript.trim() && !photoKey && !notes.trim() && !locationHint.trim()) || photoStatus === "uploading" || !groupSize || Number(groupSize) < 1} variant="accent" size="lg" className="mx-5 mt-4 w-[calc(100%-40px)] text-[#263c31]">{submitting ? <><Loader2 className="animate-spin"/> Matching shelters…</> : <>{mode === "volunteer" ? "Submit field request" : "Send to response team"} <Send/></>}</Button>
    <p className="px-8 pb-6 pt-2 text-center text-[10px] text-[#a0a49d]">This sends a concierge request to the response team. Shelter placement and pickup are coordinated by field operators; a bed hold is not a physical check-in.</p>
    {allocationMode && <AllocationExperience mode={allocationMode} shelterName={allocationResult.shelterName} message={allocationResult.message} currentMessage={allocationMessage} events={allocationEvents} agentMode={allocationAgentMode} />}
  </main>;
}
