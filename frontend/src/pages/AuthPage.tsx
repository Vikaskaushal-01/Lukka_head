import { type FormEvent, useState } from "react";
import { Link, Navigate, useLocation } from "react-router-dom";
import { ErrorText } from "@/components/ui";
import { useAuth } from "@/lib/auth";

export function AuthPage({ mode }: { mode: "login" | "register" }) {
  const { user, login, register } = useAuth();
  const location = useLocation();
  const [form, setForm] = useState({ login: "", username: "", email: "", password: "" });
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  if (user) return <Navigate to={(location.state as { from?: string } | null)?.from ?? "/"} replace />;

  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) => setForm({ ...form, [k]: e.target.value });

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (mode === "login") await login(form.login, form.password);
      else await register({ username: form.username, email: form.email, password: form.password });
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex min-h-full items-center justify-center bg-[radial-gradient(ellipse_at_top,_#1e1b4b_0%,_#0b0d12_60%)] p-4">
      <div className="w-full max-w-sm">
        <div className="mb-8 text-center">
          <div className="mx-auto mb-4 flex h-12 w-12 items-center justify-center rounded-xl bg-accent font-mono text-lg font-bold">&lt;/&gt;</div>
          <h1 className="text-2xl font-bold">{mode === "login" ? "Welcome back" : "Join DevNex"}</h1>
          <p className="mt-1 text-sm text-muted">Where developers connect, collaborate and build together.</p>
        </div>
        <form onSubmit={submit} className="card space-y-4 p-6">
          {mode === "login" ? (
            <div>
              <label className="label" htmlFor="login">Username or email</label>
              <input id="login" className="input" autoComplete="username" required value={form.login} onChange={set("login")} />
            </div>
          ) : (
            <>
              <div>
                <label className="label" htmlFor="username">Username</label>
                <input id="username" className="input" autoComplete="username" required pattern="[A-Za-z0-9_]{3,32}" title="3-32 letters, numbers or underscores" value={form.username} onChange={set("username")} />
              </div>
              <div>
                <label className="label" htmlFor="email">Email</label>
                <input id="email" type="email" className="input" autoComplete="email" required value={form.email} onChange={set("email")} />
              </div>
            </>
          )}
          <div>
            <label className="label" htmlFor="password">Password</label>
            <input id="password" type="password" className="input" required minLength={mode === "register" ? 8 : 1} autoComplete={mode === "login" ? "current-password" : "new-password"} value={form.password} onChange={set("password")} />
          </div>
          {mode === "login" && <Link to="/forgot" className="block text-sm text-accent hover:underline">Forgot your password?</Link>}
          <ErrorText error={error} />
          <button className="btn-primary w-full" disabled={busy}>
            {busy ? "Please wait…" : mode === "login" ? "Log in" : "Create account"}
          </button>
        </form>
        <p className="mt-4 text-center text-sm text-muted">
          {mode === "login" ? (
            <>New here? <Link to="/register" state={location.state} className="text-accent hover:underline">Create an account</Link></>
          ) : (
            <>Already have an account? <Link to="/login" state={location.state} className="text-accent hover:underline">Log in</Link></>
          )}
        </p>
      </div>
    </div>
  );
}
