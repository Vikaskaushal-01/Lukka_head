import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { ArrowLeft, MessageCircle } from "lucide-react";
import { type FormEvent, useState } from "react";
import { Link, NavLink, useNavigate, useParams } from "react-router-dom";
import { ChatView } from "@/components/ChatView";
import { Avatar, Empty, ErrorText, Spinner } from "@/components/ui";
import { useConversations, useUnread } from "@/hooks/queries";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { Conversation } from "@/lib/types";

export function MessagesPage() {
  const { channelId } = useParams();
  const me = useAuth((s) => s.user);
  const navigate = useNavigate();
  const { data: conversations, error } = useConversations();
  const { data: unread } = useUnread();
  const [name, setName] = useState("");
  const [startError, setStartError] = useState<unknown>(null);

  async function start(e: FormEvent) {
    e.preventDefault();
    setStartError(null);
    try {
      const c = await api<Conversation>("/direct", { method: "POST", body: { username: name.trim().replace(/^@/, "") } });
      setName("");
      navigate(`/messages/${c.channel_id}`);
    } catch (err) {
      setStartError(err);
    }
  }

  return (
    <>
      <aside className={clsx("w-full shrink-0 flex-col bg-panel md:flex md:w-72", channelId ? "hidden" : "flex")}>
        <h1 className="border-b border-line px-4 py-3 font-semibold">Messages</h1>
        <form onSubmit={start} className="p-2">
          <input className="input" aria-label="Message someone by username" placeholder="Username to message, then Enter" required value={name} onChange={(e) => setName(e.target.value)} />
          <ErrorText error={startError} />
        </form>
        <nav className="flex-1 space-y-0.5 overflow-y-auto p-2">
          {!conversations && (error ? <ErrorText error={error} /> : <Spinner />)}
          {conversations?.length === 0 && <p className="px-2 text-sm text-faint">No conversations yet.</p>}
          {conversations?.map((c) => {
            const isUnread = unread?.direct.includes(c.channel_id);
            return (
              <NavLink key={c.channel_id} to={`/messages/${c.channel_id}`} className={({ isActive }) => clsx("flex items-center gap-3 rounded-md px-2 py-2", isActive ? "bg-raised" : "hover:bg-raised/60")}>
                <Avatar user={c.user} size={36} />
                <div className="min-w-0 flex-1">
                  <p className={clsx("truncate text-sm", isUnread && "font-semibold")}>{c.user.display_name}</p>
                  <p className="truncate text-xs text-faint">{c.last_message?.author.id === me?.id && "You: "}{c.last_message?.content || "Sent a file"}</p>
                </div>
                {isUnread && <span role="img" aria-label="unread" className="h-2 w-2 rounded-full bg-accent" />}
              </NavLink>
            );
          })}
        </nav>
      </aside>
      <section className={clsx("min-w-0 flex-1 flex-col bg-surface md:flex", channelId ? "flex" : "hidden")}>
        {channelId ? <OpenConversation key={channelId} channelId={channelId} /> : <Empty icon={<MessageCircle size={40} />} title="Pick a conversation">Or type a username to start one.</Empty>}
      </section>
    </>
  );
}

function OpenConversation({ channelId }: { channelId: string }) {
  const { data: c, error } = useQuery({ queryKey: ["conversation", channelId], queryFn: () => api<Conversation>(`/direct/${channelId}`) });
  if (!c) return <div className="p-6">{error ? <ErrorText error={error} /> : <Spinner />}</div>;
  return (
    <>
      <header className="flex h-12 shrink-0 items-center gap-3 border-b border-line px-4">
        <Link to="/messages" className="btn-ghost p-1 md:hidden" aria-label="Back to conversations"><ArrowLeft size={18} /></Link>
        <Avatar user={c.user} size={28} />
        <Link to={`/u/${c.user.username}`} className="font-semibold hover:underline">{c.user.display_name}</Link>
      </header>
      <ChatView channelId={channelId} kind="direct" placeholder={`Message ${c.user.display_name}`} canWrite={c.can_write} canModerate={false} readOnlyReason="You can't message this person." emptyTitle={`Say hello to ${c.user.display_name}`} />
    </>
  );
}
