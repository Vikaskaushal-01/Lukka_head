import type { Notification } from "./types";

export function notificationText(n: Notification): string {
  switch (n.kind) {
    case "mention":
      return `mentioned you in ${n.data.where}`;
    case "reply":
      return `replied to you in ${n.data.where}`;
    case "issue":
      return `commented on ${n.data.where}`;
    case "follow":
      return "started following you";
  }
}
