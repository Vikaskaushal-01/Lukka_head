import { CalendarDays } from "lucide-react";
import { type ReactNode, useState } from "react";
import { useDiscordChannels, useDiscordEvents, useDiscordGuilds } from "@/hooks/integrations";
import { useAuth } from "@/lib/auth";
import { formatDay, formatTime } from "@/lib/format";
import { IntegrationErrorView } from "./ConnectionsBar";
import { type ChatProps, DiscordChat } from "./DiscordChat";
import { Spinner } from "./ui";

/** Remembers the last open server and channel for each user. */
function useLastPlace() {
  const key = `devnex:discord:${useAuth((s) => s.user?.id)}`;
  const [place, setPlace] = useState(() => {
    const [guild = "", channel = ""] = (localStorage.getItem(key) ?? "").split("/");
    return { guild, channel };
  });
  const save = (guild: string, channel: string) => {
    localStorage.setItem(key, `${guild}/${channel}`);
    setPlace({ guild, channel });
  };
  return [place, save] as const;
}

export function DiscordPanel(chat: ChatProps) {
  const [place, setPlace] = useLastPlace();
  const guilds = useDiscordGuilds();
  // Fall back to the first usable server/channel if the remembered one is gone.
  const guild = guilds.data?.find((g) => g.id === place.guild) ?? guilds.data?.find((g) => g.has_bot) ?? guilds.data?.[0];
  const active = guild?.has_bot ? guild.id : "";
  const channels = useDiscordChannels(active);
  const channel = channels.data?.find((c) => c.id === place.channel) ?? channels.data?.[0];
  const threads = channels.data?.filter((c) => c.kind === "thread") ?? [];

  let body: ReactNode;
  if (!guilds.data) body = guilds.error ? <IntegrationErrorView error={guilds.error} provider="discord" /> : <div className="p-4"><Spinner /></div>;
  else if (!guild) body = <p className="p-4 text-sm text-muted">You aren't in any Discord servers yet.</p>;
  else if (!guild.has_bot)
    body = (
      <div className="space-y-3 p-4 text-sm text-muted">
        <p>To read and send messages here, the DevNex bot has to be in {guild.name}.</p>
        {guild.invite_url ? (
          <a className="btn-primary" href={guild.invite_url} target="_blank" rel="noreferrer">Add the bot</a>
        ) : (
          <p>Ask someone who manages the server to add it.</p>
        )}
      </div>
    );
  else if (!channels.data) body = channels.error ? <IntegrationErrorView error={channels.error} provider="discord" /> : <div className="p-4"><Spinner /></div>;
  else if (!channel) body = <p className="p-4 text-sm text-muted">There are no text channels you can see in this server.</p>;
  else body = <DiscordChat key={channel.id} guildId={guild.id} channel={channel} {...chat} />;

  return (
    <section aria-label="Discord" className="card flex min-h-0 min-w-0 flex-col">
      <header className="flex items-center gap-2 border-b border-line p-2">
        <h2 className="px-2 font-semibold">Discord</h2>
        {guild && (
          <select className="input min-w-0 flex-1 py-1.5" aria-label="Server" value={guild.id} onChange={(e) => setPlace(e.target.value, "")}>
            {guilds.data?.map((g) => <option key={g.id} value={g.id}>{g.has_bot ? g.name : `${g.name} (bot not added)`}</option>)}
          </select>
        )}
        {guild && channel && (
          <select className="input min-w-0 flex-1 py-1.5" aria-label="Channel" value={channel.id} onChange={(e) => setPlace(guild.id, e.target.value)}>
            {channels.data?.filter((c) => c.kind === "channel").map((c) => <option key={c.id} value={c.id}># {c.name}</option>)}
            {threads.length > 0 && (
              <optgroup label="Threads and posts">
                {threads.map((c) => <option key={c.id} value={c.id}>{c.parent ? `${c.name} (${c.parent})` : c.name}</option>)}
              </optgroup>
            )}
          </select>
        )}
      </header>
      {active && <Events guild={active} />}
      {body}
    </section>
  );
}

function Events({ guild }: { guild: string }) {
  const { data: events } = useDiscordEvents(guild); // an extra; if it fails the chat still matters more
  if (!events?.length) return null;
  const live = events.filter((e) => e.is_live).length;
  return (
    <details className="border-b border-line text-sm">
      <summary className="cursor-pointer px-4 py-2 text-muted hover:text-ink">
        <CalendarDays size={14} className="mr-1.5 inline" aria-hidden />
        {events.length} event{events.length === 1 ? "" : "s"}{live > 0 && `, ${live} live now`}
      </summary>
      <ul className="max-h-48 space-y-2 overflow-y-auto px-4 pb-3">
        {events.map((e) => (
          <li key={e.id}>
            <a className="font-medium hover:text-accent" href={e.url} target="_blank" rel="noreferrer">{e.name}</a>
            <p className="text-xs text-faint">
              {e.is_live ? "Live now" : `${formatDay(e.starts_at)} ${formatTime(e.starts_at)}`}{e.location && `, ${e.location}`}, {e.interested} interested
            </p>
          </li>
        ))}
      </ul>
    </details>
  );
}
