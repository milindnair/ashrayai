import { Amplify } from "aws-amplify";
import { fetchAuthSession, getCurrentUser, signInWithRedirect, signOut as amplifySignOut } from "aws-amplify/auth";

// Keep direct process.env references so Next.js inlines public variables into the client bundle.
const COGNITO_USER_POOL_ID = process.env.NEXT_PUBLIC_COGNITO_USER_POOL_ID || "";
const COGNITO_USER_POOL_CLIENT_ID = process.env.NEXT_PUBLIC_COGNITO_USER_POOL_CLIENT_ID || "";
const COGNITO_DOMAIN = process.env.NEXT_PUBLIC_COGNITO_DOMAIN || "";
export const isCognitoConfigured = Boolean(COGNITO_USER_POOL_ID && COGNITO_USER_POOL_CLIENT_ID && COGNITO_DOMAIN);
export const isLocalPreviewAuthEnabled = process.env.NEXT_PUBLIC_LOCAL_PREVIEW_AUTH === "true";
let configured = false;

export function configureCognito() {
  if (configured || !isCognitoConfigured) return;
  const signIn = process.env.NEXT_PUBLIC_COGNITO_REDIRECT_SIGN_IN || `${window.location.origin}/auth/callback`;
  const signOut = process.env.NEXT_PUBLIC_COGNITO_REDIRECT_SIGN_OUT || `${window.location.origin}/`;
  const domain = COGNITO_DOMAIN.replace(/^https?:\/\//, "").replace(/\/$/, "");
  Amplify.configure({
    Auth: {
      Cognito: {
        userPoolId: COGNITO_USER_POOL_ID,
        userPoolClientId: COGNITO_USER_POOL_CLIENT_ID,
        loginWith: {
          oauth: {
            domain,
            scopes: ["openid", "email", "profile"],
            redirectSignIn: [signIn],
            redirectSignOut: [signOut],
            responseType: "code",
          },
        },
      },
    },
  });
  configured = true;
}

export function getRoleFromGroups(groups = []) {
  const normalized = groups.map((group) => String(group).toLowerCase());
  if (normalized.some((group) => ["admin", "admins", "ashray-admins"].includes(group))) return "admin";
  if (normalized.some((group) => ["volunteer", "volunteers", "ashray-volunteers"].includes(group))) return "volunteer";
  return "citizen";
}

export function getSession() {
  if (typeof window === "undefined") return null;
  try { return JSON.parse(localStorage.getItem("ashray_session") || "null"); }
  catch { return null; }
}

export function saveSession(user) {
  if (typeof window !== "undefined") localStorage.setItem("ashray_session", JSON.stringify(user));
}

export function clearSession() {
  if (typeof window !== "undefined") localStorage.removeItem("ashray_session");
}

export async function beginCognitoSignIn() {
  configureCognito();
  if (!isCognitoConfigured) throw new Error("Cognito is not configured. Add the NEXT_PUBLIC_COGNITO_* values to frontend/.env.local.");
  await signInWithRedirect();
}

export async function endUserSession() {
  try {
    if (isCognitoConfigured) {
      configureCognito();
      const redirectUrl = process.env.NEXT_PUBLIC_COGNITO_REDIRECT_SIGN_OUT || `${window.location.origin}/`;
      await amplifySignOut({ oauth: { redirectUrl } });
    }
  } finally {
    clearSession();
  }
}

export async function getAccessToken() {
  if (!isCognitoConfigured) return null;
  configureCognito();
  try {
    const session = await fetchAuthSession();
    return session.tokens?.accessToken?.toString() || null;
  } catch {
    return null;
  }
}

export async function getIdTokenClaims() {
  if (!isCognitoConfigured) return null;
  configureCognito();
  try {
    const [current, session] = await Promise.all([getCurrentUser(), fetchAuthSession()]);
    const claims = session.tokens?.idToken?.payload || {};
    const groups = claims["cognito:groups"] || session.tokens?.accessToken?.payload?.["cognito:groups"] || [];
    return {
      user_id: claims.sub || current.userId,
      username: current.username,
      name: claims.name || claims.preferred_username || claims.email || current.username,
      email: claims.email || "",
      role: getRoleFromGroups(groups),
      groups,
      is_preview: false,
    };
  } catch {
    return null;
  }
}

export async function getApiAuthHeaders() {
  if (isCognitoConfigured) {
    const token = await getAccessToken();
    if (token) return { Authorization: `Bearer ${token}` };
  }
  if (isLocalPreviewAuthEnabled) {
    const previewUser = getSession();
    if (previewUser?.is_preview && previewUser.user_id && previewUser.role) {
      return {
        "X-Preview-User-Id": previewUser.user_id,
        "X-Preview-User-Name": previewUser.name || "Preview account",
        "X-Preview-Role": previewUser.role,
      };
    }
  }
  return {};
}
