import { useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { type FormEvent, Fragment, useMemo, useState } from "react";
import { useIntegrationKeys, usePullFiles } from "@/hooks/integrations";
import { api } from "@/lib/api";
import { timeAgo } from "@/lib/format";
import type { DiffSide, LineComment, PullFile } from "@/lib/types";
import { IntegrationErrorView } from "./ConnectionsBar";
import { ErrorText, Md, Spinner } from "./ui";

interface Line {
  kind: "hunk" | "add" | "del" | "same";
  text: string;
  old?: number;
  now?: number;
}

export function parsePatch(patch: string): Line[] {
  let old = 0;
  let now = 0;
  const lines: Line[] = [];
  for (const raw of patch.split("\n")) {
    const hunk = /^@@ -(\d+)(?:,\d+)? \+(\d+)/.exec(raw);
    if (hunk) {
      old = Number(hunk[1]);
      now = Number(hunk[2]);
      lines.push({ kind: "hunk", text: raw });
    } else if (raw.startsWith("+")) lines.push({ kind: "add", text: raw.slice(1), now: now++ });
    else if (raw.startsWith("-")) lines.push({ kind: "del", text: raw.slice(1), old: old++ });
    else if (raw.startsWith(" ")) lines.push({ kind: "same", text: raw.slice(1), old: old++, now: now++ });
    // Anything else is a note such as "\ No newline at end of file".
  }
  return lines;
}

interface Props {
  repo: string;
  number: number;
  sha: string;
  total: number;
  canComment: boolean;
}

export function DiffView({ repo, number, sha, total, canComment }: Props) {
  const { data, error } = usePullFiles(repo, number);
  if (!data) return error ? <IntegrationErrorView error={error} provider="github" /> : <Spinner />;
  return (
    <div className="space-y-4">
      {total > data.files.length && <p className="text-sm text-muted">Showing the first {data.files.length} of {total} files.</p>}
      {data.files.map((f) => (
        <FileDiff key={f.path} file={f} comments={data.comments.filter((c) => c.path === f.path)} canComment={canComment} repo={repo} number={number} sha={sha} />
      ))}
    </div>
  );
}

function FileDiff({ file, comments, canComment, repo, number, sha }: { file: PullFile; comments: LineComment[]; canComment: boolean } & Pick<Props, "repo" | "number" | "sha">) {
  const lines = useMemo(() => (file.patch ? parsePatch(file.patch) : []), [file.patch]);
  const [target, setTarget] = useState<number | null>(null);
  const place = (l: Line): { side: DiffSide; line: number } | null =>
    l.kind === "del" ? { side: "LEFT", line: l.old! } : l.kind === "hunk" ? null : { side: "RIGHT", line: l.now! };
  const outdated = comments.filter((c) => c.line === null);

  return (
    <details open={lines.length <= 400} className="overflow-hidden rounded-md border border-line">
      <summary className="cursor-pointer bg-raised px-3 py-2 font-mono text-xs break-all">
        {file.previous_path && `${file.previous_path} → `}{file.path} <span className="text-ok">+{file.additions}</span> <span className="text-danger">-{file.deletions}</span>
        {file.status !== "modified" && <span className="ml-2 text-faint">{file.status}</span>}
      </summary>
      {!file.patch ? (
        <p className="p-3 text-sm text-muted">No preview for this file. {file.html_url && <a className="text-accent hover:underline" href={file.html_url} target="_blank" rel="noreferrer">Open on GitHub</a>}</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full border-collapse font-mono text-xs">
            <tbody>
              {lines.map((l, i) => {
                const at = place(l);
                const here = at ? comments.filter((c) => c.line === at.line && c.side === at.side) : [];
                const lineNo = at && canComment ? (
                  <button className="hover:text-accent" aria-label={`Comment on line ${at.line}`} title="Comment on this line" onClick={() => setTarget(target === i ? null : i)}>{at.line}</button>
                ) : at?.line;
                return (
                  <Fragment key={i}>
                    <tr className={clsx(l.kind === "add" && "bg-ok/10", l.kind === "del" && "bg-danger/10", l.kind === "hunk" && "bg-raised/50 text-faint")}>
                      <td className="w-px px-2 text-right text-faint select-none">{l.kind === "del" ? lineNo : l.old}</td>
                      <td className="w-px px-2 text-right text-faint select-none">
                        {l.kind === "del" ? null : lineNo}
                      </td>
                      <td className="pr-3 whitespace-pre"><span className="inline-block w-4 text-center text-faint select-none">{l.kind === "add" ? "+" : l.kind === "del" ? "-" : ""}</span>{l.text}</td>
                    </tr>
                    {(here.length > 0 || target === i) && (
                      <tr>
                        <td colSpan={3} className="border-y border-line bg-panel p-3 font-sans">
                          {here.map((c) => <Comment key={c.id} comment={c} />)}
                          {target === i && at && <LineForm {...{ repo, number, sha }} path={file.path} at={at} onDone={() => setTarget(null)} />}
                        </td>
                      </tr>
                    )}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {outdated.length > 0 && (
        <div className="border-t border-line p-3">
          <p className="mb-2 text-xs text-faint">On an earlier version of this file</p>
          {outdated.map((c) => <Comment key={c.id} comment={c} />)}
        </div>
      )}
    </details>
  );
}

function Comment({ comment: c }: { comment: LineComment }) {
  return (
    <div className="mb-2 text-sm">
      <p className="text-xs text-faint"><b className="text-ink">{c.author}</b> {timeAgo(c.created_at)}</p>
      <Md compact>{c.body}</Md>
    </div>
  );
}

function LineForm({ repo, number, sha, path, at, onDone }: { path: string; at: { side: DiffSide; line: number }; onDone: () => void } & Pick<Props, "repo" | "number" | "sha">) {
  const qc = useQueryClient();
  const keys = useIntegrationKeys();
  const [body, setBody] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api(`/github/repos/${repo}/items/${number}/line-comments`, { method: "POST", body: { path, ...at, body, sha } });
      await qc.invalidateQueries({ queryKey: keys.github(`${repo}#${number}/files`) });
      onDone();
    } catch (err) {
      setError(err);
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="space-y-2">
      <textarea className="input" rows={2} autoFocus aria-label={`Comment on line ${at.line}`} value={body} onChange={(e) => setBody(e.target.value)} />
      <ErrorText error={error} />
      <div className="flex gap-2">
        <button className="btn-primary py-1" disabled={busy || !body.trim()}>Comment</button>
        <button type="button" className="btn-ghost py-1" onClick={onDone}>Cancel</button>
      </div>
    </form>
  );
}
