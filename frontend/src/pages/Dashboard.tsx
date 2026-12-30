import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { ConnectionsBar } from "@/components/ConnectionsBar";
import { CreateIssueModal } from "@/components/CreateIssueModal";
import { DiscordPanel } from "@/components/DiscordPanel";
import { GitHubPanel } from "@/components/GitHubPanel";
import { ErrorText, Spinner } from "@/components/ui";
import { useConnections, useIntegrationKeys } from "@/hooks/integrations";
import { useAuth } from "@/lib/auth";
import type { DiscordMessage } from "@/lib/types";

// Set by the OAuth callback in the API.
const CONNECT_ERRORS: Record<string, string> = {
  denied: "Connection cancelled.",
  already_linked: "That account is already connected to another DevNex user.",
  invalid_state: "That connection link expired. Try connecting again.",
};

/** A user's own workspace: their GitHub work next to their Discord conversations. */
export function Dashboard() {
  const user = useAuth((s) => s.user);
  const qc = useQueryClient();
  const keys = useIntegrationKeys();
  const { data: connections, error } = useConnections();
  const [params, setParams] = useSearchParams();
  const [connectError] = useState(params.get("connect_error"));
  const [draft, setDraft] = useState("");
  const [issueFrom, setIssueFrom] = useState<DiscordMessage | null>(null);

  // The message is kept in state; clean the URL so a reload doesn't repeat it.
  useEffect(() => {
    if (params.has("connect_error") || params.has("connected")) setParams({}, { replace: true });
  }, [params, setParams]);

  const has = (p: string) => connections?.some((c) => c.provider === p && c.connected) ?? false;
  const github = has("github");
  const discord = has("discord");
  const share = (text: string) => setDraft((d) => (d.trim() ? `${d}\n${text}` : text));

  return (
    <div className="flex min-w-0 flex-1 flex-col gap-4 overflow-y-auto bg-surface p-6">
      <h1 className="text-xl font-bold">{user?.display_name}'s dashboard</h1>
      {connectError && <p role="alert" className="text-sm text-danger">{CONNECT_ERRORS[connectError] ?? "Couldn't connect the account. Try again."}</p>}
      {connections ? !(github && discord) && <ConnectionsBar connections={connections} /> : error ? <ErrorText error={error} /> : <Spinner />}
      {(github || discord) && (
        <div className="grid min-h-[28rem] flex-1 auto-rows-[minmax(28rem,1fr)] gap-4 lg:h-0 lg:grid-cols-2">
          {github && <GitHubPanel onShare={discord ? share : null} />}
          {discord && <DiscordPanel draft={draft} setDraft={setDraft} onMakeIssue={github ? setIssueFrom : null} />}
        </div>
      )}
      {issueFrom && (
        <CreateIssueModal
          message={issueFrom}
          onClose={() => setIssueFrom(null)}
          onCreated={(issue) => {
            setIssueFrom(null);
            share(`Opened ${issue.repo}#${issue.number}: ${issue.title}\n${issue.html_url}`);
            void qc.invalidateQueries({ queryKey: keys.github("work") });
          }}
        />
      )}
    </div>
  );
}
