import { useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { BookOpen, CircleCheck, CircleDot, ExternalLink, GitBranch, Plus, Star } from "lucide-react";
import { type FormEvent, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Avatar, Empty, ErrorText, Md, Modal, Spinner } from "@/components/ui";
import { useIssues, useRepo } from "@/hooks/queries";
import { api } from "@/lib/api";
import { timeAgo } from "@/lib/format";
import type { Issue } from "@/lib/types";
import { useCommunityContext } from "./CommunityLayout";

export function RepoPage() {
  const { repo: name = "" } = useParams();
  const community = useCommunityContext();
  const slug = community.slug;
  const { data: repo, isPending, error } = useRepo(slug, name);
  const [tab, setTab] = useState<"issues" | "readme">("issues");
  const [state, setState] = useState<"open" | "closed">("open");
  const [newIssue, setNewIssue] = useState(false);
  const issues = useIssues(slug, name, state);
  const readme = useQuery({
    queryKey: ["readme", slug, name],
    queryFn: () => api<{ markdown: string | null }>(`/communities/${slug}/repos/${name}/readme`),
    enabled: tab === "readme" && repo?.source === "github",
    staleTime: 5 * 60_000,
  });

  if (isPending) return <div className="p-8"><Spinner /></div>;
  if (error || !repo) return <Empty icon={<BookOpen size={40} />} title="Repository not found" />;

  return (
    <div className="flex-1 overflow-y-auto">
      <div className="mx-auto max-w-4xl px-6 py-8">
        <div className="text-sm text-muted">
          <Link to={`/c/${slug}/repos`} className="hover:underline">{community.name}</Link> /
        </div>
        <div className="mt-1 flex flex-wrap items-center gap-3">
          <h1 className="text-2xl font-bold">{repo.name}</h1>
          {repo.html_url && (
            <a href={repo.html_url} target="_blank" rel="noreferrer" className="btn-ghost text-xs">
              <ExternalLink size={14} /> {repo.github_full_name}
            </a>
          )}
        </div>
        {repo.description && <p className="mt-2 text-muted">{repo.description}</p>}
        <div className="mt-3 flex gap-4 text-xs text-faint">
          <span className="flex items-center gap-1"><GitBranch size={13} /> {repo.default_branch}</span>
          {repo.language && <span>{repo.language}</span>}
          {repo.source === "github" && <span className="flex items-center gap-1"><Star size={13} /> {repo.stars.toLocaleString()}</span>}
        </div>

        <div className="mt-6 flex gap-1 border-b border-line">
          {(["issues", "readme"] as const).map((t) => (
            <button key={t} onClick={() => setTab(t)} className={clsx("-mb-px border-b-2 px-4 py-2 text-sm capitalize", tab === t ? "border-accent text-ink" : "border-transparent text-muted hover:text-ink")}>
              {t === "readme" ? "README" : "Issues"}
            </button>
          ))}
        </div>

        {tab === "readme" ? (
          <div className="card mt-4 p-6">
            {repo.source !== "github" ? (
              <p className="text-sm text-muted">Code hosting for DevNex-native repositories is on the roadmap. Link a GitHub repository to see its README here.</p>
            ) : readme.isPending ? (
              <Spinner />
            ) : readme.error ? (
              <ErrorText error={readme.error} />
            ) : readme.data?.markdown ? (
              <Md>{readme.data.markdown}</Md>
            ) : (
              <p className="text-sm text-muted">This repository has no README.</p>
            )}
          </div>
        ) : (
          <div className="card mt-4">
            <div className="flex items-center justify-between border-b border-line px-4 py-2.5">
              <div className="flex gap-4 text-sm">
                <button onClick={() => setState("open")} className={clsx("flex items-center gap-1.5", state === "open" ? "font-semibold text-ink" : "text-muted")}>
                  <CircleDot size={15} /> Open
                </button>
                <button onClick={() => setState("closed")} className={clsx("flex items-center gap-1.5", state === "closed" ? "font-semibold text-ink" : "text-muted")}>
                  <CircleCheck size={15} /> Closed
                </button>
              </div>
              <button className="btn-primary py-1.5" onClick={() => setNewIssue(true)}>
                <Plus size={15} /> New issue
              </button>
            </div>
            {issues.isPending ? (
              <div className="p-6"><Spinner /></div>
            ) : !issues.data?.length ? (
              <Empty icon={<CircleDot size={32} />} title={`No ${state} issues`} />
            ) : (
              <ul className="divide-y divide-line">
                {issues.data.map((i) => (
                  <li key={i.id}>
                    <Link to={`/c/${slug}/repos/${name}/issues/${i.number}`} className="flex items-start gap-3 px-4 py-3 hover:bg-raised/40">
                      {i.state === "open" ? <CircleDot size={16} className="mt-0.5 text-ok" /> : <CircleCheck size={16} className="mt-0.5 text-purple-400" />}
                      <div className="min-w-0 flex-1">
                        <p className="font-medium">{i.title}</p>
                        <p className="mt-0.5 flex items-center gap-1.5 text-xs text-faint">
                          #{i.number} opened {timeAgo(i.created_at)} by <Avatar user={i.author} size={14} /> {i.author.display_name}
                        </p>
                      </div>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
      </div>
      {newIssue && <NewIssueModal slug={slug} repo={name} onClose={() => setNewIssue(false)} />}
    </div>
  );
}

function NewIssueModal({ slug, repo, onClose }: { slug: string; repo: string; onClose: () => void }) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      const issue = await api<Issue>(`/communities/${slug}/repos/${repo}/issues`, { method: "POST", body: { title, body } });
      await qc.invalidateQueries({ queryKey: ["issues", slug, repo] });
      onClose();
      navigate(`/c/${slug}/repos/${repo}/issues/${issue.number}`);
    } catch (err) {
      setError(err);
      setBusy(false);
    }
  }

  return (
    <Modal title="New issue" onClose={onClose}>
      <form onSubmit={submit} className="space-y-4">
        <div>
          <label className="label" htmlFor="i-title">Title</label>
          <input id="i-title" className="input" autoFocus required maxLength={256} value={title} onChange={(e) => setTitle(e.target.value)} />
        </div>
        <div>
          <label className="label" htmlFor="i-body">Description (Markdown)</label>
          <textarea id="i-body" className="input font-mono" rows={7} value={body} onChange={(e) => setBody(e.target.value)} placeholder={"Steps to reproduce, expected behaviour…\n\n```python\n# code welcome\n```"} />
        </div>
        <ErrorText error={error} />
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-ghost" onClick={onClose}>Cancel</button>
          <button className="btn-primary" disabled={busy}>Open issue</button>
        </div>
      </form>
    </Modal>
  );
}
