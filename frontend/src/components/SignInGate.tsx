import { useEffect, useState, type FormEvent } from "react";
import { api, setCsrfToken } from "@/api/client";
import { Button } from "./ui/button";
import type { FirebaseWebConfig } from "@/auth/firebase";

interface SessionView {
  ok: boolean;
  email: string;
  role: "owner" | "viewer";
  csrf: string;
}

/**
 * Managed sign-in for the hosted profile: "Continue with Google" or an emailed
 * link. The identity token never persists in the browser; it is exchanged once
 * for the server's httpOnly session cookie, and only allowlisted addresses get one.
 */
export function SignInGate({ config, onDone }: { config: FirebaseWebConfig; onDone: () => void }) {
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [needsEmail, setNeedsEmail] = useState(false);

  const exchange = async (idToken: string) => {
    const session = await api.post<SessionView>("/api/v1/auth/session", { id_token: idToken });
    setCsrfToken(session.csrf);
    onDone();
  };

  const fail = (e: unknown) => {
    const hint = (e as { body?: { hint?: string } }).body?.hint;
    setError(hint ?? "sign-in did not complete; try again");
    setBusy(null);
  };

  // An emailed link opens here: finish it with the address this browser remembers,
  // or ask for it again (a different device never gets the address from the URL).
  useEffect(() => {
    let cancelled = false;
    (async () => {
      const fb = await import("@/auth/firebase");
      if (cancelled || !(await fb.isEmailLink(config))) return;
      const remembered = fb.rememberedEmail();
      if (!remembered) return setNeedsEmail(true);
      setBusy("finishing your sign-in link…");
      try {
        await exchange(await fb.completeEmailLink(config, remembered));
      } catch (e) {
        fail(e);
      }
    })();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const google = async () => {
    setError(null);
    setBusy("opening Google sign-in…");
    try {
      const fb = await import("@/auth/firebase");
      await exchange(await fb.signInWithGoogle(config));
    } catch (e) {
      fail(e);
    }
  };

  const emailLink = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    const fb = await import("@/auth/firebase");
    try {
      if (needsEmail) {
        setBusy("finishing your sign-in link…");
        await exchange(await fb.completeEmailLink(config, email));
        return;
      }
      setBusy("sending the link…");
      await fb.sendEmailLink(config, email);
      setNotice("Check your inbox: the link signs you in on this browser. It expires soon and works once.");
      setBusy(null);
    } catch (err) {
      fail(err);
    }
  };

  return (
    <div className="mx-auto mt-24 max-w-md rounded-lg border border-border bg-bg-elev p-6">
      <h1 className="mb-2 text-lg font-semibold">Sign in</h1>
      <p className="mb-4 text-sm text-fg-muted">
        This is a private research workspace. Only allowlisted accounts get in; the session is an httpOnly cookie and
        nothing about you is stored in the address bar.
      </p>
      <Button type="button" onClick={google} disabled={busy !== null} className="mb-4 w-full justify-center">
        Continue with Google
      </Button>
      <form onSubmit={emailLink}>
        <label className="mb-1 block text-sm text-fg-muted" htmlFor="signin-email">
          {needsEmail ? "Confirm the address the link was sent to" : "Or email me a sign-in link"}
        </label>
        <input
          id="signin-email"
          type="email"
          autoComplete="email"
          required
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          className="mb-3 w-full rounded border border-border bg-bg px-2 py-1.5"
        />
        <Button type="submit" variant="ghost" disabled={busy !== null}>
          {needsEmail ? "Finish signing in" : "Send link"}
        </Button>
      </form>
      {busy && <p className="mt-3 text-sm text-fg-muted">{busy}</p>}
      {notice && <p className="mt-3 text-sm text-fg-muted">{notice}</p>}
      {error && <p className="mt-3 text-sm text-fail">{error}</p>}
    </div>
  );
}
