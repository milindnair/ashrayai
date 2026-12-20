"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowRight, CloudMoon, Mic, MapPin, ShieldCheck, Snowflake, Wind } from "lucide-react";
import TopBar from "@/components/TopBar";
import BottomNav from "@/components/BottomNav";
import ShelterCard from "@/components/ShelterCard";
import { getShelters, getWeather } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { toast } from "sonner";
import { ASHRAY_SERVICE_AREA } from "@/lib/map-constants";

export default function CitizenHome() {
  const [shelters, setShelters] = useState([]);
  const [location] = useState(ASHRAY_SERVICE_AREA.label);
  const [coords] = useState({ latitude: ASHRAY_SERVICE_AREA.latitude, longitude: ASHRAY_SERVICE_AREA.longitude });
  const [loading, setLoading] = useState(true);
  const [weather, setWeather] = useState(null);
  const [weatherLoading, setWeatherLoading] = useState(true);
  const [weatherMessage, setWeatherMessage] = useState("Share your location to see local weather.");
  useEffect(() => {
    let active = true;
    getShelters().then((d) => { if (active) setShelters(d.items || d.shelters || d); }).catch((e) => { if (active) { setShelters([]); toast.error(`Could not load nearby shelters: ${e.message}`); } }).finally(() => { if (active) setLoading(false); });
    // The home/map view is anchored to the Delhi shelter service area so the
    // location label, nearby list and OpenWeather card remain consistent.
    // Citizen emergency reports still capture actual device GPS on the report page.
    getWeather(ASHRAY_SERVICE_AREA.latitude, ASHRAY_SERVICE_AREA.longitude)
      .then((current) => { if (active) { setWeather(current); setWeatherMessage(""); } })
      .catch((e) => { if (active) setWeatherMessage(e.message || "Current weather is unavailable."); })
      .finally(() => { if (active) setWeatherLoading(false); });
    return () => { active = false; };
  }, []);
  const nearbyShelters = shelters.map((s) => {
    if (!coords || !Number.isFinite(Number(s.latitude)) || !Number.isFinite(Number(s.longitude))) return s;
    const toRad = (v) => v * Math.PI / 180;
    const dLat = toRad(Number(s.latitude) - coords.latitude);
    const dLon = toRad(Number(s.longitude) - coords.longitude);
    const a = Math.sin(dLat / 2) ** 2 + Math.cos(toRad(coords.latitude)) * Math.cos(toRad(Number(s.latitude))) * Math.sin(dLon / 2) ** 2;
    return { ...s, distance_km: 6371 * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a)) };
  }).sort((a, b) => (a.distance_km ?? Infinity) - (b.distance_km ?? Infinity));
  return <main className="app-screen min-h-screen space-y-6 overflow-x-hidden pb-28">
    <TopBar location={location}/>
    <section className="px-5 pt-2">
      <p className="eyebrow">WINTER RESPONSE</p>
      <h1 className="mt-1 text-[26px] font-bold tracking-tight text-[#203c32]">Good evening.</h1>
      <p className="mt-1 text-sm text-muted-foreground">Let’s help you find a safe place tonight.</p>
    </section>
    <Card className="mx-5 mt-5 overflow-hidden border-0 bg-[#173e32] text-white shadow-[0_12px_35px_rgba(26,64,51,.14)]">
      <CardContent className="p-5">
        <div className="flex items-start justify-between gap-4">
          <div><div className="flex items-center gap-2 text-[10px] font-bold uppercase tracking-[.16em] text-[#bdd6c8]"><Snowflake size={13}/> Need help right now?</div><h2 className="mt-3 max-w-[240px] text-[21px] font-bold leading-7">Tell us what you need. We’ll help you find shelter.</h2></div>
          <div className="grid h-12 w-12 shrink-0 place-items-center rounded-2xl bg-white/10"><Mic size={23}/></div>
        </div>
        <Button asChild variant="accent" size="lg" className="mt-5 w-full text-[#293c31]"><Link href="/citizen/report"><Mic/> Record a voice request <ArrowRight/></Link></Button>
        <p className="mt-2 text-center text-[10px] text-white/55">You can speak in Hindi or English. A photo is optional.</p>
      </CardContent>
    </Card>
    <section className="mx-5 mt-5 grid grid-cols-2 gap-3">
      <Card><CardContent className="p-4">
        <div className="flex items-center justify-between text-muted-foreground"><CloudMoon size={17}/><span className="text-[9px] font-bold uppercase tracking-wider">Weather now</span></div>
        {weatherLoading ? <Skeleton className="mt-3 h-10 w-24"/> : weather ? <><div className="mt-2 flex items-center gap-1">{weather.icon && <img src={`https://openweathermap.org/img/wn/${weather.icon}@2x.png`} alt="" className="h-10 w-10"/>}<div className="text-2xl font-bold text-[#293f34]">{Math.round(weather.temperature_c)}°<span className="ml-1 text-xs font-medium text-muted-foreground">C</span></div></div><p className="mt-1 truncate text-[11px] capitalize text-muted-foreground">{weather.description} · {weather.location}</p></> : <p className="mt-3 text-[11px] leading-4 text-muted-foreground">{weatherMessage}</p>}
      </CardContent></Card>
      <Card><CardContent className="p-4">
        <div className="flex items-center justify-between text-muted-foreground"><Wind size={17}/><span className="text-[9px] font-bold uppercase tracking-wider">Feels like</span></div>
        {weatherLoading ? <Skeleton className="mt-3 h-10 w-24"/> : weather ? <><div className="mt-2 text-2xl font-bold text-[#293f34]">{Math.round(weather.feels_like_c)}°<span className="ml-1 text-xs font-medium text-muted-foreground">C</span></div><p className="mt-1 text-[11px] text-muted-foreground">Wind {Number(weather.wind_speed_mps || 0).toFixed(1)} m/s · Humidity {weather.humidity_percent ?? "—"}%</p></> : <p className="mt-3 text-[11px] leading-4 text-muted-foreground">Live conditions will appear here when location is available.</p>}
      </CardContent></Card>
    </section>
    <section className="mt-7 px-5">
      <div className="mb-3 flex items-end justify-between"><div><p className="eyebrow">CLOSE TO YOU</p><h2 className="mt-1 text-lg font-bold text-[#263e33]">Nearby shelters</h2></div><Button asChild variant="link" size="sm" className="h-auto px-0 text-xs"><Link href="/citizen/explore">View map <ArrowRight/></Link></Button></div>
      {loading ? <div className="space-y-3"><Skeleton className="h-32"/><Skeleton className="h-32"/></div> : nearbyShelters.length ? <div className="space-y-3">{nearbyShelters.slice(0, 3).map((s) => <ShelterCard key={s.shelter_id || s.id} shelter={s} compact/>)}</div> : <div className="empty-state"><MapPin size={23}/><p className="mt-2 text-sm font-semibold">Shelters will appear here</p><p className="mt-1 text-xs">Connect the backend or add verified shelter records.</p></div>}
    </section>
    <Card className="mx-5 mt-6"><CardContent className="flex items-start gap-2 p-4"><ShieldCheck size={17} className="mt-0.5 shrink-0 text-[#2b8766]"/><div><p className="text-xs font-bold text-[#33483b]">Availability with context</p><p className="mt-1 text-xs leading-5 text-muted-foreground">Shelter listings distinguish verified capacity from indicative records. Confirm indicative availability before travelling.</p><Badge variant="secondary" className="mt-2">Safety and capacity checks</Badge></div></CardContent></Card>
    <BottomNav/>
  </main>;
}
