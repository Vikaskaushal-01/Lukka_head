import { useQueryClient } from "@tanstack/react-query";
import { CircleCheck, CircleDot } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ChatView } from "@/components/ChatView";
import { Avatar, Empty, ErrorText, Md, Spinner } from "@/components/ui";
import { keys, useIssue } from "@/hooks/queries";
import { useAuth } from "@/lib/auth";
import { api } from "@/lib/api";
import { timeAgo } from "@/lib/format";
import { realtime } from "@/lib/realtime";
import { atLeast, type Issue } from "@/lib/types";
import { useCommunityContext } from "./CommunityLayout";

/** Issue on the left, its live discussion channel on the right. */
export function IssuePage() {
  const { repo = "", number = "0" } = useParams();
  const n = Number(number);
  const community = useCommunityContext();
  const slug = community.slug;
  const me = useAuth((s) => s.user);
  const qc = useQueryClient();
  const { data: issue, isPending, error } = useIssue(slug, repo, n);
  const [actionError, setActionError] = useState<unknown>(null);

  // Issue state changes arrive on the issue's discussion channel.
  useEffect(() => {
    if (!issue?.channel_id) return;
    return realtime.subscribe(`channel:${issue.channel_id}`, (e) => {
      if (e.event === "issue.updated") qc.setQueryData(keys.issue(slug, repo, n), e.data as Issue);
    });
  }, [issue?.channel_id, slug, repo, n, qc]);

  if (isPending) return <div className="p-8"><Spinner /></div>;
  if (error || !issue) return <Empty icon={<CircleDot size={40} />} title="Issue not found" />;

  const isMod = atLeast(community.my_role, "moderator");
  const canChange = isMod || issue.author.id === me?.id;

  async function toggle() {
    if (!issue) return;
    setActionError(null);
    try {
      const updated = await api<Issue>(`/communities/${slug}/repos/${repo}/issues/${n}`, {
        method: "PATCH",
        body: { state: issue.state === "open" ? "closed" : "open" },
      });
      qc.setQueryData(keys.issue(slug, repo, n), updated);
      void qc.invalidateQueries({ queryKey: ["issues", slug, repo] });
    } catch (err) {
      setActionError(err);
    }
  }

  return (
    <div className="flex min-h-0 flex-1">
      <div className="w-[min(46%,560px)] shrink-0 overflow-y-auto border-r border-line px-6 py-6">
        <div className="text-sm text-muted">
          <Link to={`/c/${slug}/repos/${repo}`} className="hover:underline">{repo}</Link> / issues
        </div>
        <h1 className="mt-1 text-xl font-bold">
          {issue.title} <span className="font-normal text-faint">#{issue.number}</span>
        </h1>
        <div className="mt-3 flex items-center gap-2 text-sm">
          {issue.state === "open" ? (
            <span className="flex items-center gap-1.5 rounded-full bg-ok/15 px-2.5 py-1 text-xs font-medium text-ok"><CircleDot size={13} /> Open</span>
          ) : (
            <span className="flex items-center gap-1.5 rounded-full bg-purple-500/15 px-2.5 py-1 text-xs font-medium text-purple-300"><CircleCheck size={13} /> Closed</span>
          )}
          <Avatar user={issue.author} size={20} />
          <span className="text-muted">
            <b className="text-ink">{issue.author.display_name}</b> opened {timeAgo(issue.created_at)}
          </span>
        </div>
        <div className="card mt-5 p-4">{issue.body ? <Md>{issue.body}</Md> : <p className="text-sm text-faint italic">No description provided.</p>}</div>
        {canChange && (
          <button className="btn-ghost mt-4 border border-line" onClick={toggle}>
            {issue.state === "open" ? <><CircleCheck size={15} /> Close issue</> : <><CircleDot size={15} /> Reopen issue</>}
          </button>
        )}
        <ErrorText error={actionError} />
      </div>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-12 shrink-0 items-center border-b border-line px-4 text-sm font-semibold">Discussion</header>
        <ChatView
          key={issue.channel_id}
          channelId={issue.channel_id}
          kind="thread"
          placeholder={`Discuss #${issue.number}…`}
          canWrite
          canModerate={isMod}
          emptyTitle="Start the discussion"
        />
      </div>
    </div>
  );
}
