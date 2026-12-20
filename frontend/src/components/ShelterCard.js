import Link from "next/link";
import { ArrowUpRight, BedDouble, MapPin, ShieldCheck, Toilet } from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import ShelterPhoto from "@/components/ShelterPhoto";
import ShelterStatusChips from "@/components/ShelterStatusChips";
import ShelterContactActions from "@/components/ShelterContactActions";

export default function ShelterCard({ shelter, compact = false, href }) {
  const available = Number(shelter.available_beds ?? Math.max(0, Number(shelter.verified_capacity || 0) - Number(shelter.occupied_beds || 0) - Number(shelter.reserved_beds || 0) - Number(shelter.unavailable_beds || 0)));
  const indicative = shelter.trust_label !== "Field Verified";
  const amenityStale = shelter.amenity_ttl_stale !== false;
  return <Card className="overflow-hidden transition-shadow hover:shadow-md">
    <Link href={href || `/citizen/shelters/${shelter.shelter_id || shelter.id}`} className="group block outline-none focus-visible:ring-2 focus-visible:ring-ring">
      <div className="relative h-32 overflow-hidden bg-[#e9eee7]"><ShelterPhoto shelter={shelter} className="h-full w-full object-cover transition-transform duration-500 group-hover:scale-[1.03]"/><Badge variant={indicative ? "warning" : "success"} className="absolute bottom-2 left-2 border border-white/70 bg-white/95 text-[#356147]">{indicative ? "Indicative" : "Field Verified"}</Badge></div>
      <CardContent className="p-4">
        <div className="flex items-start justify-between gap-2"><div className="min-w-0"><div className="mb-1 flex items-center gap-1.5"><span className="text-[15px] font-bold text-[#203d32]">{shelter.name}</span>{shelter.verified && !indicative && <ShieldCheck size={15} className="shrink-0 text-[#2c8766]"/>}</div><p className="flex flex-wrap items-center gap-1 text-xs text-[#7b817a]"><MapPin size={12}/>{shelter.address || "Address not added"}{Number.isFinite(Number(shelter.distance_km)) && <span className="ml-1 text-[#438263]">· {Number(shelter.distance_km).toFixed(1)} km</span>}</p></div><ArrowUpRight size={17} className="shrink-0 text-[#91a096]"/></div>
        <div className="mt-4 flex flex-wrap items-center gap-2"><Badge variant={available > 5 ? "success" : available > 0 ? "warning" : "destructive"}><BedDouble size={13}/><b>{available}</b> {indicative ? "indicative beds free" : "verified beds free"}</Badge>{!compact && <Badge variant={shelter.toilet_working === true ? "success" : shelter.toilet_working === false ? "destructive" : "secondary"}><Toilet size={12}/>{shelter.toilet_working === true ? "Toilets working" : shelter.toilet_working === false ? "Toilet unavailable" : "Toilet status unknown"}</Badge>}{!compact && <Badge variant={amenityStale ? "warning" : "outline"}>{amenityStale ? "Amenity check overdue" : `Amenities checked ${shelter.amenity_updated_at ? new Date(shelter.amenity_updated_at).toLocaleDateString("en-IN") : "recently"}`}</Badge>}</div>
        <ShelterStatusChips shelter={shelter} className="mt-3"/>
      </CardContent>
    </Link>
    <div className="border-t px-4 py-2"><ShelterContactActions shelter={shelter} compact/></div>
  </Card>;
}
