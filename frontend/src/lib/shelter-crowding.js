/** Shared shelter crowding rules. Reserved beds remain a separate metric. */
export function getShelterCrowding(shelter = {}) {
  const rawAvailable = shelter.available_beds;
  const hasAvailable = rawAvailable !== undefined && rawAvailable !== null && rawAvailable !== "";
  const available = hasAvailable ? Math.max(0, Number(rawAvailable) || 0) : null;
  const capacity = Math.max(Number(shelter.total_capacity || shelter.verified_capacity || 0) || 0, 1);
  const full = hasAvailable && available === 0;
  const occupiedRatio = Math.max(0, Number(shelter.occupied_beds || 0) || 0) / capacity;
  const ratio = full ? 1 : occupiedRatio;
  const crowded = full || ratio >= 0.85;
  const level = full ? "FULL" : crowded ? "CROWDED" : ratio < 0.60 ? "COMFORTABLE" : "MODERATE";
  return {
    occupancyPct: full ? 100 : Math.round(ratio * 1000) / 10,
    occupancyRatio: ratio,
    isFull: full,
    isOvercrowded: crowded,
    crowdingLevel: level,
  };
}

export function isShelterOvercrowded(shelter) {
  return getShelterCrowding(shelter).isOvercrowded;
}
