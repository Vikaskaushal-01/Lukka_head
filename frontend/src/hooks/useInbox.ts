import { useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { notifyDesktop } from "@/lib/desktop";
import { notificationText } from "@/lib/notificationText";
import { realtime } from "@/lib/realtime";
import type { Community, Message, Notification } from "@/lib/types";
import { useVoice } from "@/lib/voice";
import { keys } from "./queries";

/** Keeps badges current everywhere in the app. Used once, by AppShell. */
export function useInbox(communities: Community[]) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const me = useAuth((s) => s.user?.id);
  const ids = communities.map((c) => c.id).join();

  useEffect(() => {
    if (!me) return;
    const refresh = (...which: (readonly string[])[]) => which.forEach((queryKey) => void qc.invalidateQueries({ queryKey }));
    const stopUser = realtime.on(`user:${me}`, (e) => {
      if (e.event === "unread.changed") refresh(keys.unread);
      if (e.event === "notification.created") {
        const n = e.data as Notification;
        refresh(keys.unread, keys.notifications);
        notifyDesktop(`${n.actor.display_name} ${notificationText(n)}`, n.data.excerpt ?? "", () => navigate(n.data.link ?? "/notifications"));
      }
      if (e.event === "direct.message") {
        const d = e.data as { channel_id: string; author_id: string; author_name: string };
        refresh(keys.unread, keys.conversations);
        if (d.author_id !== me) notifyDesktop(d.author_name, "Sent you a message", () => navigate(`/messages/${d.channel_id}`));
      }
      if (e.event === "community.left") {
        const { slug } = e.data as { slug: string };
        refresh(keys.myCommunities, keys.community(slug), keys.unread);
        if (useVoice.getState().slug === slug) useVoice.getState().leave();
      }
    });
    const stopReconnect = realtime.onReconnect(() => refresh(keys.unread, keys.notifications, keys.conversations));
    return () => {
      stopUser();
      stopReconnect();
    };
  }, [me, qc, navigate]);

  useEffect(() => {
    const stops = ids.split(",").filter(Boolean).map((id) =>
      realtime.subscribe(`community:${id}`, (e) => {
        if (e.event === "message.activity" && (e.data as { author_id: string }).author_id !== me) void qc.invalidateQueries({ queryKey: keys.unread });
      }),
    );
    return () => stops.forEach((stop) => stop());
  }, [ids, me, qc]);
}

/** Marks a channel read while its newest message is actually on screen. */
export function useMarkRead(channelId: string | null, newest: Message | undefined) {
  const me = useAuth((s) => s.user?.id);
  const newestId = newest && newest.author.id !== me ? newest.id : undefined;
  useEffect(() => {
    if (!channelId || !newestId) return;
    let done = false;
    const mark = () => {
      if (done || document.hidden) return;
      done = true;
      api(`/channels/${channelId}/read`, { method: "POST" }).catch(() => (done = false)); // retried when the tab is next shown
    };
    mark();
    document.addEventListener("visibilitychange", mark);
    return () => document.removeEventListener("visibilitychange", mark);
  }, [channelId, newestId]);
}
