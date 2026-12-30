import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { CommunityIcon, ErrorText, Spinner } from "@/components/ui";
import { keys } from "@/hooks/queries";
import { api } from "@/lib/api";
import type { CommunityDetail, InvitePreview } from "@/lib/types";

export function InvitePage() {
  const { code = "" } = useParams();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const invite = useQuery({ queryKey: ["invite", code], queryFn: () => api<InvitePreview>(`/invites/${code}`) });
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  async function accept() {
    setBusy(true);
    try {
      const c = await api<CommunityDetail>(`/invites/${code}/accept`, { method: "POST" });
      qc.setQueryData(keys.community(c.slug), c);
      void qc.invalidateQueries({ queryKey: keys.myCommunities });
      navigate(`/c/${c.slug}`, { replace: true });
    } catch (err) {
      setError(err);
      setBusy(false);
    }
  }

  const c = invite.data;
  return (
    <div className="flex h-full items-center justify-center p-6">
      <div className="card w-full max-w-sm space-y-3 p-8 text-center">
        {invite.isPending ? (
          <Spinner className="mx-auto" />
        ) : !c ? (
          <ErrorText error={invite.error} />
        ) : (
          <>
            <CommunityIcon name={c.name} iconUrl={c.icon_url} size={72} className="mx-auto rounded-2xl" />
            <h1 className="text-xl font-bold">Join {c.name}</h1>
            {c.description && <p className="text-sm text-muted">{c.description}</p>}
            <p className="text-xs text-faint">{c.member_count} member{c.member_count === 1 ? "" : "s"}</p>
            <button className="btn-primary w-full" disabled={busy} onClick={accept}>Accept invite</button>
            <ErrorText error={error} />
          </>
        )}
        <Link to="/" className="block text-sm text-muted hover:text-ink">Go to your dashboard</Link>
      </div>
    </div>
  );
}
