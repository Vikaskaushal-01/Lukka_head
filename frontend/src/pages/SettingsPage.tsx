import { useQueryClient } from "@tanstack/react-query";
import { type FormEvent, type ReactNode, useState } from "react";
import { Link } from "react-router-dom";
import { ConnectionsBar } from "@/components/ConnectionsBar";
import { ErrorText, Spinner } from "@/components/ui";
import { useConnections } from "@/hooks/integrations";
import { api, setSession } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { desktopEnabled, setDesktopEnabled } from "@/lib/desktop";

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="border-t border-line py-6">
      <h2 className="mb-3 font-semibold">{title}</h2>
      {children}
    </section>
  );
}

export function SettingsPage() {
  const user = useAuth((s) => s.user);
  const { data: connections, error } = useConnections();
  return (
    <div className="flex-1 overflow-y-auto bg-surface">
      <div className="mx-auto max-w-2xl px-6 py-8">
        <h1 className="mb-6 text-xl font-bold">Settings</h1>
        <Section title="Profile">
          <p className="text-sm text-muted">Signed in as {user?.email}. <Link className="text-accent hover:underline" to={`/u/${user?.username}`}>View and edit your profile</Link></p>
          {user && !user.email_verified && <ConfirmEmail />}
        </Section>
        <Section title="Connected accounts">
          {connections ? <ConnectionsBar connections={connections} /> : error ? <ErrorText error={error} /> : <Spinner />}
        </Section>
        <Section title="Desktop notifications"><DesktopNotifications /></Section>
        <Section title="Password"><PasswordForm /></Section>
        <Section title="Devices"><SignOutEverywhere /></Section>
        <Section title="Delete account"><DeleteAccount /></Section>
      </div>
    </div>
  );
}

function PasswordForm() {
  const changePassword = useAuth((s) => s.changePassword);
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [done, setDone] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setDone(false);
    try {
      await changePassword(current, next);
      setCurrent("");
      setNext("");
      setDone(true);
    } catch (err) {
      setError(err);
    }
  }

  return (
    <form onSubmit={submit} className="max-w-sm space-y-4">
      <div><label className="label" htmlFor="pw-now">Current password</label><input id="pw-now" type="password" autoComplete="current-password" className="input" required value={current} onChange={(e) => setCurrent(e.target.value)} /></div>
      <div><label className="label" htmlFor="pw-new">New password</label><input id="pw-new" type="password" autoComplete="new-password" className="input" required minLength={8} maxLength={128} value={next} onChange={(e) => setNext(e.target.value)} /></div>
      <ErrorText error={error} />
      {done && <p role="status" className="text-sm text-ok">Password changed. Your other devices were signed out.</p>}
      <button className="btn-primary">Change password</button>
    </form>
  );
}

function SignOutEverywhere() {
  const [error, setError] = useState<unknown>(null);
  async function run() {
    try {
      await api("/auth/logout-all", { method: "POST" });
      setSession(null);
    } catch (err) {
      setError(err);
    }
  }
  return (
    <>
      <p className="mb-3 text-sm text-muted">Signs you out here and on every other device, within 15 minutes.</p>
      <button className="btn-ghost border border-line" onClick={run}>Sign out everywhere</button>
      <ErrorText error={error} />
    </>
  );
}

function DeleteAccount() {
  const deleteAccount = useAuth((s) => s.deleteAccount);
  const qc = useQueryClient();
  const [password, setPassword] = useState("");
  const [error, setError] = useState<unknown>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await deleteAccount(password);
      qc.clear();
    } catch (err) {
      setError(err);
    }
  }

  return (
    <form onSubmit={submit} className="max-w-sm space-y-3">
      <p className="text-sm text-muted">
        This erases your profile, connected accounts and memberships, and can't be undone. Messages and issues you wrote stay, shown as "Deleted user". Messages already in Discord stay there too.
      </p>
      <div><label className="label" htmlFor="del-pw">Password</label><input id="del-pw" type="password" autoComplete="current-password" className="input" required value={password} onChange={(e) => setPassword(e.target.value)} /></div>
      <ErrorText error={error} />
      <button className="btn-danger" disabled={!password}>Delete my account</button>
    </form>
  );
}

function ConfirmEmail() {
  const [error, setError] = useState<unknown>(null);
  const [sent, setSent] = useState(false);
  async function send() {
    setError(null);
    try {
      await api("/auth/verify/resend", { method: "POST" });
      setSent(true);
    } catch (err) {
      setError(err);
    }
  }
  return (
    <div className="mt-3 text-sm">
      <p className="mb-2 text-muted">Your email isn't confirmed yet. Confirm it so you can get back in if you forget your password.</p>
      {sent ? <p role="status" className="text-ok">Sent. Open the link in the email.</p> : <button className="btn-ghost border border-line" onClick={send}>Send confirmation email</button>}
      <ErrorText error={error} />
    </div>
  );
}

function DesktopNotifications() {
  const [on, setOn] = useState(desktopEnabled());
  const [note, setNote] = useState("");
  async function toggle() {
    const next = await setDesktopEnabled(!on);
    setOn(next);
    setNote(!on && !next ? "Your browser is blocking notifications for this site. Allow them in its settings first." : "");
  }
  return (
    <>
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={on} onChange={() => void toggle()} /> Show mentions, replies and direct messages while DevNex is in the background</label>
      {note && <p className="mt-2 text-sm text-muted">{note}</p>}
    </>
  );
}
