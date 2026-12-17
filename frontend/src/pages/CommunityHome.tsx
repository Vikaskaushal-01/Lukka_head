import { useQueryClient } from "@tanstack/react-query";
import { Activity as ActivityIcon, CircleDot, FolderGit2, GitBranch, Sparkles, UserPlus } from "lucide-react";
import { type ReactNode, useState } from "react";
import { Link } from "react-router-dom";
import { Avatar, CommunityIcon, Empty, ErrorText, Spinner } from "@/components/ui";
import { keys, useActivity } from "@/hooks/queries";
import { api } from "@/lib/api";
import { timeAgo } from "@/lib/format";
import type { Activity, CommunityDetail } from "@/lib/types";
import { useCommunityContext } from "./CommunityLayout";

export function CommunityHome() {
  const community = useCommunityContext();
  const { data: feed, isPending } = useActivity(community.slug);

  return (
    <div className="flex-1 overflow-y-auto">
      <div className="mx-auto max-w-3xl px-6 py-8">
        <div className="flex items-center gap-4">
          <CommunityIcon name={community.name} iconUrl={community.icon_url} size={64} className="rounded-2xl" />
          <div>
            <h1 className="text-2xl font-bold">{community.name}</h1>
            {community.description && <p className="mt-1 text-muted">{community.description}</p>}
          </div>
        </div>

        <h2 className="mt-10 mb-3 flex items-center gap-2 text-sm font-semibold tracking-wide text-muted uppercase">
          <ActivityIcon size={16} /> Activity
        </h2>
        <div className="card divide-y divide-line">
          {isPending ? (
            <div className="flex justify-center p-8"><Spinner /></div>
          ) : !feed?.length ? (
            <Empty icon={<ActivityIcon size={32} />} title="Nothing yet">Link a repository or open an issue to get things moving.</Empty>
          ) : (
            feed.map((e) => <FeedItem key={e.id} event={e} slug={community.slug} />)
          )}
        </div>
      </div>
    </div>
  );
}

function FeedItem({ event: e, slug }: { event: Activity; slug: string }) {
  const d = e.data as { repo?: string; number?: number; title?: string; github?: string | null; name?: string };
  const repoLink = d.repo && <Link className="font-medium text-accent hover:underline" to={`/c/${slug}/repos/${d.repo}`}>{d.repo}</Link>;
  const issueLink = d.repo && d.number && (
    <Link className="font-medium text-accent hover:underline" to={`/c/${slug}/repos/${d.repo}/issues/${d.number}`}>
      #{d.number} {d.title}
    </Link>
  );

  const map: Record<string, [ReactNode, ReactNode]> = {
    "community.created": [<Sparkles size={16} />, <>created the community</>],
    "member.joined": [<UserPlus size={16} />, <>joined</>],
    "repo.created": [<FolderGit2 size={16} />, <>created repository {repoLink}</>],
    "repo.linked": [<GitBranch size={16} />, <>linked GitHub repository {repoLink}</>],
    "issue.opened": [<CircleDot size={16} className="text-ok" />, <>opened {issueLink} in {d.repo}</>],
    "issue.closed": [<CircleDot size={16} className="text-purple-400" />, <>closed {issueLink}</>],
    "issue.reopened": [<CircleDot size={16} className="text-ok" />, <>reopened {issueLink}</>],
  };
  const [icon, text] = map[e.kind] ?? [<ActivityIcon size={16} />, <>{e.kind}</>];

  return (
    <div className="flex items-center gap-3 px-4 py-3 text-sm">
      <span className="text-faint">{icon}</span>
      <Avatar user={e.actor} size={24} />
      <p className="min-w-0 flex-1">
        <Link to={`/u/${e.actor.username}`} className="font-semibold hover:underline">{e.actor.display_name}</Link> {text}
      </p>
      <time className="shrink-0 text-xs text-faint" dateTime={e.created_at}>{timeAgo(e.created_at)}</time>
    </div>
  );
}

export function JoinCard({ community }: { community: CommunityDetail }) {
  const qc = useQueryClient();
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  async function join() {
    setBusy(true);
    try {
      const c = await api<CommunityDetail>(`/communities/${community.slug}/join`, { method: "POST" });
      qc.setQueryData(keys.community(c.slug), c);
      await qc.invalidateQueries({ queryKey: keys.myCommunities });
    } catch (err) {
      setError(err);
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-1 items-center justify-center p-6">
      <div className="card max-w-md p-8 text-center">
        <CommunityIcon name={community.name} iconUrl={community.icon_url} size={72} className="mx-auto mb-4 rounded-2xl" />
        <h1 className="text-xl font-bold">{community.name}</h1>
        {community.description && <p className="mt-2 text-sm text-muted">{community.description}</p>}
        <p className="mt-3 text-xs text-faint">{community.member_count} members</p>
        <button className="btn-primary mt-6 w-full" onClick={join} disabled={busy}>Join community</button>
        <div className="mt-2"><ErrorText error={error} /></div>
      </div>
    </div>
  );
}
