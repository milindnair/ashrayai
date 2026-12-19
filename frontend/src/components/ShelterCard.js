import Link from "next/link";
import { ArrowUpRight, BedDouble, MapPin, ShieldCheck, Toilet } from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";

export default function ShelterCard({ shelter, compact = false }) {
  const available = Number(shelter.available_beds ?? Math.max(0, Number(shelter.verified_capacity || 0) - Number(shelter.occupied_beds || 0) - Number(shelter.reserved_beds || 0) - Number(shelter.unavailable_beds || 0)));
  return <Link href={`/citizen/shelters/${shelter.shelter_id || shelter.id}`} className="block outline-none transition-transform focus-visible:rounded-2xl focus-visible:ring-2 focus-visible:ring-ring active:scale-[.99]">
    <Card className="group overflow-hidden transition-shadow hover:shadow-md">
      <CardContent className="p-4">
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <div className="mb-1 flex items-center gap-1.5"><span className="text-[15px] font-bold text-[#203d32]">{shelter.name}</span>{shelter.verified && <ShieldCheck size={15} className="shrink-0 text-[#2c8766]"/>}</div>
            <p className="flex items-center gap-1 text-xs text-[#7b817a]"><MapPin size={12}/>{shelter.address || "Address not added"}{Number.isFinite(Number(shelter.distance_km)) && <span className="ml-1 text-[#438263]">· {Number(shelter.distance_km).toFixed(1)} km</span>}</p>
          </div>
          <ArrowUpRight size={17} className="shrink-0 text-[#91a096] transition group-hover:-translate-y-0.5 group-hover:translate-x-0.5"/>
        </div>
        <div className="mt-4 flex flex-wrap items-center gap-2">
          <Badge variant={available > 5 ? "success" : available > 0 ? "warning" : "destructive"}><BedDouble size={13}/><b>{available}</b> verified beds free</Badge>
          {!compact && <Badge variant="secondary"><Toilet size={12}/>{shelter.toilet_working ? "Toilets working" : "Toilet status unknown"}</Badge>}
        </div>
        <div className="mt-3 flex items-center justify-between border-t border-[#f0eee8] pt-3 text-[10px] font-medium text-[#81877e]">
          <span>{shelter.source === "SIMULATED_DEMO_DATA" ? "Simulated demo data" : (shelter.category || "Night shelter")}</span>
          <span>{shelter.last_verified_at ? `Checked ${new Date(shelter.last_verified_at).toLocaleDateString("en-IN", { day: "numeric", month: "short" })}` : "Verification date unavailable"}</span>
        </div>
      </CardContent>
    </Card>
  </Link>;
}
