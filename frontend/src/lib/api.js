import { getApiAuthHeaders } from "@/lib/auth";

const API = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

/**
 * @typedef {Object} AmenityPulsePayload
 * @property {boolean=} toilet_working
 * @property {boolean=} drinking_water
 * @property {boolean=} blankets_available
 * @property {boolean=} bathing_facility
 * @property {boolean=} accessibility_friendly
 * @property {"HOT_MEAL_TODAY"|"DRY_RATION"|"NONE"=} food_status
 * @property {string=} food_note
 * @property {"CLEAN_BEDDING"|"NEEDS_CLEANING"|"ILLNESS_RISK"=} health_hygiene_status
 * @property {string=} note
 */

/**
 * @typedef {Object} MarketplaceRequest
 * @property {string} request_id
 * @property {string|null} [shelter_id]
 * @property {string} shelter_name
 * @property {string} title
 * @property {"BLANKETS"|"FOOD"|"MEDICINE"|"HYGIENE_KITS"|"CLOTHING"|"OTHER"} item_category
 * @property {number} quantity
 * @property {string} description
 * @property {"LOW"|"MEDIUM"|"HIGH"} urgency
 * @property {"OPEN"|"RESOLVED"} status
 * @property {string} requester_name
 * @property {string} requester_email
 * @property {boolean} requester_email_verified
 * @property {string} requester_phone
 * @property {string} requester_sub
 * @property {"volunteer"|"admin"} requester_role
 * @property {string} created_at
 * @property {string} updated_at
 * @property {string=} resolved_at
 * @property {string=} resolved_by_sub
 */

/**
 * @typedef {Object} MarketplaceCreatePayload
 * @property {string=} shelter_id
 * @property {string} shelter_name
 * @property {string} title
 * @property {MarketplaceRequest["item_category"]} item_category
 * @property {number} quantity
 * @property {string=} description
 * @property {MarketplaceRequest["urgency"]} urgency
 * @property {string} requester_phone
 */

/**
 * @typedef {Object} WeatherAlertPayload
 * @property {"COLD_WAVE_ALERT"|"COLD_WATCH"|"NORMAL"|"UNKNOWN"} alert_level
 * @property {number|null} minimum_temperature_c
 * @property {Array<{date:string, minimum_temperature_c:number}>} forecast_days
 * @property {boolean} stale
 * @property {boolean} cache_hit
 */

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
// The backend obtains the user identity from the verified Cognito token (or local preview header).
export const getRequests = () => request("/api/requests");
export const getAdminRequests = () => request("/api/admin/requests");
export const getVolunteerRequests = (latitude, longitude) => {
  const hasCoordinates = latitude !== null && latitude !== undefined
    && longitude !== null && longitude !== undefined
    && Number.isFinite(Number(latitude)) && Number.isFinite(Number(longitude));
  const query = hasCoordinates
    ? `?latitude=${encodeURIComponent(latitude)}&longitude=${encodeURIComponent(longitude)}`
    : "";
  return request(`/api/volunteer/requests${query}`);
};
export const claimVolunteerIncident = (incidentId) =>
  request(`/api/volunteer/incidents/${encodeURIComponent(incidentId)}/claim`, { method: "POST" });
export const updateVolunteerIncidentAction = (incidentId, status, location = {}) =>
  request(`/api/volunteer/incidents/${encodeURIComponent(incidentId)}/action`, { method: "POST", body: JSON.stringify({ status, ...location }) });
export const volunteerConfirmCheckIn = (reservationId) =>
  request(`/api/volunteer/reservations/${encodeURIComponent(reservationId)}/check-in`, { method: "POST" });
export const adminCompleteIncident = (incidentId) =>
  request(`/api/admin/incidents/${encodeURIComponent(incidentId)}/complete`, { method: "POST" });
export const createIncident = (payload) => request("/api/incidents", { method: "POST", body: JSON.stringify(payload) });
export const getIncidentProgress = (incidentId) => request(`/api/incidents/${encodeURIComponent(incidentId)}/progress`);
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


// Operator telemetry and shelter gate register
/** @param {string} shelterId @param {AmenityPulsePayload} payload */
export const updateShelterAmenities = (shelterId, payload) =>
  request(`/api/shelters/${encodeURIComponent(shelterId)}/amenities`, { method: "POST", body: JSON.stringify(payload) });
export const registerWalkInEntry = (shelterId, payload) =>
  request(`/api/shelters/${encodeURIComponent(shelterId)}/register-entry`, { method: "POST", body: JSON.stringify(payload) });
export const getShelterStays = (shelterId, status = "CHECKED_IN") =>
  request(`/api/shelters/${encodeURIComponent(shelterId)}/stays?status=${encodeURIComponent(status)}`);
export const checkoutShelterStay = (shelterId, stayId, payload = {}) =>
  request(`/api/shelters/${encodeURIComponent(shelterId)}/stays/${encodeURIComponent(stayId)}/check-out`, { method: "POST", body: JSON.stringify(payload) });
export const releaseVolunteerHold = (reservationId, reason) =>
  request(`/api/volunteer/reservations/${encodeURIComponent(reservationId)}/not-found`, { method: "POST", body: JSON.stringify({ reason }) });
export const getAdminAmenityIssues = (status = "OPEN") =>
  request(`/api/admin/amenity-issues?status=${encodeURIComponent(status)}`);
export const updateAdminAmenityIssue = (issueId, payload) =>
  request(`/api/admin/amenity-issues/${encodeURIComponent(issueId)}`, { method: "PATCH", body: JSON.stringify(payload) });
export const updateShelterVerification = (shelterId, payload) =>
  request(`/api/admin/shelters/${encodeURIComponent(shelterId)}/verification`, { method: "PATCH", body: JSON.stringify(payload) });
export const getAdminAuditLogs = (limit = 100) => request(`/api/admin/audit-logs?limit=${encodeURIComponent(limit)}`);
export const getShelterTimeline = (shelterId, limit = 80) => request(`/api/shelters/${encodeURIComponent(shelterId)}/timeline?limit=${encodeURIComponent(limit)}`);
export const getIncidentTimeline = (incidentId, limit = 80) => request(`/api/incidents/${encodeURIComponent(incidentId)}/timeline?limit=${encodeURIComponent(limit)}`);

export const checkoutReservation = (reservationId) => request(`/api/reservations/${encodeURIComponent(reservationId)}/check-out`, { method: "POST", body: JSON.stringify({}) });

// Cached 5-day Open-Meteo cold-wave outlook (no API key required).
/** @returns {Promise<WeatherAlertPayload>} */
export const getColdWaveAlert = () => request("/api/alerts/weather");


// Admin shelter roster and CSV export.
export const getAdminShelterStays = (shelterId, status = "ALL") =>
  request(`/api/admin/shelters/${encodeURIComponent(shelterId)}/stays?status=${encodeURIComponent(status)}`);
export async function downloadAdminShelterStaysCsv(shelterId, fromDate = "", toDate = "") {
  const params = new URLSearchParams();
  if (fromDate) params.set("from_date", fromDate);
  if (toDate) params.set("to_date", toDate);
  const authHeaders = await getApiAuthHeaders();
  const response = await fetch(`${API}/api/admin/shelters/${encodeURIComponent(shelterId)}/stays/export?${params.toString()}`, { headers: authHeaders, cache: "no-store" });
  if (!response.ok) { let message = "CSV export failed"; try { const body = await response.json(); message = body.detail || message; } catch {} throw new Error(message); }
  const blob = await response.blob();
  const disposition = response.headers.get("content-disposition") || "";
  const filename = disposition.match(/filename=\"?([^\";]+)\"?/i)?.[1] || `ashray-${shelterId}-stays.csv`;
  const url = URL.createObjectURL(blob); const anchor = document.createElement("a"); anchor.href = url; anchor.download = filename; document.body.appendChild(anchor); anchor.click(); anchor.remove(); URL.revokeObjectURL(url);
}

// Donation and supply request marketplace.
export const getMarketplaceRequests = (params = {}) => { const query = new URLSearchParams(); Object.entries(params).forEach(([k,v]) => { if (v !== undefined && v !== null && v !== "") query.set(k, v); }); return request(`/api/marketplace?${query.toString()}`); };
/** @param {MarketplaceCreatePayload} payload @returns {Promise<MarketplaceRequest>} */
export const createMarketplaceRequest = (payload) => request("/api/marketplace", { method: "POST", body: JSON.stringify(payload) });
export const resolveMarketplaceRequest = (requestId) => request(`/api/marketplace/${encodeURIComponent(requestId)}/resolve`, { method: "POST" });

export const getMyVolunteerStays = () => request("/api/volunteer/stays");
export const updateShelterContact = (shelterId, payload) => request(`/api/shelters/${encodeURIComponent(shelterId)}/contact`, { method: "PATCH", body: JSON.stringify(payload) });
export const raiseOverflowSOS = (payload) => request("/api/volunteer/overflow-sos", { method: "POST", body: JSON.stringify(payload) });
export const acceptOverflowTransfer = (incidentId, destinationShelterId) => request(`/api/volunteer/overflow-sos/${encodeURIComponent(incidentId)}/accept`, { method: "POST", body: JSON.stringify({ destination_shelter_id: destinationShelterId }) });
export const getOverflowSOS = (latitude, longitude) => request(`/api/volunteer/overflow-sos${latitude == null || longitude == null ? "" : `?latitude=${encodeURIComponent(latitude)}&longitude=${encodeURIComponent(longitude)}`}`);
