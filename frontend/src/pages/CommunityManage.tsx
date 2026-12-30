import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Avatar, ConfirmButton, ErrorText, RoleBadge, Spinner } from "@/components/ui";
import { keys } from "@/hooks/queries";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { atLeast, type CommunityDetail, type Invite, type Member, type MemberRole, ROLE_RANK } from "@/lib/types";
import { useCommunityContext } from "./CommunityLayout";

export function CommunityManage() {
  const c = useCommunityContext();
  const me = useAuth((s) => s.user);
  const qc = useQueryClient();
  const navigate = useNavigate();
  const membersKey = ["members", c.slug];
  const members = useQuery({ queryKey: membersKey, queryFn: () => api<Member[]>(`/communities/${c.slug}/members`, { query: { limit: 200 } }) });
  const [error, setError] = useState<unknown>(null);
  const base = `/communities/${c.slug}`;
  const isOwner = c.my_role === "owner";
  const isAdmin = atLeast(c.my_role, "admin");

  async function run(action: () => Promise<unknown>) {
    setError(null);
    try {
      await action();
      await Promise.all([qc.invalidateQueries({ queryKey: membersKey }), qc.invalidateQueries({ queryKey: keys.community(c.slug) })]);
    } catch (err) {
      setError(err);
    }
  }

  /** Leaving and deleting both end with this community gone from view. */
  async function exit(action: () => Promise<unknown>) {
    setError(null);
    try {
      await action();
      navigate("/");
      qc.removeQueries({ queryKey: keys.community(c.slug) });
      await qc.invalidateQueries({ queryKey: keys.myCommunities });
    } catch (err) {
      setError(err);
    }
  }

  return (
    <div className="flex-1 overflow-y-auto">
      <div className="mx-auto max-w-3xl space-y-8 px-6 py-8">
        <h1 className="text-xl font-bold">Members and settings</h1>
        <ErrorText error={error} />
        {atLeast(c.my_role, "moderator") && <Invites slug={c.slug} canRevoke={isAdmin} />}
        {isAdmin && <Details key={c.id} community={c} />}

        <section>
          <h2 className="mb-3 font-semibold">Members</h2>
          {members.error && <ErrorText error={members.error} />}
          {members.isPending && <Spinner />}
          <ul className="card divide-y divide-line empty:hidden">
            {members.data?.map((m) => {
              const below = c.my_role != null && ROLE_RANK[m.role] < ROLE_RANK[c.my_role];
              const roles = (["member", "moderator", "admin"] as MemberRole[]).filter((r) => c.my_role && ROLE_RANK[r] < ROLE_RANK[c.my_role]);
              return (
                <li key={m.user.id} className="flex flex-wrap items-center gap-3 px-4 py-2.5">
                  <Avatar user={m.user} size={32} />
                  <Link to={`/u/${m.user.username}`} className="min-w-0 flex-1 truncate text-sm font-medium hover:underline">{m.user.display_name}</Link>
                  {isAdmin && below ? (
                    <select className="input w-32 py-1.5" aria-label={`Role of ${m.user.display_name}`} value={m.role} onChange={(e) => run(() => api(`${base}/members/${m.user.id}`, { method: "PATCH", body: { role: e.target.value } }))}>
                      {roles.map((r) => <option key={r} value={r}>{r}</option>)}
                    </select>
                  ) : (
                    <RoleBadge role={m.role} />
                  )}
                  {isOwner && m.user.id !== me?.id && (
                    <ConfirmButton confirm="Transfer ownership" onConfirm={() => run(() => api(`${base}/transfer`, { method: "POST", body: { user_id: m.user.id } }))}>Make owner</ConfirmButton>
                  )}
                  {atLeast(c.my_role, "moderator") && below && (
                    <ConfirmButton confirm="Remove member" onConfirm={() => run(() => api(`${base}/members/${m.user.id}`, { method: "DELETE" }))}>Remove</ConfirmButton>
                  )}
                </li>
              );
            })}
          </ul>
        </section>

        <section className="border-t border-line pt-6">
          {isOwner ? (
            <>
              <p className="mb-3 text-sm text-muted">Deleting removes every channel, message, repository link and issue in {c.name}. This can't be undone.</p>
              <ConfirmButton className="btn-danger" confirm={`Delete ${c.name} for good`} onConfirm={() => exit(() => api(base, { method: "DELETE" }))}>Delete community</ConfirmButton>
            </>
          ) : (
            <ConfirmButton className="btn-ghost border border-line" confirm={`Leave ${c.name}`} onConfirm={() => exit(() => api(`${base}/leave`, { method: "POST" }))}>Leave community</ConfirmButton>
          )}
        </section>
      </div>
    </div>
  );
}

function Invites({ slug, canRevoke }: { slug: string; canRevoke: boolean }) {
  const [link, setLink] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState<unknown>(null);

  async function create() {
    setError(null);
    setNote("");
    try {
      const invite = await api<Invite>(`/communities/${slug}/invites`, { method: "POST", body: {} });
      setLink(`${window.location.origin}/invite/${invite.code}`);
    } catch (err) {
      setError(err);
    }
  }

  async function revoke() {
    setError(null);
    try {
      await api(`/communities/${slug}/invites`, { method: "DELETE" });
      setLink("");
      setNote("All invite links are turned off.");
    } catch (err) {
      setError(err);
    }
  }

  return (
    <section>
      <h2 className="mb-1 font-semibold">Invite people</h2>
      <p className="mb-3 text-sm text-muted">Anyone with the link can join for 7 days, even if the community is private.</p>
      {link && (
        <div className="mb-3 flex gap-2">
          <input className="input font-mono" readOnly aria-label="Invite link" value={link} onFocus={(e) => e.target.select()} />
          <button className="btn-primary" onClick={() => navigator.clipboard.writeText(link).then(() => setNote("Link copied."), () => setNote("Couldn't copy. Select the link and copy it yourself."))}>Copy</button>
        </div>
      )}
      <div className="flex flex-wrap gap-2">
        <button className="btn-ghost border border-line" onClick={create}>Create invite link</button>
        {canRevoke && <ConfirmButton confirm="Turn off all links" onConfirm={revoke}>Turn off existing links</ConfirmButton>}
      </div>
      {note && <p role="status" className="mt-2 text-sm text-muted">{note}</p>}
      <ErrorText error={error} />
    </section>
  );
}

function Details({ community: c }: { community: CommunityDetail }) {
  const qc = useQueryClient();
  const [form, setForm] = useState({ name: c.name, description: c.description, is_public: c.is_public });
  const [error, setError] = useState<unknown>(null);
  const [saved, setSaved] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSaved(false);
    try {
      qc.setQueryData(keys.community(c.slug), await api<CommunityDetail>(`/communities/${c.slug}`, { method: "PATCH", body: form }));
      void qc.invalidateQueries({ queryKey: keys.myCommunities });
      setSaved(true);
    } catch (err) {
      setError(err);
    }
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      <h2 className="font-semibold">Details</h2>
      <div><label className="label" htmlFor="c-name">Name</label><input id="c-name" className="input" required minLength={2} maxLength={64} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></div>
      <div><label className="label" htmlFor="c-desc">Description</label><textarea id="c-desc" className="input" rows={3} maxLength={2000} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></div>
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={form.is_public} onChange={(e) => setForm({ ...form, is_public: e.target.checked })} /> Public: anyone can find and join it</label>
      <ErrorText error={error} />
      <div className="flex items-center gap-3"><button className="btn-primary">Save details</button>{saved && <span role="status" className="text-sm text-ok">Saved</span>}</div>
    </form>
  );
}
