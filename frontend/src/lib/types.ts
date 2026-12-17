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
}

export interface UserMe extends UserProfile {
  email: string;
}

export interface AuthOut {
  access_token: string;
  user: UserMe;
}

export type MemberRole = "owner" | "admin" | "moderator" | "member";
export type ChannelKind = "text" | "voice" | "announcement" | "thread";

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

export interface Message {
  id: UUID;
  channel_id: UUID;
  author: UserPublic;
  content: string;
  reply_to_id: UUID | null;
  created_at: string;
  edited_at: string | null;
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
