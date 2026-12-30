import { type InfiniteData, useInfiniteQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import { realtime } from "@/lib/realtime";
import type { Message, UserPublic } from "@/lib/types";

const PAGE = 50;
type Pages = InfiniteData<Message[], string | null>;

function upsert(data: Pages | undefined, msg: Message): Pages | undefined {
  if (!data) return data;
  const exists = data.pages.some((p) => p.some((m) => m.id === msg.id));
  if (exists) {
    return { ...data, pages: data.pages.map((p) => p.map((m) => (m.id === msg.id ? msg : m))) };
  }
  const [first = [], ...rest] = data.pages;
  return { ...data, pages: [[msg, ...first], ...rest] };
}

function remove(data: Pages | undefined, id: string): Pages | undefined {
  if (!data) return data;
  return { ...data, pages: data.pages.map((p) => p.filter((m) => m.id !== id)) };
}

/** Message history (newest first) kept live over the WebSocket. */
export function useMessages(channelId: string, me: UserPublic | null) {
  const qc = useQueryClient();
  const key = ["messages", channelId];
  const [typing, setTyping] = useState<UserPublic[]>([]);
  const typingTimers = useRef(new Map<string, ReturnType<typeof setTimeout>>());

  const query = useInfiniteQuery({
    queryKey: key,
    initialPageParam: null as string | null,
    queryFn: ({ pageParam }) =>
      api<Message[]>(`/channels/${channelId}/messages`, { query: { limit: PAGE, before: pageParam } }),
    getNextPageParam: (last) => (last.length < PAGE ? undefined : last[last.length - 1].id),
    staleTime: Infinity, // the socket keeps it fresh
  });

  useEffect(() => {
    const timers = typingTimers.current;
    const unsub = realtime.subscribe(`channel:${channelId}`, (e) => {
      if (e.event === "message.created" || e.event === "message.updated") {
        const msg = e.data as Message;
        qc.setQueryData<Pages>(key, (d) => upsert(d, msg));
        if (e.event === "message.created") setTyping((t) => t.filter((u) => u.id !== msg.author.id));
      } else if (e.event === "message.deleted") {
        qc.setQueryData<Pages>(key, (d) => remove(d, (e.data as { id: string }).id));
      } else if (e.event === "typing") {
        const user = (e.data as { user: UserPublic }).user;
        if (user.id === me?.id) return;
        setTyping((t) => (t.some((u) => u.id === user.id) ? t : [...t, user]));
        clearTimeout(timers.get(user.id));
        timers.set(
          user.id,
          setTimeout(() => setTyping((t) => t.filter((u) => u.id !== user.id)), 6000),
        );
      }
    });
    const unReconnect = realtime.onReconnect(() => qc.invalidateQueries({ queryKey: key }));
    return () => {
      unsub();
      unReconnect();
      timers.forEach(clearTimeout);
      timers.clear();
      setTyping([]);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [channelId, me?.id]);

  const messages = query.data?.pages.flat() ?? [];

  async function send(content: string, replyTo?: string, uploads: string[] = []) {
    const msg = await api<Message>(`/channels/${channelId}/messages`, {
      method: "POST",
      body: { content, reply_to_id: replyTo, upload_ids: uploads },
    });
    qc.setQueryData<Pages>(key, (d) => upsert(d, msg));
  }

  async function edit(id: string, content: string) {
    const msg = await api<Message>(`/messages/${id}`, { method: "PATCH", body: { content } });
    qc.setQueryData<Pages>(key, (d) => upsert(d, msg));
  }

  async function del(id: string) {
    await api(`/messages/${id}`, { method: "DELETE" });
    qc.setQueryData<Pages>(key, (d) => remove(d, id));
  }

  return { query, messages, typing, send, edit, del };
}
