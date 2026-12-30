import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { Activity, Community, CommunityDetail, Conversation, Issue, Notification, Repo, Unread, UserPublic } from "@/lib/types";

export const keys = {
  myCommunities: ["communities", "mine"] as const,
  community: (slug: string) => ["community", slug] as const,
  activity: (slug: string) => ["activity", slug] as const,
  voice: (slug: string) => ["voice", slug] as const,
  unread: ["unread"] as const,
  notifications: ["notifications"] as const,
  conversations: ["conversations"] as const,
  repos: (slug: string) => ["repos", slug] as const,
  repo: (slug: string, repo: string) => ["repo", slug, repo] as const,
  issues: (slug: string, repo: string, state: string) => ["issues", slug, repo, state] as const,
  issue: (slug: string, repo: string, n: number) => ["issue", slug, repo, n] as const,
};

export const useMyCommunities = () =>
  useQuery({ queryKey: keys.myCommunities, queryFn: () => api<Community[]>("/communities/mine") });

export const useCommunity = (slug: string) =>
  useQuery({ queryKey: keys.community(slug), queryFn: () => api<CommunityDetail>(`/communities/${slug}`) });

export const useActivity = (slug: string) =>
  useQuery({ queryKey: keys.activity(slug), queryFn: () => api<Activity[]>(`/communities/${slug}/activity`) });

export const useRepos = (slug: string) =>
  useQuery({ queryKey: keys.repos(slug), queryFn: () => api<Repo[]>(`/communities/${slug}/repos`) });

export const useRepo = (slug: string, repo: string) =>
  useQuery({ queryKey: keys.repo(slug, repo), queryFn: () => api<Repo>(`/communities/${slug}/repos/${repo}`) });

export const useIssues = (slug: string, repo: string, state: "open" | "closed") =>
  useQuery({
    queryKey: keys.issues(slug, repo, state),
    queryFn: () => api<Issue[]>(`/communities/${slug}/repos/${repo}/issues`, { query: { state } }),
  });

export const useIssue = (slug: string, repo: string, n: number) =>
  useQuery({
    queryKey: keys.issue(slug, repo, n),
    queryFn: () => api<Issue>(`/communities/${slug}/repos/${repo}/issues/${n}`),
  });

export const useUnread = () => useQuery({ queryKey: keys.unread, queryFn: () => api<Unread>("/unread") });

export const useNotifications = () =>
  useQuery({ queryKey: keys.notifications, queryFn: () => api<Notification[]>("/notifications") });

export const useConversations = () =>
  useQuery({ queryKey: keys.conversations, queryFn: () => api<Conversation[]>("/direct") });

/** People in each voice channel, by channel id. Kept live by CommunityLayout. */
export const useVoiceRosters = (slug: string, enabled: boolean) =>
  useQuery({ queryKey: keys.voice(slug), queryFn: () => api<Record<string, UserPublic[]>>(`/communities/${slug}/voice`), enabled, refetchInterval: 60_000 });
