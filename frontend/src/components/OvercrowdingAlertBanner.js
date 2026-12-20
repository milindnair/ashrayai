"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { AlertTriangle } from "lucide-react";
import { getShelters } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { isShelterOvercrowded } from "@/lib/shelter-crowding";

export default function OvercrowdingAlertBanner({ shelters: suppliedShelters, onAuditShelter }) {
  const [loaded, setLoaded] = useState(false);
  const [shelters, setShelters] = useState(suppliedShelters || []);
  useEffect(() => { if (suppliedShelters) { setShelters(suppliedShelters); setLoaded(true); return; } let live = true; getShelters().then((data) => { if (live) setShelters(data.items || []); }).catch(() => {}).finally(() => { if (live) setLoaded(true); }); return () => { live = false; }; }, [suppliedShelters]);
  const crowded = shelters.filter(isShelterOvercrowded).sort((a, b) => {
    const aFull = Number(a.available_beds ?? -1) === 0 ? 1 : 0;
    const bFull = Number(b.available_beds ?? -1) === 0 ? 1 : 0;
    return bFull - aFull || (Number(b.occupancy_pct ?? 0) - Number(a.occupancy_pct ?? 0));
  });
  if (!loaded || !crowded.length) return null;
  return <section className="mx-5 mt-3 flex flex-wrap items-center gap-2 rounded-xl border border-rose-200 bg-rose-50 p-3" role="status"><AlertTriangle size={16} className="shrink-0 text-rose-700"/><div className="min-w-0 flex-1"><p className="text-xs font-bold text-rose-900">Overcrowding alert · {crowded.length} shelter{crowded.length === 1 ? "" : "s"} at or above 85%</p><p className="mt-0.5 text-[10px] text-rose-800">Review capacity, bed movement and alternative shelter readiness.</p></div>{onAuditShelter ? <Button size="sm" variant="outline" className="border-rose-300 bg-white text-rose-800" onClick={() => onAuditShelter(crowded[0])}>Audit shelter</Button> : <Button asChild size="sm" variant="outline" className="border-rose-300 bg-white text-rose-800"><Link href="/admin/shelters?filter=crowded">Review shelters</Link></Button>}</section>;
}
