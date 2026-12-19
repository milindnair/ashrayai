const API = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

async function request(path, options = {}) {
  const headers = { ...(options.body instanceof FormData ? {} : { "Content-Type": "application/json" }), ...(options.headers || {}) };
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
export const getRequests = (userId) => request(`/api/requests?user_id=${encodeURIComponent(userId)}`);
export const createIncident = (payload) => request("/api/incidents", { method: "POST", body: JSON.stringify(payload) });
export const createReservation = (payload) => request("/api/reservations", { method: "POST", body: JSON.stringify(payload) });
export const cancelReservation = (id) => request(`/api/reservations/${encodeURIComponent(id)}`, { method: "DELETE" });

export async function uploadPhoto(file) {
  const body = new FormData();
  body.append("file", file);
  return request("/api/uploads/photo", { method: "POST", body });
}

export async function startTranscription(blob, languageCode = "hi-IN") {
  const body = new FormData();
  body.append("file", blob, `voice-note.${blob.type.includes("wav") ? "wav" : blob.type.includes("mp4") ? "mp4" : "webm"}`);
  body.append("language_code", languageCode);
  return request("/api/transcriptions", { method: "POST", body });
}

export const getTranscription = (jobId) => request(`/api/transcriptions/${encodeURIComponent(jobId)}`);
export { API };
