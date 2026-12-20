"use client";
import { MapContainer, TileLayer, CircleMarker, Popup, useMap } from "react-leaflet";
import { useEffect } from "react";
import L from "leaflet";
import { ASHRAY_MAP_CENTER } from "@/lib/map-constants";

function FitShelters({ shelters }) {
  const map = useMap();
  useEffect(() => {
    const points = shelters
      .filter((s) => Number.isFinite(Number(s.latitude)) && Number.isFinite(Number(s.longitude)))
      .map((s) => [Number(s.latitude), Number(s.longitude)]);
    if (points.length > 1) map.fitBounds(L.latLngBounds(points), { padding: [28, 28], maxZoom: 12 });
    else if (points.length === 1) map.setView(points[0], 13);
    else map.setView(ASHRAY_MAP_CENTER, 10);
  }, [shelters, map]);
  return null;
}

export default function ShelterMap({ shelters = [], onSelect, center = ASHRAY_MAP_CENTER }) {
  const valid = shelters.filter((s) => Number.isFinite(Number(s.latitude)) && Number.isFinite(Number(s.longitude)));
  return <div className="map-shell">
    <MapContainer center={center || ASHRAY_MAP_CENTER} zoom={10} scrollWheelZoom className="h-full w-full">
      <FitShelters shelters={valid} />
      <TileLayer attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>' url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" />
      {valid.map((s) => {
        const count = Number(s.available_beds ?? 0);
        const indicative = s.source === "SEEDED_INDICATIVE_DATA";
        const fill = count > 5 ? "#278664" : count > 0 ? "#d28c3e" : "#c45f55";
        return <CircleMarker key={s.shelter_id || s.id} center={[Number(s.latitude), Number(s.longitude)]} radius={9} pathOptions={{ color: "white", weight: 3, fillColor: fill, fillOpacity: 1 }} eventHandlers={{ click: () => onSelect?.(s) }}>
          <Popup><div className="min-w-[150px]"><b>{s.name}</b><p className="text-xs">{count} {indicative ? "indicative beds" : "verified beds"} available</p><button className="mt-2 text-xs font-bold text-[#17664c]" onClick={() => onSelect?.(s)}>View shelter →</button></div></Popup>
        </CircleMarker>;
      })}
    </MapContainer>
  </div>;
}
