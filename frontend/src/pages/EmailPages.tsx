import { type FormEvent, type ReactNode, useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ErrorText, Spinner } from "@/components/ui";
import { api, setSession } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { AuthOut, UserMe } from "@/lib/types";

function Card({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="flex min-h-full items-center justify-center p-4">
      <div className="card w-full max-w-sm space-y-4 p-6">
        <h1 className="text-xl font-bold">{title}</h1>
        {children}
        <Link to="/" className="block text-sm text-accent hover:underline">Back to DevNex</Link>
      </div>
    </div>
  );
}

/** The secret from an emailed link. Taken out of the address bar straight away. */
function useLinkToken(): string {
  const [token] = useState(() => window.location.hash.slice(1));
  useEffect(() => window.history.replaceState(window.history.state, "", window.location.pathname), []);
  return token;
}

export function ForgotPage() {
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await api("/auth/forgot", { method: "POST", body: { email } });
      setSent(true);
    } catch (err) {
      setError(err);
    }
  }

  return (
    <Card title="Reset your password">
      {sent ? (
        <p role="status" className="text-sm text-muted">If {email} has an account, a link to choose a new password is on its way. It works for 30 minutes.</p>
      ) : (
        <form onSubmit={submit} className="space-y-4">
          <div><label className="label" htmlFor="f-email">Email</label><input id="f-email" type="email" autoComplete="email" className="input" required value={email} onChange={(e) => setEmail(e.target.value)} /></div>
          <ErrorText error={error} />
          <button className="btn-primary w-full">Send reset link</button>
        </form>
      )}
    </Card>
  );
}

export function ResetPage() {
  const token = useLinkToken();
  const navigate = useNavigate();
  const [password, setPassword] = useState("");
  const [error, setError] = useState<unknown>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      setSession(await api<AuthOut>("/auth/reset", { method: "POST", body: { token, password } }));
      navigate("/", { replace: true });
    } catch (err) {
      setError(err);
    }
  }

  return (
    <Card title="Choose a new password">
      <form onSubmit={submit} className="space-y-4">
        <div><label className="label" htmlFor="r-pw">New password</label><input id="r-pw" type="password" autoComplete="new-password" className="input" required minLength={8} maxLength={128} value={password} onChange={(e) => setPassword(e.target.value)} /></div>
        <ErrorText error={error} />
        {error != null && <Link to="/forgot" className="block text-sm text-accent hover:underline">Get a new link</Link>}
        <button className="btn-primary w-full">Save and sign in</button>
      </form>
    </Card>
  );
}

export function VerifyPage() {
  const token = useLinkToken();
  const [state, setState] = useState<"busy" | "done" | unknown>("busy");
  const started = useRef(false);

  useEffect(() => {
    if (started.current) return;
    started.current = true;
    api("/auth/verify", { method: "POST", body: { token } }).then(async () => {
      setState("done");
      if (useAuth.getState().user) useAuth.getState().setUser(await api<UserMe>("/users/me"));
    }).catch(setState);
  }, [token]);

  return (
    <Card title="Confirm your email">
      {state === "busy" ? <Spinner /> : state === "done" ? <p role="status" className="text-sm text-ok">Your email is confirmed.</p> : <ErrorText error={state} />}
    </Card>
  );
}
