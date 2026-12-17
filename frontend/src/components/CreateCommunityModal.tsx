import { useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { useNavigate } from "react-router-dom";
import { keys } from "@/hooks/queries";
import { api } from "@/lib/api";
import type { CommunityDetail } from "@/lib/types";
import { ErrorText, Modal } from "./ui";

export function CreateCommunityModal({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [isPublic, setIsPublic] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      const c = await api<CommunityDetail>("/communities", {
        method: "POST",
        body: { name, description, is_public: isPublic },
      });
      qc.setQueryData(keys.community(c.slug), c);
      await qc.invalidateQueries({ queryKey: keys.myCommunities });
      onClose();
      navigate(`/c/${c.slug}`);
    } catch (err) {
      setError(err);
      setBusy(false);
    }
  }

  return (
    <Modal title="Create a community" onClose={onClose}>
      <p className="mb-4 text-sm text-muted">A home for a project or team: channels, repositories and issues in one place.</p>
      <form onSubmit={submit} className="space-y-4">
        <div>
          <label className="label" htmlFor="c-name">Name</label>
          <input id="c-name" className="input" autoFocus required minLength={2} maxLength={64} value={name} onChange={(e) => setName(e.target.value)} placeholder="StudyGen" />
        </div>
        <div>
          <label className="label" htmlFor="c-desc">Description</label>
          <textarea id="c-desc" className="input" rows={3} maxLength={2000} value={description} onChange={(e) => setDescription(e.target.value)} placeholder="What are you building?" />
        </div>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={isPublic} onChange={(e) => setIsPublic(e.target.checked)} />
          Public: anyone can find and join
        </label>
        <ErrorText error={error} />
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-ghost" onClick={onClose}>Cancel</button>
          <button className="btn-primary" disabled={busy}>Create</button>
        </div>
      </form>
    </Modal>
  );
}
