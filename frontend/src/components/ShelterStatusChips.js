import { Badge } from "@/components/ui/badge";
import { getShelterCrowding } from "@/lib/shelter-crowding";

export default function ShelterStatusChips({ shelter, className = "" }) {
  const crowding = getShelterCrowding(shelter);
  const occupancy = crowding.occupancyPct / 100;
  const level = crowding.crowdingLevel;
  const crowdVariant = ["FULL", "CROWDED"].includes(level) ? "destructive" : level === "MODERATE" ? "warning" : level === "COMFORTABLE" ? "success" : "secondary";
  const hygiene = String(shelter?.health_hygiene_status || "").toUpperCase();
  const hygieneLabel = hygiene === "CLEAN_BEDDING" ? "Clean bedding" : hygiene === "NEEDS_CLEANING" ? "Needs cleaning" : hygiene === "ILLNESS_RISK" ? "Illness risk" : "Hygiene unreported";
  const hygieneVariant = hygiene === "CLEAN_BEDDING" ? "success" : hygiene === "NEEDS_CLEANING" ? "warning" : hygiene === "ILLNESS_RISK" ? "destructive" : "secondary";
  const food = String(shelter?.food_status || "").toUpperCase();
  const foodLabel = food === "HOT_MEAL_TODAY" ? "Hot meal today" : food === "DRY_RATION" ? "Dry ration" : food === "NONE" ? "No food reported" : "Food unreported";
  const foodVariant = food === "HOT_MEAL_TODAY" ? "success" : food === "DRY_RATION" ? "secondary" : food === "NONE" ? "destructive" : "outline";
  const crowdText = `Occupancy ${Math.round(occupancy * 100)}% · ${level.toLowerCase()}`;
  return <div className={`flex flex-wrap gap-1.5 ${className}`}>
    <Badge variant={crowdVariant} className="text-[9px]">{crowdText}</Badge>
    <Badge variant="secondary" className="text-[9px]">{Number(shelter?.reserved_beds || 0)} reserved</Badge>
    <Badge variant={hygieneVariant} className="text-[9px]">{hygieneLabel}</Badge>
    <Badge variant={foodVariant} className="text-[9px]">{foodLabel}</Badge>
  </div>;
}
