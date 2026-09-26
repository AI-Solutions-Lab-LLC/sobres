// Managed sign-in (ADR 0001): Google, or an emailed sign-in link. The Firebase
// SDK is loaded on demand — only a server whose /api/v1/health names the
// firebase backend ever fetches this chunk — and the ID token it yields is
// exchanged once for the server's own httpOnly session cookie. The browser key
// below is public configuration handed out by the server; it is not a secret.

export interface FirebaseWebConfig {
  api_key: string;
  auth_domain: string;
  project_id: string;
}

const EMAIL_KEY = "sobres.signin.email";

async function load(config: FirebaseWebConfig) {
  const [{ initializeApp, getApps }, auth] = await Promise.all([import("firebase/app"), import("firebase/auth")]);
  const app =
    getApps()[0] ??
    initializeApp({ apiKey: config.api_key, authDomain: config.auth_domain, projectId: config.project_id });
  return { auth, instance: auth.getAuth(app) };
}

/** Sign in with a Google account; resolves with a fresh ID token for the server. */
export async function signInWithGoogle(config: FirebaseWebConfig): Promise<string> {
  const { auth, instance } = await load(config);
  const result = await auth.signInWithPopup(instance, new auth.GoogleAuthProvider());
  const token = await result.user.getIdToken(true);
  await auth.signOut(instance); // the server cookie is the only session from here on
  return token;
}

/** Ask Firebase to email a sign-in link; the address stays in this browser, never in the URL. */
export async function sendEmailLink(config: FirebaseWebConfig, email: string): Promise<void> {
  const { auth, instance } = await load(config);
  await auth.sendSignInLinkToEmail(instance, email, { url: `${window.location.origin}/`, handleCodeInApp: true });
  try {
    window.localStorage.setItem(EMAIL_KEY, email);
  } catch {
    /* private mode: the user re-enters the address when the link opens */
  }
}

/** True when the current URL is an emailed sign-in link. */
export async function isEmailLink(config: FirebaseWebConfig): Promise<boolean> {
  const { auth, instance } = await load(config);
  return auth.isSignInWithEmailLink(instance, window.location.href);
}

/** The address the link was sent to, if this browser requested it. */
export function rememberedEmail(): string | null {
  try {
    return window.localStorage.getItem(EMAIL_KEY);
  } catch {
    return null;
  }
}

/** Complete an emailed sign-in link; resolves with a fresh ID token for the server. */
export async function completeEmailLink(config: FirebaseWebConfig, email: string): Promise<string> {
  const { auth, instance } = await load(config);
  const result = await auth.signInWithEmailLink(instance, email, window.location.href);
  try {
    window.localStorage.removeItem(EMAIL_KEY);
  } catch {
    /* nothing stored */
  }
  const token = await result.user.getIdToken(true);
  await auth.signOut(instance);
  // Drop the one-time code from the address bar so a reload does not replay it.
  window.history.replaceState(null, "", window.location.pathname);
  return token;
}
