export type UUID = string;

export interface UserPublic {
  id: UUID;
  username: string;
  display_name: string;
  avatar_url: string | null;
}

export interface UserProfile extends UserPublic {
  bio: string;
  skills: string[];
  github_username: string | null;
  created_at: string;
  followers: number;
  following: number;
  is_following: boolean;
  is_blocked: boolean;
}

export interface UserMe extends UserProfile {
  email: string;
  email_verified: boolean;
}

export interface AuthOut {
  access_token: string;
  user: UserMe;
}

export type MemberRole = "owner" | "admin" | "moderator" | "member";
export type ChannelKind = "text" | "voice" | "announcement" | "thread" | "direct";

export interface Channel {
  id: UUID;
  community_id: UUID;
  name: string;
  kind: ChannelKind;
  topic: string;
  position: number;
}

export interface Community {
  id: UUID;
  slug: string;
  name: string;
  description: string;
  icon_url: string | null;
  is_public: boolean;
  owner_id: UUID;
  member_count: number;
  created_at: string;
}

export interface CommunityDetail extends Community {
  my_role: MemberRole | null;
  channels: Channel[];
}

export interface Member {
  user: UserPublic;
  role: MemberRole;
  joined_at: string;
}

export interface Attachment {
  id: UUID;
  filename: string;
  content_type: string;
  size: number;
  url: string;
}

export interface Message {
  id: UUID;
  channel_id: UUID;
  author: UserPublic;
  content: string;
  reply_to_id: UUID | null;
  created_at: string;
  edited_at: string | null;
  attachments: Attachment[];
}

export interface Activity {
  id: UUID;
  kind: string;
  data: Record<string, unknown>;
  actor: UserPublic;
  created_at: string;
}

export interface Repo {
  id: UUID;
  community_id: UUID;
  name: string;
  description: string;
  source: "native" | "github";
  github_full_name: string | null;
  html_url: string | null;
  default_branch: string;
  language: string | null;
  stars: number;
  created_at: string;
}

export interface Issue {
  id: UUID;
  repository_id: UUID;
  number: number;
  title: string;
  body: string;
  state: "open" | "closed";
  author: UserPublic;
  channel_id: UUID;
  created_at: string;
  closed_at: string | null;
}

export const ROLE_RANK: Record<MemberRole, number> = {
  member: 0,
  moderator: 1,
  admin: 2,
  owner: 3,
};

export function atLeast(role: MemberRole | null | undefined, min: MemberRole): boolean {
  return role != null && ROLE_RANK[role] >= ROLE_RANK[min];
}

export type Provider = "github" | "discord";

export interface Connection {
  provider: Provider;
  configured: boolean;
  connected: boolean;
  username: string | null;
  avatar_url: string | null;
}

export interface GitHubRepo {
  full_name: string;
  description: string;
  html_url: string;
  language: string | null;
  stars: number;
  open_issues: number;
  private: boolean;
  has_issues: boolean;
  pushed_at: string | null;
}

export interface GitHubItem {
  repo: string;
  number: number;
  title: string;
  html_url: string;
  is_pull_request: boolean;
  updated_at: string;
}

export interface GitHubWork {
  review_requests: GitHubItem[];
  assigned_issues: GitHubItem[];
  my_pull_requests: GitHubItem[];
}

export interface DiscordGuild {
  id: string;
  name: string;
  icon_url: string | null;
  has_bot: boolean;
  invite_url: string | null;
}

export interface DiscordChannel {
  id: string;
  name: string;
  topic: string;
  kind: "channel" | "thread";
  parent: string | null;
  can_send: boolean;
  can_poll: boolean;
  can_attach: boolean;
}

export interface DiscordEvent {
  id: string;
  name: string;
  description: string;
  location: string | null;
  starts_at: string;
  is_live: boolean;
  interested: number;
  url: string;
}

export interface DiscordPoll {
  question: string;
  answers: { text: string; votes: number }[];
  multiselect: boolean;
  ends_at: string | null;
  is_final: boolean;
}

export type MergeMethod = "squash" | "merge" | "rebase";

export interface GitHubPull {
  head_sha: string;
  head: string;
  base: string;
  draft: boolean;
  merged: boolean;
  mergeable: boolean | null;
  mergeable_state: string;
  can_merge: boolean;
  merge_methods: MergeMethod[];
  additions: number;
  deletions: number;
  changed_files: number;
  checks: { name: string; state: string; html_url: string | null }[];
  reviews: { author: string; state: string; body: string; submitted_at: string | null }[];
}

export interface GitHubItemDetail extends GitHubItem {
  state: "open" | "closed";
  author: string;
  body: string;
  labels: string[];
  created_at: string;
  comment_count: number;
  comments: { id: number; author: string; body: string; created_at: string }[];
  pull: GitHubPull | null;
}

export interface GitHubRepoOverview {
  full_name: string;
  description: string;
  html_url: string;
  issues: GitHubItem[];
  pull_requests: GitHubItem[];
  runs: { id: number; name: string; title: string; branch: string | null; state: string; html_url: string; created_at: string }[];
  discussions: { number: number; title: string; html_url: string; category: string; comments: number; answered: boolean; updated_at: string }[];
  releases: { name: string; tag: string; prerelease: boolean; html_url: string; published_at: string | null }[];
}

export interface Invite {
  code: string;
  expires_at: string;
  max_uses: number | null;
}

export type InvitePreview = Pick<Community, "slug" | "name" | "description" | "icon_url" | "member_count">;

export interface DiscordMessage {
  id: string;
  author: string;
  avatar_url: string | null;
  is_bot: boolean;
  content: string;
  attachments: { name: string; url: string; is_image: boolean }[];
  reactions: { name: string; image_url: string | null; count: number }[];
  reply_to: { author: string; content: string } | null;
  poll: DiscordPoll | null;
  edited: boolean;
  created_at: string;
  url: string;
  /** Set when you sent it from DevNex, so you can edit or delete it. */
  my_text: string | null;
}

export interface Notification {
  id: UUID;
  kind: "mention" | "reply" | "issue" | "follow";
  actor: UserPublic;
  data: { where?: string; link?: string; excerpt?: string };
  read_at: string | null;
  created_at: string;
}

export interface Unread {
  channels: UUID[];
  communities: UUID[];
  direct: UUID[];
  notifications: number;
}

export interface Conversation {
  channel_id: UUID;
  user: UserPublic;
  last_message: Message | null;
  can_write: boolean;
}

export interface PullFile {
  path: string;
  previous_path: string | null;
  status: string;
  additions: number;
  deletions: number;
  patch: string | null;
  html_url: string | null;
}

export type DiffSide = "LEFT" | "RIGHT";

export interface LineComment {
  id: number;
  path: string;
  line: number | null;
  side: DiffSide;
  author: string;
  body: string;
  created_at: string;
}

export interface PullFiles {
  files: PullFile[];
  comments: LineComment[];
}
