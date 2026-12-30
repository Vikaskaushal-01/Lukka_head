import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarDays, GitFork, UserRound } from "lucide-react";
import { type FormEvent, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { Avatar, ConfirmButton, Empty, ErrorText, Modal, Spinner } from "@/components/ui";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { formatDate } from "@/lib/format";
import type { Conversation, UserMe, UserProfile } from "@/lib/types";

export function ProfilePage() {
  const { username = "" } = useParams();
  const me = useAuth((s) => s.user);
  const qc = useQueryClient();
  const key = ["profile", username.toLowerCase()];
  const { data: p, isPending, error } = useQuery({ queryKey: key, queryFn: () => api<UserProfile>(`/users/${username}`) });
  const [editing, setEditing] = useState(false);
  const navigate = useNavigate();
  const [actionError, setActionError] = useState<unknown>(null);

  if (isPending) return <div className="p-8"><Spinner /></div>;
  if (error || !p) return <div className="flex-1"><Empty icon={<UserRound size={40} />} title="User not found" /></div>;

  const isMe = me?.id === p.id;

  async function run(action: () => Promise<unknown>) {
    setActionError(null);
    try {
      await action();
    } catch (err) {
      setActionError(err);
    }
  }

  async function message() {
    const c = await api<Conversation>("/direct", { method: "POST", body: { username } });
    navigate(`/messages/${c.channel_id}`);
  }

  async function toggleBlock() {
    await api(`/users/${username}/block`, { method: p?.is_blocked ? "DELETE" : "POST" });
    await qc.invalidateQueries({ queryKey: key });
  }

  async function toggleFollow() {
    if (!p) return;
    await api(`/users/${p.username}/follow`, { method: p.is_following ? "DELETE" : "POST" });
    qc.setQueryData<UserProfile>(key, {
      ...p,
      is_following: !p.is_following,
      followers: p.followers + (p.is_following ? -1 : 1),
    });
  }

  return (
    <div className="flex-1 overflow-y-auto bg-surface">
      <div className="h-36 bg-gradient-to-r from-accent/50 via-purple-600/30 to-sky-500/30" />
      <div className="mx-auto max-w-3xl px-6">
        <div className="-mt-12 flex items-end justify-between">
          <div className="rounded-full border-4 border-surface">
            <Avatar user={p} size={96} />
          </div>
          {isMe ? (
            <button className="btn-ghost border border-line" onClick={() => setEditing(true)}>Edit profile</button>
          ) : (
            <div className="flex flex-wrap justify-end gap-2">
              {p.is_blocked ? (
                <button className="btn-ghost border border-line" onClick={() => run(toggleBlock)}>Unblock</button>
              ) : (
                <>
                  <ConfirmButton confirm={`Block ${p.display_name}`} onConfirm={() => run(toggleBlock)}>Block</ConfirmButton>
                  <button className="btn-ghost border border-line" onClick={() => run(message)}>Message</button>
                  <button className={p.is_following ? "btn-ghost border border-line" : "btn-primary"} onClick={() => run(toggleFollow)}>
                    {p.is_following ? "Following" : "Follow"}
                  </button>
                </>
              )}
            </div>
          )}
        </div>
        <ErrorText error={actionError} />
        <h1 className="mt-3 text-2xl font-bold">{p.display_name}</h1>
        <p className="text-muted">@{p.username}</p>
        {p.bio && <p className="mt-3 whitespace-pre-line">{p.bio}</p>}
        <div className="mt-3 flex flex-wrap gap-4 text-sm text-muted">
          <span><b className="text-ink">{p.followers}</b> followers</span>
          <span><b className="text-ink">{p.following}</b> following</span>
          {p.github_username && (
            <a className="flex items-center gap-1 hover:text-ink" href={`https://github.com/${p.github_username}`} target="_blank" rel="noreferrer">
              <GitFork size={15} /> {p.github_username}
            </a>
          )}
          <span className="flex items-center gap-1"><CalendarDays size={15} /> Joined {formatDate(p.created_at)}</span>
        </div>
        {p.skills.length > 0 && (
          <div className="mt-5 flex flex-wrap gap-2">
            {p.skills.map((s) => (
              <span key={s} className="rounded-full border border-line bg-raised px-3 py-1 font-mono text-xs">{s}</span>
            ))}
          </div>
        )}
      </div>
      {editing && me && <EditProfileModal me={me} onClose={() => setEditing(false)} onSaved={(u) => qc.setQueryData(key, u)} />}
    </div>
  );
}

function EditProfileModal({ me, onClose, onSaved }: { me: UserMe; onClose: () => void; onSaved: (u: UserMe) => void }) {
  const setUser = useAuth((s) => s.setUser);
  const [form, setForm] = useState({
    display_name: me.display_name,
    bio: me.bio,
    skills: me.skills.join(", "),
    github_username: me.github_username ?? "",
    avatar_url: me.avatar_url ?? "",
  });
  const [error, setError] = useState<unknown>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    try {
      const updated = await api<UserMe>("/users/me", {
        method: "PATCH",
        body: {
          display_name: form.display_name,
          bio: form.bio,
          skills: form.skills.split(",").map((s) => s.trim()).filter(Boolean),
          github_username: form.github_username || null,
          avatar_url: form.avatar_url || null,
        },
      });
      setUser(updated);
      onSaved(updated);
      onClose();
    } catch (err) {
      setError(err);
    }
  }

  const field = (k: keyof typeof form) => ({ value: form[k], onChange: (e: { target: { value: string } }) => setForm({ ...form, [k]: e.target.value }) });

  return (
    <Modal title="Edit profile" onClose={onClose}>
      <form onSubmit={submit} className="space-y-4">
        <div><label className="label" htmlFor="p-name">Display name</label><input id="p-name" className="input" required maxLength={64} {...field("display_name")} /></div>
        <div><label className="label" htmlFor="p-bio">Bio</label><textarea id="p-bio" className="input" rows={3} maxLength={2000} {...field("bio")} /></div>
        <div><label className="label" htmlFor="p-skills">Skills (comma separated)</label><input id="p-skills" className="input" placeholder="python, react, postgres" {...field("skills")} /></div>
        <div><label className="label" htmlFor="p-gh">GitHub username</label><input id="p-gh" className="input" {...field("github_username")} /></div>
        <div><label className="label" htmlFor="p-av">Avatar URL</label><input id="p-av" className="input" type="url" {...field("avatar_url")} /></div>
        <ErrorText error={error} />
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-ghost" onClick={onClose}>Cancel</button>
          <button className="btn-primary">Save</button>
        </div>
      </form>
    </Modal>
  );
}
