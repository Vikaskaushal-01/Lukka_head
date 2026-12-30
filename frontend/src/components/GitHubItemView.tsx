import { useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { useState } from "react";
import { useGitHubItem, useIntegrationKeys } from "@/hooks/integrations";
import { api } from "@/lib/api";
import { timeAgo } from "@/lib/format";
import type { GitHubPull, MergeMethod } from "@/lib/types";
import { IntegrationErrorView } from "./ConnectionsBar";
import { DiffView } from "./DiffView";
import { type Share, ShareButton } from "./GitHubPanel";
import { ConfirmButton, ErrorText, Md, Spinner } from "./ui";

const GOOD = new Set(["success"]);
const BAD = new Set(["failure", "timed_out", "action_required", "startup_failure"]);
const NEUTRAL = new Set(["neutral", "skipped", "cancelled", "stale"]);

/** State of a check or workflow run. The name is spelled out for screen readers and on hover. */
export function StateDot({ state }: { state: string }) {
  const label = state.replace(/_/g, " ");
  const color = GOOD.has(state) ? "bg-ok" : BAD.has(state) ? "bg-danger" : NEUTRAL.has(state) ? "bg-faint" : "bg-amber-400";
  return <span role="img" aria-label={label} title={label} className={clsx("h-2.5 w-2.5 shrink-0 rounded-full", color)} />;
}

const REVIEW_TEXT: Record<string, string> = { APPROVED: "approved", CHANGES_REQUESTED: "requested changes", COMMENTED: "reviewed", DISMISSED: "had a review dismissed" };
const MERGE_TEXT: Record<MergeMethod, string> = { squash: "Squash and merge", merge: "Create a merge commit", rebase: "Rebase and merge" };

export function GitHubItemView({ repo, number, onShare }: { repo: string; number: number; onShare: Share }) {
  const qc = useQueryClient();
  const keys = useIntegrationKeys();
  const { data: item, error } = useGitHubItem(repo, number);
  const [text, setText] = useState("");
  const [actionError, setActionError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [tab, setTab] = useState<"talk" | "code">("talk");

  if (!item) return error ? <IntegrationErrorView error={error} provider="github" /> : <div className="p-4"><Spinner /></div>;
  const pull = item.pull;
  const path = `/github/repos/${repo}/items/${number}`;

  async function act(method: string, suffix: string, body: object, clearText = false) {
    setBusy(true);
    setActionError(null);
    try {
      await api(path + suffix, { method, body });
      if (clearText) setText("");
    } catch (err) {
      setActionError(err);
    } finally {
      // After a refusal too: it usually means what's on screen is out of date.
      await qc.invalidateQueries({ queryKey: keys.github(`${repo}#${number}`) });
      void qc.invalidateQueries({ queryKey: keys.github("work") });
      void qc.invalidateQueries({ queryKey: keys.github(repo) });
      setBusy(false);
    }
  }
  const review = (event: string) => act("POST", "/reviews", { event, body: text, sha: pull?.head_sha }, true);

  const status = pull?.merged ? "Merged" : item.state === "closed" ? "Closed" : pull?.draft ? "Draft" : "Open";
  const timeline = [
    ...item.comments.map((c) => ({ key: `c${c.id}`, who: c.author, what: "commented", body: c.body, at: c.created_at })),
    ...(pull?.reviews ?? []).map((r, i) => ({ key: `r${i}`, who: r.author, what: REVIEW_TEXT[r.state] ?? "reviewed", body: r.body, at: r.submitted_at ?? item.created_at })),
  ].sort((a, b) => a.at.localeCompare(b.at));

  return (
    <div className="space-y-4 p-4">
      <div className="flex items-start gap-2">
        <div className="min-w-0 flex-1">
          <h3 className="text-lg font-semibold break-words">{item.title}</h3>
          <p className="mt-1 text-xs text-faint">
            <span className={clsx("mr-2 rounded px-1.5 py-0.5 font-semibold", status === "Open" ? "bg-ok/15 text-ok" : status === "Merged" ? "bg-purple-500/15 text-purple-300" : "bg-raised text-muted")}>{status}</span>
            {item.author} opened this {timeAgo(item.created_at)}. <a className="text-accent hover:underline" href={item.html_url} target="_blank" rel="noreferrer">Open on GitHub</a>
          </p>
          {item.labels.length > 0 && <p className="mt-2 flex flex-wrap gap-1">{item.labels.map((l) => <span key={l} className="rounded bg-raised px-1.5 py-0.5 text-xs text-muted">{l}</span>)}</p>}
        </div>
        <ShareButton onShare={onShare} text={`${item.title} (${repo}#${number})\n${item.html_url}`} />
      </div>

      {pull && (
        <div className="flex gap-1">
          <button aria-pressed={tab === "talk"} className={clsx("btn-ghost py-1.5", tab === "talk" && "bg-raised text-ink")} onClick={() => setTab("talk")}>Conversation</button>
          <button aria-pressed={tab === "code"} className={clsx("btn-ghost py-1.5", tab === "code" && "bg-raised text-ink")} onClick={() => setTab("code")}>Changes ({pull.changed_files})</button>
        </div>
      )}
      {pull && tab === "code" ? <DiffView repo={repo} number={number} sha={pull.head_sha} total={pull.changed_files} canComment={item.state === "open"} /> : <>
      {item.body ? <Md>{item.body}</Md> : <p className="text-sm text-faint">No description.</p>}
      {pull && <PullSummary pull={pull} />}

      {item.comment_count > item.comments.length && (
        <p className="text-sm text-muted">Showing the first {item.comments.length} of {item.comment_count} comments.</p>
      )}
      {timeline.map((t) => (
        <article key={t.key} className="border-t border-line pt-3">
          <p className="mb-1 text-xs text-faint"><b className="text-ink">{t.who}</b> {t.what} {timeAgo(t.at)}</p>
          {t.body && <Md>{t.body}</Md>}
        </article>
      ))}

      </>}

      <div className="space-y-2 border-t border-line pt-4">
        <textarea className="input" rows={3} maxLength={20000} aria-label="Comment" placeholder="Write a comment (Markdown works)" value={text} onChange={(e) => setText(e.target.value)} />
        <ErrorText error={actionError} />
        <div className="flex flex-wrap gap-2">
          <button className="btn-primary" disabled={busy || !text.trim()} onClick={() => act("POST", "/comments", { body: text }, true)}>Comment</button>
          {pull && item.state === "open" && (
            <>
              <button className="btn-ghost border border-line" disabled={busy} onClick={() => review("APPROVE")}>Approve</button>
              <button className="btn-ghost border border-line" disabled={busy || !text.trim()} title={text.trim() ? undefined : "Write a comment first"} onClick={() => review("REQUEST_CHANGES")}>Request changes</button>
            </>
          )}
          {!pull?.merged && (
            <button className="btn-ghost border border-line" disabled={busy} onClick={() => act("PATCH", "", { state: item.state === "open" ? "closed" : "open" })}>
              {item.state === "open" ? "Close" : "Reopen"} {pull ? "pull request" : "issue"}
            </button>
          )}
        </div>
        {pull && item.state === "open" && pull.can_merge && <Merge pull={pull} busy={busy} onMerge={(method) => act("POST", "/merge", { method, sha: pull.head_sha })} />}
      </div>
    </div>
  );
}

function PullSummary({ pull }: { pull: GitHubPull }) {
  return (
    <div className="rounded-md border border-line p-3 text-sm">
      <p className="break-words text-muted">
        <code className="font-mono text-xs text-ink">{pull.head}</code> into <code className="font-mono text-xs text-ink">{pull.base}</code>: {pull.changed_files} file{pull.changed_files === 1 ? "" : "s"}, <span className="text-ok">+{pull.additions}</span> <span className="text-danger">-{pull.deletions}</span>
      </p>
      {pull.checks.map((c, i) => (
        <p key={i} className="mt-2 flex items-center gap-2">
          <StateDot state={c.state} />
          {c.html_url ? <a className="truncate hover:text-accent" href={c.html_url} target="_blank" rel="noreferrer">{c.name}</a> : <span className="truncate">{c.name}</span>}
          <span className="text-xs text-faint">{c.state.replace(/_/g, " ")}</span>
        </p>
      ))}
    </div>
  );
}

function Merge({ pull, busy, onMerge }: { pull: GitHubPull; busy: boolean; onMerge: (m: MergeMethod) => void }) {
  const [method, setMethod] = useState<MergeMethod>(pull.merge_methods[0] ?? "merge");
  const blocked = pull.draft
    ? "Drafts can't be merged."
    : pull.mergeable === false
      ? "This has conflicts to resolve first."
      : pull.mergeable_state === "blocked"
        ? "The repository's rules don't allow merging yet, for example because a review or check is missing."
        : pull.mergeable === null
          ? "GitHub is checking whether this can be merged."
          : null;
  if (blocked) return <p className="text-sm text-muted">{blocked}</p>;
  return (
    <div className="flex flex-wrap items-center gap-2">
      <select className="input w-auto" aria-label="Merge method" value={method} onChange={(e) => setMethod(e.target.value as MergeMethod)}>
        {pull.merge_methods.map((m) => <option key={m} value={m}>{MERGE_TEXT[m]}</option>)}
      </select>
      <ConfirmButton className="btn-primary" confirm={`Merge into ${pull.base}`} disabled={busy} onConfirm={() => onMerge(method)}>Merge</ConfirmButton>
    </div>
  );
}
