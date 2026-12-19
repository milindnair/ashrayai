export function getSession() {
  if (typeof window === "undefined") return null;
  try { return JSON.parse(localStorage.getItem("ashray_session") || "null"); }
  catch { return null; }
}

export function saveSession(user) {
  localStorage.setItem("ashray_session", JSON.stringify(user));
}

export function clearSession() {
  localStorage.removeItem("ashray_session");
}
