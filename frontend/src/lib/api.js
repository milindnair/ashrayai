import { getApiAuthHeaders } from "@/lib/auth";

const API = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

async function request(path, options = {}) {
  const isForm = typeof FormData !== "undefined" && options.body instanceof FormData;
  const authHeaders = await getApiAuthHeaders();
  const headers = {
    ...(isForm ? {} : { "Content-Type": "application/json" }),
    ...authHeaders,
    ...(options.headers || {}),
  };
  const response = await fetch(`${API}${path}`, { ...options, headers, cache: "no-store" });
  const contentType = response.headers.get("content-type") || "";
  const data = contentType.includes("application/json") ? await response.json() : await response.text();
  if (!response.ok) {
    const message = typeof data === "object" ? data.detail || data.message || "Request failed" : data;
    throw new Error(message);
  }
  return data;
}

export const getHealth = () => request("/api/health");
export const getShelters = () => request("/api/shelters");
export const getShelter = (id) => request(`/api/shelters/${encodeURIComponent(id)}`);
// The backend obtains the user identity from the verified Cognito token (or local demo header).
export const getRequests = () => request("/api/requests");
export const getAdminRequests = () => request("/api/admin/requests");
export const createIncident = (payload) => request("/api/incidents", { method: "POST", body: JSON.stringify(payload) });
export const createReservation = (payload) => request("/api/reservations", { method: "POST", body: JSON.stringify(payload) });
export const cancelReservation = (id) => request(`/api/reservations/${encodeURIComponent(id)}`, { method: "DELETE" });
export const reportArrival = (id, location = {}) => request(`/api/reservations/${encodeURIComponent(id)}/arrive`, { method: "POST", body: JSON.stringify(location) });
export const adminConfirmCheckIn = (id) => request(`/api/admin/reservations/${encodeURIComponent(id)}/check-in`, { method: "POST" });
export const adminUpdateIncidentStatus = (id, status) => request(`/api/admin/incidents/${encodeURIComponent(id)}/status`, { method: "PATCH", body: JSON.stringify({ status }) });
export const getMyProfile = () => request("/api/profile/me");
export const updateMyProfile = (payload) => request("/api/profile/me", { method: "PATCH", body: JSON.stringify(payload) });

export async function uploadPhoto(file) {
  const body = new FormData();
  body.append("file", file);
  return request("/api/uploads/photo", { method: "POST", body });
}

export async function startTranscription(blob, languageCode = "auto", location = null, locationLabel = "") {
  const body = new FormData();
  body.append("file", blob, `voice-note.${blob.type.includes("wav") ? "wav" : blob.type.includes("mp4") ? "mp4" : "webm"}`);
  body.append("language_code", languageCode || "auto");
  if (location?.latitude != null) body.append("latitude", String(location.latitude));
  if (location?.longitude != null) body.append("longitude", String(location.longitude));
  if (locationLabel) body.append("location_label", locationLabel);
  return request("/api/transcriptions", { method: "POST", body });
}

export const getWeather = (latitude, longitude) =>
  request(`/api/weather?lat=${encodeURIComponent(latitude)}&lon=${encodeURIComponent(longitude)}`);
export const getTranscription = (jobId) => request(`/api/transcriptions/${encodeURIComponent(jobId)}`);
export { API };
