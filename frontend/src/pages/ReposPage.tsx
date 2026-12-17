import { useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { FolderGit2, GitFork, Plus, Star } from "lucide-react";
import { type FormEvent, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Empty, ErrorText, Modal, Spinner } from "@/components/ui";
import { keys, useRepos } from "@/hooks/queries";
import { api } from "@/lib/api";
import { atLeast, type Repo } from "@/lib/types";
import { useCommunityContext } from "./CommunityLayout";

export function ReposPage() {
  const community = useCommunityContext();
  const { data: repos, isPending } = useRepos(community.slug);
  const [adding, setAdding] = useState(false);
  const canAdd = atLeast(community.my_role, "admin");

  return (
    <div className="flex-1 overflow-y-auto">
      <div className="mx-auto max-w-4xl px-6 py-8">
        <div className="mb-6 flex items-center justify-between">
          <h1 className="text-xl font-bold">Repositories</h1>
          {canAdd && (
            <button className="btn-primary" onClick={() => setAdding(true)}>
              <Plus size={16} /> Add repository
            </button>
          )}
        </div>
        {isPending ? (
          <Spinner />
        ) : !repos?.length ? (
          <div className="card">
            <Empty icon={<FolderGit2 size={40} />} title="No repositories yet">
              {canAdd ? "Link a GitHub repository or create one. Every repo gets issues with built-in discussion threads." : "Admins can link repositories here."}
            </Empty>
          </div>
        ) : (
          <div className="grid gap-3 sm:grid-cols-2">
            {repos.map((r) => (
              <Link key={r.id} to={`/c/${community.slug}/repos/${r.name}`} className="card p-4 transition-colors hover:border-accent/60">
                <div className="flex items-center gap-2">
                  {r.source === "github" ? <GitFork size={16} className="text-muted" /> : <FolderGit2 size={16} className="text-muted" />}
                  <span className="truncate font-semibold text-accent">{r.name}</span>
                </div>
                <p className="mt-2 line-clamp-2 min-h-10 text-sm text-muted">{r.description || "No description"}</p>
                <div className="mt-3 flex items-center gap-4 text-xs text-faint">
                  {r.language && <span>{r.language}</span>}
                  {r.source === "github" && (
                    <span className="flex items-center gap-1">
                      <Star size={12} /> {r.stars.toLocaleString()}
                    </span>
                  )}
                </div>
              </Link>
            ))}
          </div>
        )}
      </div>
      {adding && <AddRepoModal slug={community.slug} onClose={() => setAdding(false)} />}
    </div>
  );
}

function AddRepoModal({ slug, onClose }: { slug: string; onClose: () => void }) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [mode, setMode] = useState<"github" | "native">("github");
  const [value, setValue] = useState("");
  const [description, setDescription] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const full = value.trim().replace(/^https?:\/\/github\.com\//, "").replace(/\.git$/, "").replace(/\/$/, "");
      const repo =
        mode === "github"
          ? await api<Repo>(`/communities/${slug}/repos/import`, { method: "POST", body: { full_name: full } })
          : await api<Repo>(`/communities/${slug}/repos`, { method: "POST", body: { name: value.trim(), description } });
      await qc.invalidateQueries({ queryKey: keys.repos(slug) });
      onClose();
      navigate(`/c/${slug}/repos/${repo.name}`);
    } catch (err) {
      setError(err);
      setBusy(false);
    }
  }

  return (
    <Modal title="Add repository" onClose={onClose}>
      <div className="mb-4 grid grid-cols-2 gap-2">
        {(["github", "native"] as const).map((m) => (
          <button key={m} type="button" onClick={() => setMode(m)} className={clsx("rounded-md border p-2.5 text-sm", mode === m ? "border-accent bg-accent/10" : "border-line hover:bg-raised")}>
            {m === "github" ? "Link from GitHub" : "Create new"}
          </button>
        ))}
      </div>
      <form onSubmit={submit} className="space-y-4">
        <div>
          <label className="label" htmlFor="repo-v">{mode === "github" ? "GitHub repository" : "Repository name"}</label>
          <input id="repo-v" className="input" autoFocus required value={value} onChange={(e) => setValue(e.target.value)} placeholder={mode === "github" ? "owner/repo or https://github.com/owner/repo" : "my-project"} />
        </div>
        {mode === "native" && (
          <div>
            <label className="label" htmlFor="repo-d">Description</label>
            <input id="repo-d" className="input" value={description} onChange={(e) => setDescription(e.target.value)} />
          </div>
        )}
        <ErrorText error={error} />
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-ghost" onClick={onClose}>Cancel</button>
          <button className="btn-primary" disabled={busy}>{busy ? "Working…" : mode === "github" ? "Link repository" : "Create"}</button>
        </div>
      </form>
    </Modal>
  );
}
