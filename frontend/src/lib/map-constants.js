// AshrayAI shared service-area and demo GPS configuration.
// For a video run, set NEXT_PUBLIC_DEMO_FIXED_GPS_ENABLED=true in frontend/.env.local.
// Disable the flag for production so browsers use the real device location.
export const DEMO_FIXED_GPS_ENABLED = process.env.NEXT_PUBLIC_DEMO_FIXED_GPS_ENABLED === "true";
export const DEMO_FIXED_LOCATION = {
  label: process.env.NEXT_PUBLIC_DEMO_FIXED_GPS_LABEL || "AIIMS Aurobindo Marg, New Delhi (demo location)",
  city: "New Delhi",
  latitude: Number(process.env.NEXT_PUBLIC_DEMO_FIXED_GPS_LAT || 28.5725),
  longitude: Number(process.env.NEXT_PUBLIC_DEMO_FIXED_GPS_LON || 77.2165),
  accuracy: 75,
  source: "DEMO_FIXED_GPS",
};

export const ASHRAY_SERVICE_AREA = {
  ...DEMO_FIXED_LOCATION,
  label: DEMO_FIXED_GPS_ENABLED ? DEMO_FIXED_LOCATION.label : "Safdarjung Enclave, New Delhi",
  latitude: DEMO_FIXED_GPS_ENABLED ? DEMO_FIXED_LOCATION.latitude : 28.5674,
  longitude: DEMO_FIXED_GPS_ENABLED ? DEMO_FIXED_LOCATION.longitude : 77.2061,
};
export const ASHRAY_MAP_CENTER = [ASHRAY_SERVICE_AREA.latitude, ASHRAY_SERVICE_AREA.longitude];

/** One location source for all browser GPS flows. Demo mode never asks for device GPS. */
export function getAshrayLocation(options = {}) {
  if (DEMO_FIXED_GPS_ENABLED) return Promise.resolve({ ...DEMO_FIXED_LOCATION });
  if (typeof navigator === "undefined" || !navigator.geolocation) {
    return Promise.reject(new Error("Location is not available on this device"));
  }
  return new Promise((resolve, reject) => navigator.geolocation.getCurrentPosition(
    (position) => resolve({
      latitude: position.coords.latitude,
      longitude: position.coords.longitude,
      accuracy: Number.isFinite(position.coords.accuracy) ? position.coords.accuracy : null,
      source: "DEVICE_GPS",
    }),
    () => reject(new Error("Enable location access to use nearby services")),
    { enableHighAccuracy: true, timeout: options.timeout || 12000, maximumAge: options.maximumAge ?? 15000 },
  ));
}
