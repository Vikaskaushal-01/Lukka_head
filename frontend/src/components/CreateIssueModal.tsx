import { type FormEvent, useState } from "react";
import { useGitHubRepos } from "@/hooks/integrations";
import { api } from "@/lib/api";
import type { DiscordMessage, GitHubItem } from "@/lib/types";
import { ErrorText, Modal } from "./ui";

/** Turns a Discord message into a GitHub issue that links back to the conversation. */
export function CreateIssueModal({ message, onClose, onCreated }: { message: DiscordMessage; onClose: () => void; onCreated: (issue: GitHubItem) => void }) {
  const repos = useGitHubRepos();
  const usable = repos.data?.filter((r) => r.has_issues) ?? [];
  const [repo, setRepo] = useState("");
  const [title, setTitle] = useState(message.content.split("\n")[0].slice(0, 120));
  const [body, setBody] = useState(`${message.content.replace(/^/gm, "> ")}\n\nFrom ${message.author} [on Discord](${message.url})`);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const selected = repo || usable[0]?.full_name || "";

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      onCreated(await api<GitHubItem>("/github/issues", { method: "POST", body: { repo: selected, title, body } }));
    } catch (err) {
      setError(err);
      setBusy(false);
    }
  }

  return (
    <Modal title="Create GitHub issue" onClose={onClose}>
      <form onSubmit={submit} className="space-y-4">
        <div>
          <label className="label" htmlFor="i-repo">Repository</label>
          <select id="i-repo" className="input" required value={selected} onChange={(e) => setRepo(e.target.value)}>
            {usable.map((r) => <option key={r.full_name} value={r.full_name}>{r.full_name}{r.private ? "" : " (public)"}</option>)}
          </select>
        </div>
        <div><label className="label" htmlFor="i-title">Title</label><input id="i-title" className="input" required maxLength={256} value={title} onChange={(e) => setTitle(e.target.value)} /></div>
        <div><label className="label" htmlFor="i-body">Description</label><textarea id="i-body" className="input" rows={6} maxLength={20000} value={body} onChange={(e) => setBody(e.target.value)} /></div>
        <ErrorText error={error ?? repos.error} />
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-ghost" onClick={onClose}>Cancel</button>
          <button className="btn-primary" disabled={busy || !selected}>{busy ? "Creating…" : "Create issue"}</button>
        </div>
      </form>
    </Modal>
  );
}
