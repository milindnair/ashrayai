"use client";
import { Search } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";

const FILTERS = [
  ["amenity_status", "All amenity states", ["WORKING", "DEGRADED", "OUT_OF_SERVICE"]],
  ["food_status", "All food states", ["HOT_MEAL_TODAY", "DRY_RATION", "NONE"]],
  ["health_hygiene_status", "All hygiene states", ["CLEAN_BEDDING", "NEEDS_CLEANING", "ILLNESS_RISK"]],
  ["crowding_level", "All crowding levels", ["COMFORTABLE", "MODERATE", "CROWDED", "FULL"]],
  ["verification_status", "All verification states", ["VERIFIED_OK", "NEEDS_AUDIT"]],
];

export function ShelterListControls({ search, onSearchChange, filters = {}, onFilterChange, onReset }) {
  return <div className="space-y-2 rounded-xl border bg-white p-3">
    <div className="flex items-center gap-2"><Search size={16} className="shrink-0 text-muted-foreground"/><Input value={search} onChange={(e) => onSearchChange(e.target.value)} placeholder="Search shelter, NS code or area" className="h-9 border-0 shadow-none focus-visible:ring-0"/></div>
    <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
      {FILTERS.map(([key, label, values]) => <select key={key} aria-label={label} className="h-9 min-w-0 rounded-md border bg-white px-2 text-[11px]" value={filters[key] || "ALL"} onChange={(e) => onFilterChange(key, e.target.value)}><option value="ALL">{label}</option>{values.map((value) => <option key={value} value={value}>{value.replaceAll("_", " ")}</option>)}</select>)}
    </div>
    <div className="flex justify-end"><Button type="button" variant="ghost" size="sm" className="h-7 text-[10px]" onClick={onReset}>Clear filters</Button></div>
  </div>;
}

export function PaginationControls({ page, pageSize = 10, total, onPageChange, itemLabel = "shelters" }) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  if (total <= pageSize) return <p className="mt-2 text-center text-[10px] text-muted-foreground">Showing {total} {itemLabel}</p>;
  return <div className="mt-3 flex items-center justify-between gap-2"><p className="text-[10px] text-muted-foreground">Showing {(page - 1) * pageSize + 1}–{Math.min(page * pageSize, total)} of {total} {itemLabel} {itemLabel}</p><div className="flex gap-2"><Button size="sm" variant="outline" disabled={page <= 1} onClick={() => onPageChange(page - 1)}>Previous</Button><Button size="sm" variant="outline" disabled={page >= pages} onClick={() => onPageChange(page + 1)}>Next</Button></div></div>;
}

export function filterShelterRows(rows, search, filters = {}) {
  const q = String(search || "").trim().toLowerCase();
  return (rows || []).filter((s) => {
    const text = [s.name, s.address, s.ns_code, s.shelter_id, s.area, s.category].join(" ").toLowerCase();
    if (q && !text.includes(q)) return false;
    return Object.entries(filters).every(([key, value]) => {
      if (!value || value === "ALL") return true;
      if (key === "crowding_level" && value === "CROWDED") {
        const available = s.available_beds == null ? null : Number(s.available_beds);
        const capacity = Math.max(Number(s.total_capacity || s.verified_capacity || 0), 1);
        return (available !== null && available === 0) || Number(s.occupied_beds || 0) / capacity >= 0.85;
      }
      const actual = s[key] || (key === "verification_status" ? (s.verified ? "VERIFIED_OK" : "NEEDS_AUDIT") : "");
      return String(actual).toUpperCase() === String(value).toUpperCase();
    });
  });
}
