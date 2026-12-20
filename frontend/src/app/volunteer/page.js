"use client";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft, BedDouble, CheckCircle2, Clock3, LocateFixed, MapPin, Navigation, RefreshCw, ShieldCheck, Truck, UserRound, Users } from "lucide-react";
import Brand from "@/components/Brand";
import { endUserSession } from "@/lib/auth";
import { useAuth } from "@/components/AuthProvider";
import {
  getVolunteerRequests, claimVolunteerIncident, updateVolunteerIncidentAction, volunteerConfirmCheckIn,
  getShelters, getShelterStays, registerWalkInEntry, checkoutShelterStay, getMyVolunteerStays, raiseOverflowSOS, getOverflowSOS, acceptOverflowTransfer,
  releaseVolunteerHold, startTranscription, checkoutReservation, updateShelterAmenities,
} from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import ColdWaveAlertBanner from "@/components/ColdWaveAlertBanner";
import OvercrowdingAlertBanner from "@/components/OvercrowdingAlertBanner";
import { PaginationControls } from "@/components/ShelterListControls";
import { Skeleton } from "@/components/ui/skeleton";
import BottomNav from "@/components/BottomNav";
import ShelterContactActions from "@/components/ShelterContactActions";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { toast } from "sonner";
import TriageHandoffTimeline from "@/components/TriageHandoffTimeline";
import { DEMO_FIXED_GPS_ENABLED, getAshrayLocation } from "@/lib/map-constants";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";

function getPosition() {
  return getAshrayLocation({ timeout: 12000, maximumAge: 20000 });
}
function mapsUrl(latitude, longitude) {
  return `https://www.google.com/maps/dir/?api=1&destination=${encodeURIComponent(`${latitude},${longitude}`)}&travelmode=driving`;
}
function km(value) { return value == null ? "Distance unavailable" : value < 1 ? `${Math.round(value * 1000)} m away` : `${value.toFixed(1)} km away`; }

export default function VolunteerHome() {
  const { user, setUser } = useAuth();
  const router = useRouter();
  const [items, setItems] = useState([]);
  const [location, setLocation] = useState(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState("");
  const [locationError, setLocationError] = useState("");
  const [shelters, setShelters] = useState([]);
  const [selectedShelterId, setSelectedShelterId] = useState("");
  const [stays, setStays] = useState([]);
  const [myStays, setMyStays] = useState([]);
  const [overflowSos, setOverflowSos] = useState([]);
  const [autoSosNotice, setAutoSosNotice] = useState(null);
  const [transferTargets, setTransferTargets] = useState({});
  const [pulseOpen, setPulseOpen] = useState(false);
  const [pulseBusy, setPulseBusy] = useState(false);
  const [pulse, setPulse] = useState({
    toilet_working: "", drinking_water: "", blankets_available: "",
    bathing_facility: "", accessibility_friendly: "", food_status: "",
    food_note: "", health_hygiene_status: "", note: "",
  });
  const [stayView, setStayView] = useState("active");
  const [staySearch, setStaySearch] = useState("");
  const [stayPage, setStayPage] = useState(1);
  const [requestSearch, setRequestSearch] = useState("");
  const [requestPage, setRequestPage] = useState(1);
  const [walkIn, setWalkIn] = useState({ beds: "1", display_name: "", approx_age: "", gender: "", home_state: "", reason: "" });
  const [releaseReason, setReleaseReason] = useState("Moved on");
  const [gateBusy, setGateBusy] = useState("");
  const [voiceRecording, setVoiceRecording] = useState(false);
  const mediaRecorderRef = useRef(null);
  const audioChunksRef = useRef([]);
  const locationRef = useRef(null);
  const loadingRef = useRef(false);

  const signOut = async () => { await endUserSession(); setUser(null); window.location.href = "/"; };
  const loadRequests = useCallback(async (coordinates) => {
    const point = coordinates || locationRef.current;
    if (loadingRef.current) return;
    loadingRef.current = true;
    try {
      const result = await getVolunteerRequests(point?.latitude, point?.longitude);
      setItems(result.items || []);
      setLocationError(point ? "" : "Location unavailable. Showing all eligible requests without distance filtering.");
    } catch (error) { toast.error(`Could not load response requests: ${error.message}`); }
    finally { setLoading(false); loadingRef.current = false; }
  }, []);

  const refreshLocationAndRequests = useCallback(async () => {
    setLoading(true);
    try {
      const point = await getPosition();
      locationRef.current = point;
      setLocation(point);
      await loadRequests(point);
    } catch (error) {
      setLocationError(`${error.message}. Showing all eligible requests instead.`);
      locationRef.current = null;
      setLocation(null);
      await loadRequests(null);
    }
  }, [loadRequests]);

  const refreshShelters = useCallback(async () => {
    const data = await getShelters();
    const rows = data.items || [];
    setShelters(rows);
    setSelectedShelterId((current) => current && rows.some((row) => (row.shelter_id || row.id) === current)
      ? current
      : (rows[0]?.shelter_id || rows[0]?.id || ""));
    return rows;
  }, []);

  useEffect(() => {
    getMyVolunteerStays().then((data) => setMyStays(data.items || [])).catch((error) => toast.error(`Could not load My Check-Ins: ${error.message}`));
    getOverflowSOS().then((data) => setOverflowSos(data.items || [])).catch((error) => toast.error(`Could not load overflow SOS: ${error.message}`));
    refreshShelters().catch((error) => toast.error(`Could not load shelter register: ${error.message}`));
  }, [refreshShelters]);

  useEffect(() => {
    if (!selectedShelterId) { setStays([]); return; }
    getShelterStays(selectedShelterId, "CHECKED_IN").then((data) => setStays(data.items || []))
      .catch((error) => toast.error(`Could not load the walk-in register: ${error.message}`));
  }, [selectedShelterId]);

  useEffect(() => {
    refreshLocationAndRequests();
    let watchId = null;
    if (!DEMO_FIXED_GPS_ENABLED && navigator.geolocation) {
      watchId = navigator.geolocation.watchPosition((position) => {
        const point = { latitude: position.coords.latitude, longitude: position.coords.longitude };
        locationRef.current = point;
        setLocation(point);
        loadRequests(point);
        getOverflowSOS(point.latitude, point.longitude).then((data) => setOverflowSos(data.items || [])).catch(() => {});
      }, () => { /* Keep the last good position; manual refresh can request permission again. */ },
      { enableHighAccuracy: true, maximumAge: 15000, timeout: 20000 });
    }
    const interval = setInterval(() => {
      // Keep requests visible and refreshed even when the volunteer denies GPS.
      loadRequests(locationRef.current);
      if (locationRef.current) {
        getOverflowSOS(locationRef.current.latitude, locationRef.current.longitude).then((data) => setOverflowSos(data.items || [])).catch(() => {});
      }
    }, 15000);
    // Keep the Gate Console bed counter current when another operator changes inventory.
    const shelterInterval = setInterval(() => refreshShelters().catch(() => {}), 30000);
    return () => {
      clearInterval(interval);
      clearInterval(shelterInterval);
      if (watchId != null && navigator.geolocation) navigator.geolocation.clearWatch(watchId);
    };
  }, [refreshLocationAndRequests, loadRequests, refreshShelters]);

  async function runAction(item, action) {
    const incidentId = item.incident_id || item.id;
    setBusy(`${incidentId}:${action}`);
    try {
      if (action === "CLAIM") {
        await claimVolunteerIncident(incidentId);
        toast.success("You accepted this response request");
      } else if (action === "CHECK_IN") {
        await volunteerConfirmCheckIn(item.reservation_id);
        toast.success("Physical check-in confirmed. The admin team can now complete the response.");
      } else {
        let point = {};
        if (action === "ARRIVAL_REPORTED") {
          try { point = await getPosition(); } catch { /* Admin still performs physical confirmation. */ }
        }
        await updateVolunteerIncidentAction(incidentId, action, point);
        toast.success(action === "PICKED_UP" ? "Pickup recorded. Travel safely to the matched shelter." : "Arrival recorded. The control room has been notified.");
      }
      await loadRequests(locationRef.current);
    } catch (error) { toast.error(error.message); }
    finally { setBusy(""); }
  }

  async function toggleWalkInVoice() {
    if (voiceRecording && mediaRecorderRef.current) {
      mediaRecorderRef.current.stop();
      setVoiceRecording(false);
      return;
    }
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
      toast.error("Voice recording is not supported in this browser");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const recorder = new MediaRecorder(stream);
      mediaRecorderRef.current = recorder;
      audioChunksRef.current = [];
      recorder.ondataavailable = (event) => { if (event.data?.size) audioChunksRef.current.push(event.data); };
      recorder.onstop = async () => {
        stream.getTracks().forEach((track) => track.stop());
        const blob = new Blob(audioChunksRef.current, { type: recorder.mimeType || "audio/webm" });
        if (!blob.size) return;
        setGateBusy("voice");
        try {
          const result = await startTranscription(blob, "auto");
          const transcript = String(result.transcript || "").trim();
          if (transcript) {
            setWalkIn((value) => ({ ...value, reason: [value.reason, transcript].filter(Boolean).join("\n") }));
            toast.success("Voice note transcribed into register notes");
          } else toast.error("No speech was detected in that recording");
        } catch (error) { toast.error(`Voice transcription failed: ${error.message}`); }
        finally { setGateBusy(""); }
      };
      recorder.start();
      setVoiceRecording(true);
      toast.message("Recording register note. Tap again to stop.");
    } catch (error) { toast.error(`Microphone unavailable: ${error.message}`); }
  }

  async function submitWalkIn(event) {
    event.preventDefault();
    if (!selectedShelterId) return toast.error("Select a shelter first");
    setGateBusy("walkin");
    try {
      const payload = {
        beds: Number(walkIn.beds || 1), display_name: walkIn.display_name,
        approx_age: walkIn.approx_age ? Number(walkIn.approx_age) : null,
        gender: walkIn.gender, home_state: walkIn.home_state, reason: walkIn.reason,
        safety_flags: [],
      };
      const saved = await registerWalkInEntry(selectedShelterId, payload);
      if (saved.overflow_sos?.dispatched) {
        setAutoSosNotice({ status: saved.overflow_sos.audit_recorded === false ? "AUDIT_WARNING" : "DISPATCHED", incidentId: saved.overflow_sos.incident_id, shelterName: saved.shelter_name || shelters.find((row) => row.shelter_id === selectedShelterId)?.name, message: saved.overflow_sos.audit_warning || saved.overflow_sos.message });
        if (saved.overflow_sos.audit_recorded === false) toast.warning(`SOS dispatched, but audit recording needs attention · ${saved.overflow_sos.incident_id}`);
        else toast.success(`Automatic overflow SOS dispatched to nearby volunteers · ${saved.overflow_sos.incident_id}`);
        const board = await getOverflowSOS(locationRef.current?.latitude, locationRef.current?.longitude);
        setOverflowSos(board.items || []);
      } else if (saved.overflow_sos?.deduplicated) {
        setAutoSosNotice({ status: "COOLDOWN", incidentId: saved.overflow_sos.incident_id, shelterName: saved.shelter_name || "This shelter" });
        toast.message("An overflow SOS for this shelter is already active within the cooldown window.");
      } else if (saved.checkin_warning === "OVERCROWDED") {
        setAutoSosNotice({ status: "FAILED", message: saved.overflow_sos?.reason || "Automatic SOS could not be dispatched. Please use Raise Overflow SOS." });
        toast.warning("Urgent check-in recorded, but automatic SOS dispatch needs attention.");
      } else toast.success(`Walk-in registered: ${saved.display_name || saved.stay_id}`);
      setWalkIn({ beds: "1", display_name: "", approx_age: "", gender: "", home_state: "", reason: "" });
      const data = await getShelterStays(selectedShelterId, "CHECKED_IN"); setStays(data.items || []); const mine = await getMyVolunteerStays(); setMyStays(mine.items || []);
      await refreshShelters();
    } catch (error) { toast.error(error.message); }
    finally { setGateBusy(""); }
  }

  async function checkoutStay(stay) {
    setGateBusy(`checkout:${stay.stay_id}`);
    try {
      if (stay.source === "RESERVATION" || stay.reservation_id) {
        await checkoutReservation(stay.reservation_id || stay.stay_id);
      } else {
        await checkoutShelterStay(stay.shelter_id || selectedShelterId, stay.stay_id, { note: "Checked out by field operator" });
      }
      toast.success(`${stay.display_name} checked out`);
      const data = await getShelterStays(selectedShelterId, "CHECKED_IN"); setStays(data.items || []); const mine = await getMyVolunteerStays(); setMyStays(mine.items || []);
      await refreshShelters();
    } catch (error) { toast.error(error.message); }
    finally { setGateBusy(""); }
  }

  function openPulseEditor() {
    const selected = shelters.find((row) => (row.shelter_id || row.id) === selectedShelterId) || {};
    const triState = (value) => value === true ? "true" : value === false ? "false" : "";
    setPulse({
      toilet_working: triState(selected.toilet_working),
      drinking_water: triState(selected.drinking_water),
      blankets_available: triState(selected.blankets_available),
      bathing_facility: triState(selected.bathing_facility),
      accessibility_friendly: triState(selected.accessibility_friendly),
      food_status: selected.food_status || "",
      food_note: selected.food_note || "",
      health_hygiene_status: selected.health_hygiene_status || "",
      note: "",
    });
    setPulseOpen(true);
  }

  async function submitPulse(event) {
    event.preventDefault();
    if (!selectedShelterId) return toast.error("Select a shelter first");
    const payload = {};
    ["toilet_working", "drinking_water", "blankets_available", "bathing_facility", "accessibility_friendly"].forEach((field) => {
      if (pulse[field] !== "") payload[field] = pulse[field] === "true";
    });
    if (pulse.food_status) payload.food_status = pulse.food_status;
    if (pulse.food_note.trim()) payload.food_note = pulse.food_note.trim();
    if (pulse.health_hygiene_status) payload.health_hygiene_status = pulse.health_hygiene_status;
    if (pulse.note.trim()) payload.note = pulse.note.trim();
    const hasOperationalUpdate = Object.keys(payload).some((key) => key !== "note");
    if (!hasOperationalUpdate) return toast.error("Choose at least one amenity, food or hygiene status to update");
    setPulseBusy(true);
    try {
      await updateShelterAmenities(selectedShelterId, payload);
      toast.success("Shelter pulse updated");
      setPulseOpen(false);
      await refreshShelters();
    } catch (error) {
      toast.error(`Could not update shelter pulse: ${error.message}`);
    } finally {
      setPulseBusy(false);
    }
  }

  async function releaseHold(item) {
    if (!item.reservation_id) return toast.error("No active reservation hold is linked to this request");
    const id = item.incident_id || item.id;
    setBusy(`${id}:RELEASE`);
    try {
      await releaseVolunteerHold(item.reservation_id, releaseReason);
      toast.success("Hold released and beds returned to availability");
      await loadRequests(locationRef.current);
    } catch (error) { toast.error(error.message); }
    finally { setBusy(""); }
  }

  const acceptedCount = items.filter((item) => item.claimed_by_me).length;
  const selectedShelter = shelters.find((row) => (row.shelter_id || row.id) === selectedShelterId) || null;
  const remainingBeds = Number(selectedShelter?.available_beds ?? 0);
  const selectedShelterFull = Boolean(selectedShelter) && (selectedShelter.is_full === true || remainingBeds <= 0);
  const filteredStays = useMemo(() => {
    const q = staySearch.trim().toLowerCase();
    return stays.filter((stay) => [stay.display_name, stay.stay_id, stay.gender, stay.home_state, stay.reason].filter(Boolean).join(" ").toLowerCase().includes(q));
  }, [stays, staySearch]);
  const stayPageCount = Math.max(1, Math.ceil(filteredStays.length / 8));
  const safeStayPage = Math.min(stayPage, stayPageCount);
  const visibleStays = filteredStays.slice((safeStayPage - 1) * 8, safeStayPage * 8);
  const filteredRequests = useMemo(() => {
    const q = requestSearch.trim().toLowerCase();
    return items.filter((item) => [item.location_label, item.transcript, item.notes, item.shelter_name, item.volunteer_name, item.status, item.incident_id].filter(Boolean).join(" ").toLowerCase().includes(q));
  }, [items, requestSearch]);
  const requestPageCount = Math.max(1, Math.ceil(filteredRequests.length / 8));
  const safeRequestPage = Math.min(requestPage, requestPageCount);
  const visibleRequests = filteredRequests.slice((safeRequestPage - 1) * 8, safeRequestPage * 8);
  function openShelterAudit(shelter) {
    const shelterId = shelter?.shelter_id || shelter?.id;
    if (shelterId) router.push(`/citizen/shelters/${encodeURIComponent(shelterId)}`);
  }

  return <main className="app-screen min-h-screen overflow-x-hidden space-y-6 pb-28">
    <header className="flex min-w-0 flex-wrap items-center justify-between gap-2 px-5 pt-5 pb-4"><div className="shrink-0"><Brand/></div><div className="ml-auto flex min-w-0 max-w-full flex-wrap items-center justify-end gap-2"><Button asChild size="sm" variant="outline"><Link href="/marketplace">Marketplace</Link></Button><Button asChild size="sm" variant="outline"><Link href="/volunteer/new-request">New Request</Link></Button><Button variant="ghost" size="sm" className="shrink-0 px-2 text-rose-700" onClick={signOut}><span className="hidden min-[380px]:inline">Sign out</span><span className="min-[380px]:hidden">Exit</span></Button></div></header>
    <ColdWaveAlertBanner/><OvercrowdingAlertBanner shelters={shelters} onAuditShelter={openShelterAudit}/>
    <section className="px-5 pt-4">
      <Badge variant="secondary">VOLUNTEER FIELD MODE</Badge>
      <h1 className="mt-3 text-2xl font-bold text-[#203c32]">Hello{user?.name ? `, ${user.name}` : " there"}.</h1>
      <p className="mt-1 text-sm leading-5 text-muted-foreground">Find nearby people who need help. Accept a request only when you can respond.</p>
    </section>
    <section className="mx-5 mt-5 grid grid-cols-2 gap-3">
      <Card><CardContent className="p-4"><div className="flex items-center gap-2 text-primary"><MapPin size={17}/><span className="text-[10px] font-semibold uppercase tracking-wider">Open requests</span></div><p className="mt-2 text-2xl font-bold text-[#294337]">{items.filter((x) => x.can_claim).length}</p></CardContent></Card>
      <Card><CardContent className="p-4"><div className="flex items-center gap-2 text-primary"><Truck size={17}/><span className="text-[10px] font-semibold uppercase tracking-wider">My responses</span></div><p className="mt-2 text-2xl font-bold text-[#294337]">{acceptedCount}</p></CardContent></Card>
    </section>
    <section className="mx-5 mt-5 rounded-2xl border border-[#dce8de] bg-[#f5faf5] p-3">
      <div className="flex items-center justify-between gap-2"><div className="flex min-w-0 items-center gap-2"><LocateFixed size={16} className="shrink-0 text-primary"/><div className="min-w-0"><p className="text-xs font-semibold text-[#334a3c]">Your live location</p><p className="truncate text-[10px] text-muted-foreground">{location ? `${location.latitude.toFixed(4)}, ${location.longitude.toFixed(4)}` : locationError || "Waiting for location permission"}</p></div></div><Button size="sm" variant="outline" onClick={refreshLocationAndRequests}><RefreshCw size={13} className="mr-1"/> Refresh</Button></div>
      <p className="mt-2 text-[10px] text-muted-foreground">Requests refresh automatically every 15 seconds while this page is open.</p>
    </section>
    <section id="overflow-sos" className="mx-5 mt-5 space-y-2"><div className="flex items-center justify-between"><div><p className="eyebrow">FIELD HANDOFFS</p><h2 className="text-sm font-bold text-[#203c32]">Nearby overflow SOS</h2></div><Badge variant="secondary">{overflowSos.length} open</Badge></div>{overflowSos.map((sos) => <Card key={sos.incident_id}><CardContent className="space-y-4 p-4 sm:p-5"><div className="flex min-w-0 flex-wrap items-center justify-between gap-2"><p className="min-w-0 flex-1 text-xs font-semibold leading-5">{sos.shelter_name} · {sos.guest_count} guest(s)</p><Badge variant="destructive">Overflow SOS</Badge></div><p className="text-[10px] text-muted-foreground">{sos.note || "Transfer assistance requested"}</p><details className="min-w-0 rounded-lg border px-3 py-2"><summary className="cursor-pointer list-none text-xs font-semibold text-[#405648]">Source shelter contact details <span className="float-right text-[10px] font-normal text-muted-foreground">Call / Copy</span></summary><div className="pt-2"><ShelterContactActions contact={sos.source_contact || {}}/></div></details><div className="flex min-w-0 flex-wrap gap-2"><select aria-label="Receiving shelter" className="h-10 min-w-0 flex-1 rounded-md border bg-white px-2 text-xs" value={transferTargets[sos.incident_id] || sos.destination_shelter_id || ""} onChange={(e) => setTransferTargets((v) => ({...v,[sos.incident_id]:e.target.value}))}><option value="">Choose receiving shelter</option>{shelters.filter((x) => x.shelter_id !== sos.shelter_id && Number(x.available_beds || 0) >= Number(sos.guest_count || 1)).map((x) => <option key={x.shelter_id} value={x.shelter_id}>{x.name} · {x.available_beds} free</option>)}</select>{(() => { const receiving = shelters.find((x) => x.shelter_id === (transferTargets[sos.incident_id] || sos.destination_shelter_id)); return receiving ? <details className="w-full min-w-0 rounded-lg border px-3 py-2"><summary className="cursor-pointer list-none text-xs font-semibold text-[#405648]">Receiving shelter contact details <span className="float-right text-[10px] font-normal text-muted-foreground">Call / Copy</span></summary><div className="pt-2"><ShelterContactActions shelter={receiving}/></div></details> : null; })()}<Button className="w-full sm:w-auto" size="sm" disabled={!transferTargets[sos.incident_id] && !sos.destination_shelter_id} onClick={async () => { try { await acceptOverflowTransfer(sos.incident_id, transferTargets[sos.incident_id] || sos.destination_shelter_id); toast.success("Transfer accepted and receiving beds held"); const d = await getOverflowSOS(); setOverflowSos(d.items || []); } catch(e) { toast.error(e.message); } }}>Accept Transfer</Button></div></CardContent></Card>)}</section>
    <section className="mx-5 mt-6 space-y-4">
      <div><p className="eyebrow">SHELTER GATE CONSOLE</p><h2 className="text-lg font-bold text-[#203c32]">Walk-in register & active roster</h2><p className="mt-1 text-xs text-muted-foreground">Record arrivals and review persistent check-ins at this shelter or recorded by your account.</p></div>
      <div className="rounded-xl border bg-white p-3">
        <div className="flex min-w-0 flex-wrap items-end gap-3">
          <div className="min-w-0 flex-1">
            <label className="mb-2 block text-xs font-semibold text-[#344a3c]" htmlFor="gate-shelter">Select shelter</label>
            <select id="gate-shelter" className="h-10 w-full min-w-0 rounded-md border bg-white px-3 text-sm" value={selectedShelterId} onChange={(e) => setSelectedShelterId(e.target.value)}>
              {shelters.map((s) => <option key={s.shelter_id || s.id} value={s.shelter_id || s.id}>{s.name}</option>)}
            </select>
          </div>
          <Button type="button" size="sm" variant="outline" className="shrink-0" disabled={!selectedShelterId} onClick={openPulseEditor}>Update Pulse</Button>
        </div>
      </div>
      <Card><CardContent className="p-4">
        <div className="mb-3 flex items-center gap-2"><UserRound size={17} className="text-primary"/><div><h3 className="text-sm font-bold text-[#294337]">Walk-in guest register</h3><p className="text-[10px] text-muted-foreground">For guests without a phone or online request.</p></div></div>
        <div aria-live="polite" className={`mb-3 rounded-xl border p-3 ${selectedShelterFull ? "border-rose-200 bg-rose-50" : "border-[#dce8de] bg-[#f7faf7]"}`}>
          <div className="grid grid-cols-3 gap-2 text-center">
            <div className="min-w-0"><p className="text-[9px] uppercase tracking-wide text-muted-foreground">Remaining</p><p className={`mt-1 text-lg font-extrabold tabular-nums ${selectedShelterFull ? "text-rose-700" : "text-[#294337]"}`}>{selectedShelter ? Math.max(0, remainingBeds) : "—"}</p></div>
            <div className="min-w-0"><p className="text-[9px] uppercase tracking-wide text-muted-foreground">Occupied</p><p className="mt-1 text-lg font-bold tabular-nums text-[#294337]">{selectedShelter?.occupied_beds ?? "—"}</p></div>
            <div className="min-w-0"><p className="text-[9px] uppercase tracking-wide text-muted-foreground">Reserved</p><p className="mt-1 text-lg font-bold tabular-nums text-[#294337]">{selectedShelter?.reserved_beds ?? "—"}</p></div>
          </div>
          {selectedShelterFull && <p className="mt-2 text-[11px] font-bold leading-4 text-rose-700">FULL — override will trigger overflow SOS</p>}
          {!selectedShelterFull && selectedShelter && <p className="mt-2 text-[10px] text-muted-foreground">Live shelter capacity snapshot. Counts refresh after check-in, check-out and pulse updates.</p>}
        </div>
        <Button type="button" variant="destructive" size="sm" className="mb-3 w-full" disabled={!selectedShelterId || gateBusy === "sos"} onClick={async () => { setGateBusy("sos"); try { const sos = await raiseOverflowSOS({ shelter_id: selectedShelterId, latitude: locationRef.current?.latitude, longitude: locationRef.current?.longitude, guest_count: Math.max(1, Number(walkIn.beds || 1)), destination_shelter_id: shelters.find((x) => x.shelter_id !== selectedShelterId && Number(x.available_beds || 0) >= Number(walkIn.beds || 1))?.shelter_id || null, note: "Volunteer raised overflow SOS from shelter gate" }); toast.success(`Overflow SOS raised: ${sos.incident_id}`); const board = await getOverflowSOS(locationRef.current?.latitude, locationRef.current?.longitude); setOverflowSos(board.items || []); } catch (e) { toast.error(e.message); } finally { setGateBusy(""); } }}>{gateBusy === "sos" ? "Broadcasting…" : "Raise Overflow SOS"}</Button>
        {autoSosNotice && <div role="status" className={`mb-3 rounded-xl border p-3 text-xs ${["FAILED", "AUDIT_WARNING"].includes(autoSosNotice.status) ? "border-amber-200 bg-amber-50 text-amber-900" : "border-emerald-200 bg-emerald-50 text-emerald-900"}`}><div className="flex flex-wrap items-center justify-between gap-2"><b>{autoSosNotice.status === "DISPATCHED" ? "Automatic overflow handoff dispatched" : autoSosNotice.status === "COOLDOWN" ? "Overflow handoff already active" : autoSosNotice.status === "AUDIT_WARNING" ? "Overflow dispatched · audit warning" : "Automatic dispatch needs attention"}</b><Badge variant={["FAILED", "AUDIT_WARNING"].includes(autoSosNotice.status) ? "warning" : "success"}>{autoSosNotice.status}</Badge></div><p className="mt-1">{autoSosNotice.message || `${autoSosNotice.shelterName || "Shelter"} · ${autoSosNotice.incidentId || "Existing SOS"}`}</p></div>}
        <form onSubmit={submitWalkIn} className="space-y-3">
          <div className="grid grid-cols-2 gap-2">
            <div><label className="mb-1 block text-[10px] font-medium">Display name (optional)</label><input className="h-9 w-full rounded-md border px-2 text-xs" value={walkIn.display_name} onChange={(e) => setWalkIn((v) => ({...v, display_name:e.target.value}))} placeholder="Walk-in # auto"/></div>
            <div><label className="mb-1 block text-[10px] font-medium">Beds / people</label><input type="number" min="1" max="10" required className="h-9 w-full rounded-md border px-2 text-xs" value={walkIn.beds} onChange={(e) => setWalkIn((v) => ({...v, beds:e.target.value}))}/></div>
            <div><label className="mb-1 block text-[10px] font-medium">Approx. age</label><input type="number" min="0" max="120" className="h-9 w-full rounded-md border px-2 text-xs" value={walkIn.approx_age} onChange={(e) => setWalkIn((v) => ({...v, approx_age:e.target.value}))} placeholder="Approximate"/></div>
            <div><label className="mb-1 block text-[10px] font-medium">Gender (optional)</label><input className="h-9 w-full rounded-md border px-2 text-xs" value={walkIn.gender} onChange={(e) => setWalkIn((v) => ({...v, gender:e.target.value}))} placeholder="Not recorded"/></div>
          </div>
          <div><label className="mb-1 block text-[10px] font-medium">Home state / origin</label><input className="h-9 w-full rounded-md border px-2 text-xs" value={walkIn.home_state} onChange={(e) => setWalkIn((v) => ({...v, home_state:e.target.value}))} placeholder="Optional"/></div>
          <div><label className="mb-1 block text-[10px] font-medium">Reason / notes</label><textarea rows="2" className="w-full rounded-md border p-2 text-xs" value={walkIn.reason} onChange={(e) => setWalkIn((v) => ({...v, reason:e.target.value}))} placeholder="Only operationally necessary details"/><Button type="button" size="sm" variant="outline" className="mt-2 w-full" onClick={toggleWalkInVoice} disabled={gateBusy === "voice"}>{gateBusy === "voice" ? "Transcribing voice note…" : voiceRecording ? "Stop recording" : "Dictate notes with voice"}</Button></div>
          <Button type="submit" className="w-full" disabled={gateBusy === "walkin" || !selectedShelterId}>{gateBusy === "walkin" ? "Registering guest…" : "Check in walk-in guest"}</Button>
        </form>
        <div id="my-check-ins" className="mt-4 border-t pt-3"><div className="mb-2 flex flex-wrap items-center justify-between gap-2"><p className="text-xs font-semibold">Guest check-ins</p><Tabs value={stayView} onValueChange={async (value) => { setStayView(value); if (value === "mine") { try { const d = await getMyVolunteerStays(); setMyStays(d.items || []); } catch (e) { toast.error(e.message); } } }}><TabsList className="h-8"><TabsTrigger className="px-2 text-[10px]" value="active">This shelter</TabsTrigger><TabsTrigger className="px-2 text-[10px]" value="mine">My Check-Ins</TabsTrigger></TabsList></Tabs><Badge variant="secondary">{stayView === "mine" ? myStays.length : stays.length}</Badge></div>
          <input aria-label="Search checked-in guests" className="mb-2 h-9 w-full rounded-md border bg-white px-3 text-xs" value={staySearch} onChange={(e) => { setStaySearch(e.target.value); setStayPage(1); }} placeholder="Search guest name, stay ID or notes"/>
          {!(stayView === "mine" ? myStays : visibleStays).length ? <p className="text-[10px] text-muted-foreground">{stayView === "mine" ? "No check-ins recorded by your account yet." : "No active walk-in stays match this search."}</p> : <div className="space-y-2">{(stayView === "mine" ? myStays : visibleStays).map((stay) => <div key={stay.stay_id} className="flex items-center justify-between gap-2 rounded-lg bg-muted/60 p-2"><div className="min-w-0"><p className="truncate text-xs font-semibold">{stay.display_name}</p><p className="text-[10px] text-muted-foreground">{stay.beds || 1} bed(s) · {stay.checked_in_at ? new Date(stay.checked_in_at).toLocaleString("en-IN") : "Checked in"}</p></div>{stay.status === "CHECKED_IN" && <Button size="sm" variant="outline" disabled={gateBusy === `checkout:${stay.stay_id}`} onClick={() => checkoutStay(stay)}>{gateBusy === `checkout:${stay.stay_id}` ? "Saving…" : "Check out"}</Button>}</div>)}</div>}
          <PaginationControls page={safeStayPage} pageSize={8} total={filteredStays.length} onPageChange={setStayPage} itemLabel="guests"/>
        </div>
      </CardContent></Card>

    </section>

    <Dialog open={pulseOpen} onOpenChange={setPulseOpen}>
      <DialogContent className="max-h-[90vh] w-[min(92vw,640px)] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Update shelter pulse</DialogTitle>
          <DialogDescription>Report the current amenities, food and hygiene conditions at {selectedShelter?.name || "the selected shelter"}. Only the fields you change will be updated.</DialogDescription>
        </DialogHeader>
        <form onSubmit={submitPulse} className="space-y-4">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {[["toilet_working", "Toilets"], ["drinking_water", "Drinking water"], ["blankets_available", "Blankets"], ["bathing_facility", "Bathing facility"], ["accessibility_friendly", "Accessibility friendly"]].map(([field, label]) => <label key={field} className="block min-w-0 text-xs font-semibold text-[#344a3c]">{label}<select className="mt-1 h-10 w-full min-w-0 rounded-md border bg-white px-2 font-normal" value={pulse[field]} onChange={(e) => setPulse((current) => ({ ...current, [field]: e.target.value }))}><option value="">Keep current status</option><option value="true">Available / Working</option><option value="false">Unavailable / Not working</option></select></label>)}
            <label className="block min-w-0 text-xs font-semibold text-[#344a3c]">Food status<select className="mt-1 h-10 w-full min-w-0 rounded-md border bg-white px-2 font-normal" value={pulse.food_status} onChange={(e) => setPulse((current) => ({ ...current, food_status: e.target.value }))}><option value="">Keep current status</option><option value="HOT_MEAL_TODAY">Hot meal today</option><option value="DRY_RATION">Dry ration</option><option value="NONE">No food available</option></select></label>
            <label className="block min-w-0 text-xs font-semibold text-[#344a3c]">Hygiene status<select className="mt-1 h-10 w-full min-w-0 rounded-md border bg-white px-2 font-normal" value={pulse.health_hygiene_status} onChange={(e) => setPulse((current) => ({ ...current, health_hygiene_status: e.target.value }))}><option value="">Keep current status</option><option value="CLEAN_BEDDING">Clean bedding</option><option value="NEEDS_CLEANING">Needs cleaning</option><option value="ILLNESS_RISK">Illness risk</option></select></label>
          </div>
          <label className="block text-xs font-semibold text-[#344a3c]">Food note <textarea maxLength={240} rows={2} className="mt-1 w-full rounded-md border bg-white px-3 py-2 text-xs font-normal" value={pulse.food_note} onChange={(e) => setPulse((current) => ({ ...current, food_note: e.target.value }))} placeholder="Optional food availability details"/></label>
          <label className="block text-xs font-semibold text-[#344a3c]">Pulse notes <textarea maxLength={1000} rows={3} className="mt-1 w-full rounded-md border bg-white px-3 py-2 text-xs font-normal" value={pulse.note} onChange={(e) => setPulse((current) => ({ ...current, note: e.target.value }))} placeholder="What did you observe during this field check?"/></label>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => setPulseOpen(false)} disabled={pulseBusy}>Cancel</Button>
            <Button type="submit" disabled={pulseBusy || !selectedShelterId}>{pulseBusy ? "Saving pulse…" : "Save Update Pulse"}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>

    <div className="mx-5"><TriageHandoffTimeline shelterId={selectedShelterId} compact/></div>
    <div className="mx-5 mt-6 flex items-center justify-between"><div><p className="eyebrow">LIVE RESPONSE QUEUE</p><h2 className="text-lg font-bold text-[#203c32]">Nearby requests</h2></div><Badge variant="outline">{location ? "Distance shown when available" : "All eligible requests"}</Badge></div>
    <div className="mx-5 mt-3 flex items-center gap-2 rounded-xl border bg-white px-3"><input aria-label="Search response queue" className="h-10 min-w-0 flex-1 bg-transparent text-xs outline-none" value={requestSearch} onChange={(e) => { setRequestSearch(e.target.value); setRequestPage(1); }} placeholder="Search location, request, shelter or volunteer"/><Badge variant="secondary">{filteredRequests.length}</Badge></div>
    {!location && !loading && <div className="mx-5 mt-3 flex flex-wrap items-center justify-between gap-2 rounded-lg bg-amber-50 p-3 text-[11px] text-amber-900"><span>GPS unavailable — showing all eligible requests. Distances are hidden until location is enabled.</span><Button size="sm" variant="outline" onClick={refreshLocationAndRequests}>Enable GPS</Button></div>}{loading ? <div className="mx-5 mt-4 space-y-3"><Skeleton className="h-56"/><Skeleton className="h-56"/></div> : !filteredRequests.length ? <div className="mx-5 mt-4 rounded-xl border border-dashed p-7 text-center"><CheckCircle2 className="mx-auto text-primary"/><p className="mt-2 text-sm font-semibold text-[#344a3c]">No open requests</p><p className="mt-1 text-xs text-muted-foreground">Eligible requests from across the response area will appear here automatically.</p></div> : <div className="mx-5 mt-4 space-y-4">{visibleRequests.map((item) => {
      const id = item.incident_id || item.id;
      const isMine = item.claimed_by_me;
      const activeBusy = busy.startsWith(`${id}:`);
      const mapPoint = item.latitude != null && item.longitude != null;
      return <Card key={id} className={isMine ? "border-primary/40 shadow-sm" : ""}><CardContent className="p-4">
        <div className="flex items-start justify-between gap-2"><div><Badge variant={isMine ? "success" : "secondary"}>{isMine ? "Assigned to you" : item.status === "SUBMITTED" ? "AI triage in progress" : item.status === "UNDER_REVIEW" ? "Needs response-team review" : "Shelter reserved"}</Badge><h3 className="mt-2 text-sm font-bold text-[#294337]">{item.location_label || "Emergency location"}</h3><p className="mt-1 flex items-center gap-1 text-[11px] font-semibold text-primary"><Navigation size={12}/>{km(item.distance_from_volunteer_km)}</p></div><Badge variant="outline">{item.group_size || 1} {Number(item.group_size || 1) === 1 ? "person" : "people"}</Badge></div>
        {item.selection_basis?.length > 0 && <details className="mt-3 rounded-lg border border-[#dce8dd] bg-[#f7faf7] p-3"><summary className="cursor-pointer text-xs font-semibold text-[#344a3c]">Why this shelter was selected</summary><ul className="mt-2 list-disc space-y-1 pl-4 text-[11px] leading-4 text-muted-foreground">{item.selection_basis.slice(0, 7).map((reason, index) => <li key={index}>{reason}</li>)}</ul>{item.agent_mode && <p className="mt-2 text-[10px] text-muted-foreground">Routing mode: {item.agent_mode}</p>}</details>}
        <p className="mt-3 text-xs leading-5 text-[#4a5b50]">{item.transcript || item.notes || "Citizen requested emergency shelter assistance."}</p>
        <div className="mt-3 grid grid-cols-2 gap-2 rounded-xl bg-muted p-3"><div><p className="text-[9px] uppercase tracking-wider text-muted-foreground">Shelter match</p><p className="mt-1 text-xs font-semibold text-[#344a3c]">{item.shelter_name || "Awaiting allocation"}</p></div><div><p className="text-[9px] uppercase tracking-wider text-muted-foreground">Beds</p><p className="mt-1 text-xs font-semibold text-[#344a3c]">{item.beds_requested || item.group_size || 1}</p></div>{item.volunteer_name && <div className="col-span-2"><p className="text-[9px] uppercase tracking-wider text-muted-foreground">Volunteer</p><p className="mt-1 text-xs font-semibold text-[#344a3c]">{item.volunteer_name}</p></div>}</div>
        <div className="mt-3 flex flex-wrap gap-2">
          {mapPoint && <Button asChild size="sm" variant="outline"><a href={mapsUrl(item.latitude, item.longitude)} target="_blank" rel="noreferrer"><MapPin size={13} className="mr-1"/> Navigate to person</a></Button>}
          {item.shelter_latitude != null && item.shelter_longitude != null && <Button asChild size="sm" variant="outline"><a href={mapsUrl(item.shelter_latitude, item.shelter_longitude)} target="_blank" rel="noreferrer"><Navigation size={13} className="mr-1"/> Shelter directions</a></Button>}
        </div>
        {item.can_claim && <Button className="mt-3 w-full" onClick={() => runAction(item, "CLAIM")} disabled={activeBusy}>{busy === `${id}:CLAIM` ? "Accepting request…" : "Accept & offer pickup"}</Button>}
        {!isMine && item.status === "UNDER_REVIEW" && <p className="mt-3 rounded-lg bg-amber-50 p-3 text-[10px] leading-4 text-amber-800">Shelter allocation is still being reviewed. Pickup becomes available after a suitable bed is reserved.</p>}
        {isMine && item.status === "RESCUE_ASSIGNED" && <Button className="mt-3 w-full" onClick={() => runAction(item, "PICKED_UP")} disabled={activeBusy || !item.reservation_id}>{activeBusy ? "Updating…" : "Mark citizen picked up"}</Button>}
        {isMine && item.status === "PICKED_UP" && <Button className="mt-3 w-full" onClick={() => runAction(item, "ARRIVAL_REPORTED")} disabled={activeBusy}>{activeBusy ? "Updating…" : "Arrived at shelter"}</Button>}
        {isMine && ["RESCUE_ASSIGNED", "PICKED_UP"].includes(item.status) && item.reservation_id && <div className="mt-3 flex gap-2"><select aria-label="Not found reason" className="h-10 min-w-0 flex-1 rounded-md border bg-white px-2 text-xs" value={releaseReason} onChange={(e) => setReleaseReason(e.target.value)}><option>Moved on</option><option>Already with NGO</option><option>Wrong landmark</option></select><Button size="sm" variant="destructive" disabled={activeBusy} onClick={() => releaseHold(item)}>Not found / Release hold</Button></div>}
        {isMine && item.status === "ARRIVAL_REPORTED" && <div className="mt-3 space-y-2"><div className="flex items-center gap-2 rounded-lg bg-emerald-50 p-3 text-emerald-800"><ShieldCheck size={15}/><p className="text-xs font-medium">You have reached the shelter. Confirm physical handover to complete check-in.</p></div><Button className="w-full" onClick={() => runAction(item, "CHECK_IN")} disabled={activeBusy || !item.reservation_id}>{activeBusy ? "Confirming check-in…" : "I have checked them in"}</Button></div>}
        {isMine && ["CHECKED_IN", "COMPLETED"].includes(item.status) && <div className="mt-3 flex items-center gap-2 rounded-lg bg-emerald-50 p-3 text-emerald-800"><ShieldCheck size={15}/><p className="text-xs font-medium">Physical check-in confirmed. The control room can complete the response.</p></div>}
        {isMine && ["CHECKED_IN", "COMPLETED"].includes(item.status) && ["CHECKED_IN", "COMPLETED"].includes(item.reservation_status) && <Button className="mt-3 w-full" variant="outline" disabled={activeBusy} onClick={async () => { setBusy(`${id}:CHECK_OUT`); try { await checkoutReservation(item.reservation_id); toast.success("Guest checked out and bed returned to availability"); await loadRequests(locationRef.current); } catch (error) { toast.error(error.message); } finally { setBusy(""); } }}>{activeBusy ? "Checking out…" : "Check out from shelter"}</Button>}
        {isMine && item.status === "RESCUE_ASSIGNED" && !item.reservation_id && <p className="mt-3 text-[10px] leading-4 text-muted-foreground">You accepted this request. Shelter allocation is still under review, so pickup cannot be started yet.</p>}
        <p className="mt-3 flex items-center gap-1 text-[10px] text-muted-foreground"><Clock3 size={11}/>{item.created_at ? new Date(item.created_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" }) : "Recently submitted"}</p>
      </CardContent></Card>;
    })}</div>}
    {!loading && filteredRequests.length > 0 && <div className="mx-5"><PaginationControls page={safeRequestPage} pageSize={8} total={filteredRequests.length} onPageChange={setRequestPage} itemLabel="requests"/></div>}
    <div className="mx-5 mt-6 flex items-start gap-2 text-[10px] leading-4 text-muted-foreground"><ShieldCheck size={13} className="mt-0.5 shrink-0"/> Accept only requests you can safely respond to. The assigned volunteer or an administrator can confirm physical check-in; administrators retain final request completion authority.</div>
    <BottomNav/>
  </main>;
}
