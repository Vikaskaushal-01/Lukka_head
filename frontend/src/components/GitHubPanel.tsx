import clsx from "clsx";
import { ArrowLeft, CircleDot, GitPullRequest, Send } from "lucide-react";
import { type FormEvent, type ReactNode, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useGitHubRepo, useGitHubRepos, useGitHubWork } from "@/hooks/integrations";
import { timeAgo } from "@/lib/format";
import type { GitHubItem } from "@/lib/types";
import { IntegrationErrorView } from "./ConnectionsBar";
import { GitHubItemView, StateDot } from "./GitHubItemView";
import { Spinner } from "./ui";

export type Share = ((text: string) => void) | null;

const REPO = /^[\w-]{1,39}\/[\w.-]{1,100}$/;

/** What is open lives in the URL (?repo=owner/name&item=12), so Back and links work. */
export function GitHubPanel({ onShare }: { onShare: Share }) {
  const [params, setParams] = useSearchParams();
  const [tab, setTab] = useState<"work" | "repos">("work");
  const repo = REPO.test(params.get("repo") ?? "") ? params.get("repo")! : "";
  const item = Number(params.get("item")) || 0;
  const open = (nextRepo: string, nextItem?: number) =>
    setParams({ ...(nextRepo && { repo: nextRepo }), ...(nextItem && { item: String(nextItem) }) });

  let body: ReactNode;
  if (repo && item) body = <GitHubItemView key={`${repo}#${item}`} repo={repo} number={item} onShare={onShare} />;
  else if (repo) body = <RepoView repo={repo} onOpen={open} onShare={onShare} />;
  else if (tab === "work") body = <Work onOpen={open} onShare={onShare} />;
  else body = <Repos onOpen={open} onShare={onShare} />;

  return (
    <section aria-label="GitHub" className="card flex min-h-0 min-w-0 flex-col">
      <header className="flex min-w-0 items-center gap-1 border-b border-line p-2">
        {repo ? (
          <>
            <button className="btn-ghost p-1.5" aria-label="Back to GitHub overview" onClick={() => open("")}><ArrowLeft size={18} /></button>
            <button className="truncate text-sm font-semibold hover:underline" onClick={() => open(repo)}>{repo}</button>
            {item > 0 && <span className="text-sm text-faint">#{item}</span>}
          </>
        ) : (
          <>
            <h2 className="px-2 font-semibold">GitHub</h2>
            {(["work", "repos"] as const).map((t) => (
              <button key={t} aria-pressed={tab === t} className={clsx("btn-ghost py-1.5", tab === t && "bg-raised text-ink")} onClick={() => setTab(t)}>
                {t === "work" ? "My work" : "Repositories"}
              </button>
            ))}
          </>
        )}
      </header>
      <div className="min-h-0 flex-1 overflow-y-auto">{body}</div>
    </section>
  );
}

type Open = (repo: string, item?: number) => void;

export function ShareButton({ text, onShare }: { text: string; onShare: Share }) {
  if (!onShare) return null;
  return (
    <button className="btn-ghost p-1.5" title="Share to Discord" aria-label="Share to Discord" onClick={() => onShare(text)}>
      <Send size={15} />
    </button>
  );
}

function Pending({ error }: { error: unknown }) {
  return error ? <IntegrationErrorView error={error} provider="github" /> : <div className="p-4"><Spinner /></div>;
}

function Work({ onOpen, onShare }: { onOpen: Open; onShare: Share }) {
  const { data, error } = useGitHubWork();
  if (!data) return <Pending error={error} />;
  return (
    <>
      <Items title="Waiting for your review" items={data.review_requests} onOpen={onOpen} onShare={onShare} />
      <Items title="Assigned to you" items={data.assigned_issues} onOpen={onOpen} onShare={onShare} />
      <Items title="Your pull requests" items={data.my_pull_requests} onOpen={onOpen} onShare={onShare} />
    </>
  );
}

function Items({ title, items, onOpen, onShare }: { title: string; items: GitHubItem[]; onOpen: Open; onShare: Share }) {
  return (
    <div className="p-4">
      <h3 className="label">{title}</h3>
      {!items.length && <p className="text-sm text-faint">Nothing right now.</p>}
      {items.map((i) => (
        <div key={i.html_url} className="flex items-center gap-2 py-1.5">
          {i.is_pull_request ? <GitPullRequest size={16} className="shrink-0 text-ok" /> : <CircleDot size={16} className="shrink-0 text-ok" />}
          <button className="min-w-0 flex-1 text-left" onClick={() => onOpen(i.repo, i.number)}>
            <span className="block truncate text-sm hover:text-accent">{i.title}</span>
            <span className="block truncate text-xs text-faint">{i.repo}#{i.number}, updated {timeAgo(i.updated_at)}</span>
          </button>
          <ShareButton onShare={onShare} text={`${i.title} (${i.repo}#${i.number})\n${i.html_url}`} />
        </div>
      ))}
    </div>
  );
}

function Repos({ onOpen, onShare }: { onOpen: Open; onShare: Share }) {
  const { data, error } = useGitHubRepos();
  const [query, setQuery] = useState("");
  const [invalid, setInvalid] = useState(false);

  function openAny(e: FormEvent) {
    e.preventDefault();
    const name = query.trim().replace(/^https?:\/\/github\.com\//, "").split("/").slice(0, 2).join("/").replace(/\.git$/, "");
    setInvalid(!REPO.test(name));
    if (REPO.test(name)) onOpen(name);
  }

  const shown = data?.filter((r) => r.full_name.toLowerCase().includes(query.trim().toLowerCase()));
  return (
    <div className="p-4">
      <form onSubmit={openAny} className="mb-3 flex gap-2">
        <input className="input" aria-label="Filter your repositories, or open any public one" placeholder="Filter, or open any public owner/repo" value={query} onChange={(e) => setQuery(e.target.value)} />
        <button className="btn-ghost border border-line" disabled={!query.trim()}>Open</button>
      </form>
      {invalid && <p className="mb-2 text-sm text-danger">Enter a repository as owner/name.</p>}
      {!shown ? <Pending error={error} /> : !shown.length && <p className="text-sm text-faint">None of your repositories match.</p>}
      {shown?.map((r) => (
        <div key={r.full_name} className="flex items-center gap-2 py-1.5">
          <button className="min-w-0 flex-1 text-left" onClick={() => onOpen(r.full_name)}>
            <span className="block truncate text-sm hover:text-accent">{r.full_name}</span>
            <span className="block truncate text-xs text-faint">
              {[r.language, `${r.open_issues} open`, r.pushed_at && `pushed ${timeAgo(r.pushed_at)}`].filter(Boolean).join(", ")}
            </span>
          </button>
          <ShareButton onShare={onShare} text={`${r.full_name}\n${r.html_url}`} />
        </div>
      ))}
    </div>
  );
}

function RepoView({ repo, onOpen, onShare }: { repo: string; onOpen: Open; onShare: Share }) {
  const { data, error } = useGitHubRepo(repo);
  if (!data) return <Pending error={error} />;
  return (
    <>
      <div className="flex items-start gap-2 px-4 pt-4">
        <p className="flex-1 text-sm text-muted">{data.description || "No description"}</p>
        <a className="text-sm text-accent hover:underline" href={data.html_url} target="_blank" rel="noreferrer">Open on GitHub</a>
      </div>
      <Items title="Open pull requests" items={data.pull_requests} onOpen={onOpen} onShare={onShare} />
      <Items title="Open issues" items={data.issues} onOpen={onOpen} onShare={onShare} />
      {data.discussions.length > 0 && (
        <div className="p-4">
          <h3 className="label">Discussions</h3>
          {data.discussions.map((d) => (
            <div key={d.number} className="flex items-center gap-2 py-1.5">
              <a href={d.html_url} target="_blank" rel="noreferrer" className="min-w-0 flex-1 text-sm hover:text-accent">
                <span className="block truncate">{d.title}</span>
                <span className="block truncate text-xs text-faint">{[d.category, `${d.comments} comment${d.comments === 1 ? "" : "s"}`, d.answered && "answered", `updated ${timeAgo(d.updated_at)}`].filter(Boolean).join(", ")}</span>
              </a>
              <ShareButton onShare={onShare} text={`${d.title}\n${d.html_url}`} />
            </div>
          ))}
        </div>
      )}
      <div className="p-4">
        <h3 className="label">Actions</h3>
        {!data.runs.length && <p className="text-sm text-faint">No workflow runs.</p>}
        {data.runs.map((r) => (
          <a key={r.id} href={r.html_url} target="_blank" rel="noreferrer" className="flex items-center gap-2 py-1.5 text-sm hover:text-accent">
            <StateDot state={r.state} />
            <span className="min-w-0 flex-1 truncate">{r.title || r.name}</span>
            <span className="shrink-0 text-xs text-faint">{r.name}{r.branch && ` on ${r.branch}`}, {timeAgo(r.created_at)}</span>
          </a>
        ))}
      </div>
      <div className="p-4">
        <h3 className="label">Releases</h3>
        {!data.releases.length && <p className="text-sm text-faint">No releases yet.</p>}
        {data.releases.map((r) => (
          <div key={r.tag} className="flex items-center gap-2 py-1.5">
            <a href={r.html_url} target="_blank" rel="noreferrer" className="min-w-0 flex-1 truncate text-sm hover:text-accent">{r.name}{r.prerelease && " (pre-release)"}</a>
            {r.published_at && <span className="text-xs text-faint">{timeAgo(r.published_at)}</span>}
            <ShareButton onShare={onShare} text={`${data.full_name} ${r.name} is out\n${r.html_url}`} />
          </div>
        ))}
      </div>
    </>
  );
}
