import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useIntegrationKeys } from "@/hooks/integrations";
import { api } from "@/lib/api";
import type { Connection, Provider } from "@/lib/types";
import { ErrorText } from "./ui";

export const PROVIDER_LABEL: Record<Provider, string> = { github: "GitHub", discord: "Discord" };

/** Sends the browser to the provider's consent page; it comes back to the dashboard. */
export async function connectProvider(provider: Provider): Promise<void> {
  const { url } = await api<{ url: string }>(`/connections/${provider}/start`, { method: "POST" });
  window.location.assign(url);
}

export function ConnectionsBar({ connections }: { connections: Connection[] }) {
  const qc = useQueryClient();
  const keys = useIntegrationKeys();
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  async function disconnect(provider: Provider) {
    await api(`/connections/${provider}`, { method: "DELETE" });
    qc.removeQueries({ queryKey: [provider] });
    await qc.invalidateQueries({ queryKey: keys.connections });
  }

  return (
    <div>
      <div className="grid gap-3 sm:grid-cols-2">
        {connections.map((c) => (
          <div key={c.provider} className="card flex items-center gap-3 p-4">
            {c.avatar_url && <img src={c.avatar_url} alt="" className="h-9 w-9 rounded-full" />}
            <div className="min-w-0 flex-1">
              <p className="font-semibold">{PROVIDER_LABEL[c.provider]}</p>
              <p className="truncate text-sm text-muted">
                {c.connected ? `Connected as ${c.username}` : c.configured ? "Not connected" : "Not set up on this server yet"}
              </p>
            </div>
            {c.connected ? (
              <button className="btn-ghost" disabled={busy} onClick={() => run(() => disconnect(c.provider))}>Disconnect</button>
            ) : (
              <button className="btn-primary" disabled={busy || !c.configured} onClick={() => run(() => connectProvider(c.provider))}>Connect</button>
            )}
          </div>
        ))}
      </div>
      <ErrorText error={error} />
    </div>
  );
}

/** An error from GitHub or Discord. Status 409 means the account has to be linked again. */
export function IntegrationErrorView({ error, provider }: { error: unknown; provider: Provider }) {
  const [failed, setFailed] = useState<unknown>(null);
  const expired = (error as { status?: number }).status === 409;
  return (
    <div className="space-y-2 p-4">
      <ErrorText error={failed ?? error} />
      {expired && (
        <button className="btn-primary" onClick={() => connectProvider(provider).catch(setFailed)}>Reconnect {PROVIDER_LABEL[provider]}</button>
      )}
    </div>
  );
}
