import { useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { FolderGit2, Hash, Home, Lock, Megaphone, Plus, Settings, Volume2 } from "lucide-react";
import { type FormEvent, useEffect, useState } from "react";
import { NavLink, Outlet, useOutletContext, useParams } from "react-router-dom";
import { Empty, ErrorText, Modal, Spinner } from "@/components/ui";
import { keys, useCommunity, useUnread, useVoiceRosters } from "@/hooks/queries";
import { api } from "@/lib/api";
import { realtime } from "@/lib/realtime";
import { type Activity, atLeast, type Channel, type ChannelKind, type CommunityDetail, type UserPublic } from "@/lib/types";
import { JoinCard } from "./CommunityHome";

export function useCommunityContext() {
  return useOutletContext<CommunityDetail>();
}

const CHANNEL_ICON: Record<ChannelKind, typeof Hash> = {
  text: Hash,
  announcement: Megaphone,
  voice: Volume2,
  thread: Hash,
  direct: Hash,
};

export function CommunityLayout() {
  const { slug = "" } = useParams();
  const qc = useQueryClient();
  const { data: community, isPending, error } = useCommunity(slug);
  const [creatingChannel, setCreatingChannel] = useState(false);
  const isMember = community?.my_role != null;
  const { data: unread } = useUnread();
  const { data: rosters } = useVoiceRosters(slug, isMember);

  // Live channel list + activity feed for this community.
  useEffect(() => {
    if (!community?.id || !isMember) return;
    return realtime.subscribe(`community:${community.id}`, (e) => {
      if (e.event.startsWith("channel.")) void qc.invalidateQueries({ queryKey: keys.community(slug) });
      if (e.event === "voice.roster") {
        const { channel_id, users } = e.data as { channel_id: string; users: UserPublic[] };
        qc.setQueryData<Record<string, UserPublic[]>>(keys.voice(slug), (old) => ({ ...old, [channel_id]: users }));
      }
      if (e.event === "activity.created") {
        qc.setQueryData<Activity[]>(keys.activity(slug), (old) => (old ? [e.data as Activity, ...old] : old));
        const kind = (e.data as Activity).kind;
        if (kind.startsWith("repo.")) void qc.invalidateQueries({ queryKey: keys.repos(slug) });
        if (kind.startsWith("issue.")) void qc.invalidateQueries({ queryKey: ["issues", slug] });
      }
    });
  }, [community?.id, isMember, slug, qc]);

  if (isPending) {
    return (
      <div className="flex flex-1 items-center justify-center">
        <Spinner />
      </div>
    );
  }
  if (error || !community) {
    return <Empty icon={<Lock size={40} />} title="Community not found">It may be private, or the link is wrong.</Empty>;
  }

  return (
    <>
      <aside className="flex w-60 shrink-0 flex-col bg-panel">
        <header className="border-b border-line px-4 py-3">
          <h1 className="truncate font-semibold">{community.name}</h1>
          <p className="text-xs text-faint">{community.member_count} member{community.member_count === 1 ? "" : "s"}</p>
        </header>
        <nav className="flex-1 space-y-0.5 overflow-y-auto p-2 text-sm">
          <SideLink to={`/c/${slug}`} end icon={Home} label="Overview" />
          <SideLink to={`/c/${slug}/repos`} icon={FolderGit2} label="Repositories" />
          {isMember && (
            <>
              <SideLink to={`/c/${slug}/manage`} icon={Settings} label="Members and settings" />
              <div className="flex items-center justify-between px-2 pt-4 pb-1">
                <span className="text-[11px] font-semibold tracking-wide text-faint uppercase">Channels</span>
                {atLeast(community.my_role, "admin") && (
                  <button className="text-faint hover:text-ink" onClick={() => setCreatingChannel(true)} aria-label="Create channel">
                    <Plus size={16} />
                  </button>
                )}
              </div>
              {community.channels.map((ch) => (
                <div key={ch.id}>
                  <SideLink to={`/c/${slug}/ch/${ch.id}`} icon={CHANNEL_ICON[ch.kind]} label={ch.name} unread={unread?.channels.includes(ch.id)} />
                  {rosters?.[ch.id]?.map((u, i) => <p key={i} className="truncate py-0.5 pl-9 text-xs text-muted">{u.display_name}</p>)}
                </div>
              ))}
            </>
          )}
        </nav>
      </aside>
      <section className="flex min-w-0 flex-1 flex-col bg-surface">
        {isMember ? <Outlet context={community} /> : <JoinCard community={community} />}
      </section>
      {creatingChannel && <CreateChannelModal slug={slug} onClose={() => setCreatingChannel(false)} />}
    </>
  );
}

function SideLink({ to, icon: Icon, label, end, unread }: { to: string; icon: typeof Hash; label: string; end?: boolean; unread?: boolean }) {
  return (
    <NavLink
      to={to}
      end={end}
      className={({ isActive }) =>
        clsx("flex items-center gap-2 rounded-md px-2 py-1.5 transition-colors", isActive ? "bg-raised text-ink" : "text-muted hover:bg-raised/60 hover:text-ink")
      }
    >
      <Icon size={17} className="shrink-0 opacity-70" />
      <span className={clsx("truncate", unread && "font-semibold text-ink")}>{label}</span>
      {unread && <span className="ml-auto h-2 w-2 shrink-0 rounded-full bg-accent" role="img" aria-label="unread" />}
    </NavLink>
  );
}

function CreateChannelModal({ slug, onClose }: { slug: string; onClose: () => void }) {
  const qc = useQueryClient();
  const [name, setName] = useState("");
  const [kind, setKind] = useState<Exclude<ChannelKind, "thread" | "direct">>("text");
  const [error, setError] = useState<unknown>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    try {
      await api<Channel>(`/communities/${slug}/channels`, { method: "POST", body: { name, kind } });
      await qc.invalidateQueries({ queryKey: keys.community(slug) });
      onClose();
    } catch (err) {
      setError(err);
    }
  }

  return (
    <Modal title="Create channel" onClose={onClose}>
      <form onSubmit={submit} className="space-y-4">
        <div className="grid grid-cols-3 gap-2">
          {(["text", "announcement", "voice"] as const).map((k) => {
            const Icon = CHANNEL_ICON[k];
            return (
              <button type="button" key={k} onClick={() => setKind(k)} className={clsx("flex flex-col items-center gap-1 rounded-md border p-3 text-xs capitalize", kind === k ? "border-accent bg-accent/10" : "border-line hover:bg-raised")}>
                <Icon size={18} />
                {k}
              </button>
            );
          })}
        </div>
        <div>
          <label className="label" htmlFor="ch-name">Channel name</label>
          <input id="ch-name" className="input" autoFocus required maxLength={64} value={name} onChange={(e) => setName(e.target.value.toLowerCase().replace(/\s+/g, "-").replace(/[^a-z0-9-_]/g, ""))} placeholder="frontend" />
        </div>
        <ErrorText error={error} />
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-ghost" onClick={onClose}>Cancel</button>
          <button className="btn-primary" disabled={!name}>Create</button>
        </div>
      </form>
    </Modal>
  );
}
