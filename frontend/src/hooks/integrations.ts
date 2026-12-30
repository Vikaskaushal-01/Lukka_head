import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { realtime } from "@/lib/realtime";
import type { Connection, DiscordChannel, DiscordEvent, DiscordGuild, DiscordMessage, GitHubItemDetail, GitHubRepo, GitHubRepoOverview, GitHubWork, PullFiles } from "@/lib/types";

/** Keys start with the user id, so switching accounts never shows someone else's cached data. */
export function useIntegrationKeys() {
  const me = useAuth((s) => s.user?.id);
  return {
    connections: ["connections", me] as const,
    github: (what: string) => ["github", me, what] as const,
    events: (guild: string) => ["discord", me, "events", guild] as const,
    guilds: ["discord", me, "guilds"] as const,
    channels: (guild: string) => ["discord", me, "channels", guild] as const,
    messages: (channel: string) => ["discord", me, "messages", channel] as const,
  };
}

export const useConnections = () =>
  useQuery({ queryKey: useIntegrationKeys().connections, queryFn: () => api<Connection[]>("/connections") });

export const useGitHubWork = () =>
  useQuery({ queryKey: useIntegrationKeys().github("work"), queryFn: () => api<GitHubWork>("/github/work"), refetchInterval: 120_000 });

export const useGitHubRepos = () =>
  useQuery({ queryKey: useIntegrationKeys().github("repos"), queryFn: () => api<GitHubRepo[]>("/github/repos") });

export const useDiscordGuilds = () =>
  useQuery({
    queryKey: useIntegrationKeys().guilds,
    queryFn: () => api<DiscordGuild[]>("/discord/guilds"),
    refetchOnWindowFocus: "always", // picks up the bot after coming back from Discord's invite page
  });

export const useDiscordChannels = (guild: string) =>
  useQuery({
    queryKey: useIntegrationKeys().channels(guild),
    queryFn: () => api<DiscordChannel[]>(`/discord/guilds/${guild}/channels`),
    enabled: !!guild,
  });

export const useDiscordEvents = (guild: string) =>
  useQuery({
    queryKey: useIntegrationKeys().events(guild),
    queryFn: () => api<DiscordEvent[]>(`/discord/guilds/${guild}/events`),
    enabled: !!guild,
    staleTime: 60_000,
  });

export function useDiscordMessages(guild: string, channel: string) {
  const qc = useQueryClient();
  const keys = useIntegrationKeys();
  const refresh = () => void qc.invalidateQueries({ queryKey: keys.messages(channel) });
  const refreshRef = useLatest(refresh);

  // The server says "something changed" and we fetch it; polling covers any gap.
  useEffect(() => {
    const stopEvents = realtime.subscribe(`discord:${guild}:${channel}`, () => refreshRef.current());
    const stopReconnect = realtime.onReconnect(() => refreshRef.current());
    return () => {
      stopEvents();
      stopReconnect();
    };
  }, [guild, channel, refreshRef]);

  return useQuery({
    queryKey: keys.messages(channel),
    queryFn: () => api<DiscordMessage[]>(`/discord/guilds/${guild}/channels/${channel}/messages`),
    refetchInterval: 15_000,
  });
}

function useLatest<T>(value: T) {
  const ref = useRef(value);
  useEffect(() => {
    ref.current = value;
  });
  return ref;
}

export const useGitHubRepo = (repo: string) =>
  useQuery({ queryKey: useIntegrationKeys().github(repo), queryFn: () => api<GitHubRepoOverview>(`/github/repos/${repo}`) });

export const useGitHubItem = (repo: string, number: number) =>
  useQuery({
    queryKey: useIntegrationKeys().github(`${repo}#${number}`),
    queryFn: () => api<GitHubItemDetail>(`/github/repos/${repo}/items/${number}`),
    refetchInterval: 60_000,
  });

export const usePullFiles = (repo: string, number: number) =>
  useQuery({
    queryKey: useIntegrationKeys().github(`${repo}#${number}/files`),
    queryFn: () => api<PullFiles>(`/github/repos/${repo}/items/${number}/files`),
  });
