"use client";
import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { ArrowLeft, Camera, CheckCircle2, MapPin, Mic, Send, ShieldCheck, StopCircle, Trash2, UploadCloud, RefreshCw, Loader2 } from "lucide-react";
import { createIncident, getTranscription, startTranscription, uploadPhoto } from "@/lib/api";
import { getSession } from "@/lib/auth";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Label } from "@/components/ui/label";
import { Checkbox } from "@/components/ui/checkbox";
import { Badge } from "@/components/ui/badge";
import { toast } from "sonner";
import AshrayLoader from "@/components/AshrayLoader";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";

export default function VoiceReportPage() {
  const router = useRouter();
  const recorderRef = useRef(null); const streamRef = useRef(null); const chunksRef = useRef([]); const timerRef = useRef(null);
  const [recording, setRecording] = useState(false); const [seconds, setSeconds] = useState(0); const [audioUrl, setAudioUrl] = useState("");
  const [transcript, setTranscript] = useState(""); const [language, setLanguage] = useState("auto"); const [detectedLanguage, setDetectedLanguage] = useState(""); const [jobId, setJobId] = useState(""); const [transcriptionStatus, setTranscriptionStatus] = useState("idle");
  const [photo, setPhoto] = useState(null); const [photoKey, setPhotoKey] = useState(""); const [photoStatus, setPhotoStatus] = useState("idle");
  const [location, setLocation] = useState(null); const [locationLabel, setLocationLabel] = useState("Getting your location…");
  const [groupSize, setGroupSize] = useState("1"); const [groupType, setGroupType] = useState("individual"); const [medical, setMedical] = useState(false); const [notes, setNotes] = useState(""); const [submitting, setSubmitting] = useState(false);

  function notifyError(message) { if (message) toast.error(message); }

  useEffect(() => { locate(); return () => { clearInterval(timerRef.current); streamRef.current?.getTracks().forEach((t) => t.stop()); }; }, []);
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

  function locate() {
    if (!navigator.geolocation) { setLocationLabel("Location not supported — enter your area in the notes"); return; }
    setLocationLabel("Getting your location…");
    navigator.geolocation.getCurrentPosition((p) => { setLocation({ latitude: p.coords.latitude, longitude: p.coords.longitude }); setLocationLabel(`${p.coords.latitude.toFixed(5)}, ${p.coords.longitude.toFixed(5)}`); }, () => setLocationLabel("Location permission denied — you can still submit"), { enableHighAccuracy: true, timeout: 10000 });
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
        try { toast.loading("Transcribing voice note with Groq Whisper…", { id: "voice-transcription" }); const result = await startTranscription(blob, language, location, locationLabel); if (result.language_name || result.language_code) setDetectedLanguage(result.language_name || result.language_code); if (result.status === "NOT_CONFIGURED") { setTranscriptionStatus("manual"); toast.error(result.message || "Groq Whisper is not configured. Type your request below.", { id: "voice-transcription" }); } else { setJobId(result.job_id); } }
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
    setSubmitting(true); 
    try {
      const user = typeof window !== "undefined" ? getSession() : null;
      toast.loading("Sending your request and matching shelters…", { id: "incident-submit" });
      const result = await createIncident({ user_id: user?.user_id || "citizen-demo-user", user_name: user?.name || "Demo User", transcript: transcript.trim(), language_code: language, group_size: Number(groupSize), group_type: groupType, medical_need: medical, notes, latitude: location?.latitude ?? null, longitude: location?.longitude ?? null, location_label: locationLabel, photo_key: photoKey || null, transcription_job_id: jobId || null });
      if (result.status === "RESERVED" && result.matched_shelter) {
        toast.success(`Shelter matched: ${result.matched_shelter.name}. ${result.reservation?.beds_reserved || groupSize} bed(s) reserved.`, { id: "incident-submit", duration: 5200 });
      } else {
        toast.info(result.message || "Your request was saved for response-team review.", { id: "incident-submit", duration: 5200 });
      }
      router.push(`/citizen/requests?created=${encodeURIComponent(result.incident_id)}`);
    } catch (e) { toast.error(e.message, { id: "incident-submit" }); } finally { setSubmitting(false); }
  }
  const time = `${String(Math.floor(seconds / 60)).padStart(2, "0")}:${String(seconds % 60).padStart(2, "0")}`;

  return <main className="app-screen min-h-screen pb-10">
    <header className="flex items-center gap-3 px-5 pt-5 pb-4"><Button asChild variant="outline" size="icon" className="rounded-full bg-white"><Link href="/citizen" aria-label="Back to home"><ArrowLeft/></Link></Button><div><p className="eyebrow">EMERGENCY ASSISTANCE</p><h1 className="text-lg font-bold text-[#203c32]">Tell us what you need</h1></div><Badge variant="secondary" className="ml-auto">Step 1 of 2</Badge></header>
    <Card className="mx-5 overflow-hidden border-0 bg-[#173e32] text-white">
      <CardContent className="p-5 text-center">
        <div className="mx-auto grid h-16 w-16 place-items-center rounded-full bg-white/10 text-[#f0bd7d]"><Mic size={29}/></div>
        <h2 className="mt-4 text-[18px] font-bold">{recording ? "Listening to you…" : "Share your situation"}</h2>
        <p className="mx-auto mt-1 max-w-[270px] text-xs leading-5 text-white/65">{recording ? "Speak clearly. You can stop whenever you are done." : "Tell us how many people need shelter and what support is required."}</p>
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
      <CardHeader className="pb-3"><div className="flex items-center gap-2"><Camera size={18} className="text-primary"/><div><CardTitle>Add a photo <span className="text-xs font-normal text-muted-foreground">(optional)</span></CardTitle><CardDescription className="mt-1">A photo can help responders identify your situation.</CardDescription></div></div></CardHeader>
      <CardContent className="pt-0">
        <label className="flex cursor-pointer items-center justify-center gap-2 rounded-xl border border-dashed border-[#cbd8ce] bg-[#f8faf7] px-3 py-4 text-xs font-bold text-[#3c7157] transition hover:bg-[#f0f6f0]"><UploadCloud size={16}/>{photo ? "Change photo" : "Take a photo or choose from gallery"}<input type="file" accept="image/*" capture="environment" className="hidden" onChange={choosePhoto}/></label>
        {photoStatus === "uploading" && <AshrayLoader compact label="Uploading photo evidence" />}
        {photo && <div className="mt-3 flex items-center gap-3"><img src={photo} alt="Selected evidence" className="h-16 w-16 rounded-xl object-cover"/><div className="min-w-0 flex-1"><p className="truncate text-xs font-semibold text-[#425348]">Photo added</p><p className="mt-1 text-[10px] text-muted-foreground">{photoStatus === "uploading" ? "Uploading securely…" : photoStatus === "uploaded" ? "Uploaded to storage" : "Local preview only"}</p></div><Button variant="ghost" size="icon-sm" onClick={() => { setPhoto(null); setPhotoKey(""); setPhotoStatus("idle"); }} aria-label="Remove photo"><Trash2 className="text-rose-600"/></Button></div>}
      </CardContent>
    </Card>

    <Card className="mx-5 mt-4">
      <CardHeader className="pb-3"><div className="flex items-center gap-2"><MapPin size={18} className="text-primary"/><div><CardTitle>Your location and group</CardTitle><CardDescription className="mt-1">This helps responders find a suitable shelter.</CardDescription></div></div></CardHeader>
      <CardContent className="space-y-4">
        <div className="flex items-center gap-2 rounded-xl bg-muted p-3"><p className="min-w-0 flex-1 truncate text-xs text-muted-foreground">{locationLabel}</p><Button variant="outline" size="sm" onClick={locate}><RefreshCw/> Refresh</Button></div>
        <div className="grid grid-cols-2 gap-3">
          <div className="space-y-2"><Label htmlFor="group-size">People needing shelter</Label><Input id="group-size" type="number" min="1" max="30" value={groupSize} onChange={(e) => setGroupSize(e.target.value)}/></div>
          <div className="space-y-2"><Label>Group type</Label><Select value={groupType} onValueChange={setGroupType}><SelectTrigger><SelectValue/></SelectTrigger><SelectContent><SelectItem value="individual">Individual</SelectItem><SelectItem value="family">Family</SelectItem><SelectItem value="women">Women</SelectItem><SelectItem value="elderly">Elderly group</SelectItem></SelectContent></Select></div>
        </div>
        <div className="flex items-center gap-2"><Checkbox id="medical" checked={medical} onCheckedChange={(value) => setMedical(value === true)}/><Label htmlFor="medical" className="text-xs font-medium text-[#536054]">Someone needs medical assistance</Label></div>
        <div className="space-y-2"><Label htmlFor="extra-notes">Additional details</Label><Textarea id="extra-notes" value={notes} onChange={(e) => setNotes(e.target.value)} rows={3} placeholder="Accessibility, family needs, landmarks, or any other details responders should know…"/></div>
      </CardContent>
    </Card>

    <div className="mx-5 mt-5 flex items-start gap-2 text-[10px] leading-4 text-muted-foreground"><ShieldCheck size={14} className="mt-0.5 shrink-0 text-primary"/> Your request and attached evidence are shared with the response team for assistance. Do not upload unrelated or sensitive documents.</div>
    <Button onClick={submit} disabled={submitting || (!transcript.trim() && !photoKey && !notes.trim()) || photoStatus === "uploading" || !groupSize || Number(groupSize) < 1} variant="accent" size="lg" className="mx-5 mt-4 w-[calc(100%-40px)] text-[#263c31]">{submitting ? <><Loader2 className="animate-spin"/> Matching shelters…</> : <>Submit emergency request <Send/></>}</Button>
    <p className="px-8 pb-6 pt-2 text-center text-[10px] text-[#a0a49d]">Submitting starts triage, compatibility checks and a live bed-reservation attempt. A reservation is not check-in.</p>
  </main>;
}
