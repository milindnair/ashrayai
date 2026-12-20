"use client";
import { useEffect, useState } from "react";
import { AlertTriangle, CloudSnow, X, Thermometer } from "lucide-react";
import { getColdWaveAlert } from "@/lib/api";
import { Button } from "@/components/ui/button";

export default function ColdWaveAlertBanner({ onAuditShelter }) {
  const [alert, setAlert] = useState(null);
  const [dismissed, setDismissed] = useState(false);
  const [loading, setLoading] = useState(true);
  useEffect(() => { let active = true; const load = () => getColdWaveAlert().then((data) => { if (active) setAlert(data); }).catch((error) => { if (active) setAlert({ alert_level: "UNKNOWN", minimum_temperature_c: null, warning: error.message }); }).finally(() => { if (active) setLoading(false); }); load(); const timer = setInterval(load, 15 * 60 * 1000); return () => { active = false; clearInterval(timer); }; }, []);
  if (dismissed) return null;
  const level = alert?.alert_level || "UNKNOWN";
  const severe = level === "COLD_WAVE_ALERT";
  const watch = level === "COLD_WATCH";
  const tone = severe ? "border-rose-200 bg-rose-50 text-rose-900" : watch ? "border-amber-200 bg-amber-50 text-amber-900" : "border-[#dce8df] bg-[#f6faf6] text-[#294337]";
  return <section className={`mx-5 mt-3 rounded-xl border p-3 ${tone}`} role="status">
    <div className="flex items-start gap-2"><div className="mt-0.5 shrink-0"><CloudSnow size={17}/></div><div className="min-w-0 flex-1"><div className="flex flex-wrap items-center gap-2"><p className="text-xs font-bold">{loading ? "Checking weather forecast…" : severe ? "Cold-wave alert" : watch ? "Cold watch" : level === "NORMAL" ? "Current forecast · Normal" : "Current forecast · Status unavailable"}</p>{alert?.minimum_temperature_c != null && <span className="rounded-full bg-white/80 px-2 py-0.5 text-[9px] font-semibold"><Thermometer size={11} className="mr-1 inline"/>5-day low {Number(alert.minimum_temperature_c).toFixed(1)}°C</span>}</div><p className="mt-1 text-[10px] leading-4">{loading ? "Connecting to Open-Meteo…" : alert?.message || alert?.warning || "Forecast status will appear when the weather service responds."}</p><p className="mt-1 text-[9px] opacity-75">Open-Meteo · New Delhi · {alert?.stale ? "Cached / stale forecast" : alert?.fetched_at ? `Updated ${new Date(alert.fetched_at).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" })}` : "Awaiting forecast"}</p>{onAuditShelter && (severe || watch) && <Button size="sm" variant="outline" className="mt-2 h-8 border-current bg-white/70 text-[10px]" onClick={onAuditShelter}><AlertTriangle size={13} className="mr-1"/> Audit shelter</Button>}</div><button type="button" className="rounded-md p-1 opacity-60 hover:bg-black/5" onClick={() => setDismissed(true)} aria-label="Dismiss forecast status"><X size={14}/></button></div>
  </section>;
}
