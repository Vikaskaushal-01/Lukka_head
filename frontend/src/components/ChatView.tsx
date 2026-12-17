import clsx from "clsx";
import { Hash, Megaphone, MessagesSquare, Pencil, Trash2 } from "lucide-react";
import { type FormEvent, type KeyboardEvent, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useMessages } from "@/hooks/useMessages";
import { useAuth } from "@/lib/auth";
import { formatDay, formatTime } from "@/lib/format";
import { realtime } from "@/lib/realtime";
import type { Message } from "@/lib/types";
import { Avatar, Empty, ErrorText, Md, Spinner } from "./ui";

const GROUP_WINDOW_MS = 5 * 60 * 1000;

interface Props {
  channelId: string;
  placeholder: string;
  canWrite: boolean;
  canModerate: boolean;
  readOnlyReason?: string;
  emptyTitle?: string;
  kind?: "text" | "announcement" | "thread";
}

export function ChatView({ channelId, placeholder, canWrite, canModerate, readOnlyReason, emptyTitle, kind = "text" }: Props) {
  const me = useAuth((s) => s.user);
  const { query, messages, typing, send, edit, del } = useMessages(channelId, me);
  const [draft, setDraft] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const lastTyping = useRef(0);

  async function submit(e?: FormEvent) {
    e?.preventDefault();
    const content = draft.trim();
    if (!content) return;
    setDraft("");
    setError(null);
    try {
      await send(content);
    } catch (err) {
      setDraft(content);
      setError(err);
    }
  }

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      void submit();
    }
  }

  function onChange(value: string) {
    setDraft(value);
    const now = Date.now();
    if (value && now - lastTyping.current > 3000) {
      lastTyping.current = now;
      realtime.typing(channelId);
    }
  }

  const Icon = kind === "announcement" ? Megaphone : kind === "thread" ? MessagesSquare : Hash;

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      {/* column-reverse keeps the view pinned to the newest message */}
      <div className="flex min-h-0 flex-1 flex-col-reverse overflow-y-auto px-4 py-4">
        {query.isPending ? (
          <div className="flex flex-1 items-center justify-center">
            <Spinner />
          </div>
        ) : messages.length === 0 ? (
          <Empty icon={<Icon size={40} />} title={emptyTitle ?? "No messages yet"}>
            Start the conversation.
          </Empty>
        ) : (
          messages.map((m, i) => {
            const older = messages[i + 1];
            const newDay = !older || new Date(older.created_at).toDateString() !== new Date(m.created_at).toDateString();
            const grouped =
              !newDay &&
              older.author.id === m.author.id &&
              new Date(m.created_at).getTime() - new Date(older.created_at).getTime() < GROUP_WINDOW_MS;
            return (
              <div key={m.id}>
                {newDay && <DayDivider iso={m.created_at} />}
                <MessageRow
                  message={m}
                  grouped={grouped}
                  mine={m.author.id === me?.id}
                  canModerate={canModerate}
                  editing={editing === m.id}
                  onEdit={() => setEditing(m.id)}
                  onCancelEdit={() => setEditing(null)}
                  onSaveEdit={async (content) => {
                    await edit(m.id, content);
                    setEditing(null);
                  }}
                  onDelete={() => del(m.id)}
                />
              </div>
            );
          })
        )}
        {query.hasNextPage && (
          <div className="flex justify-center py-3">
            <button className="btn-ghost text-xs" onClick={() => query.fetchNextPage()} disabled={query.isFetchingNextPage}>
              {query.isFetchingNextPage ? "Loading…" : "Load older messages"}
            </button>
          </div>
        )}
      </div>

      <div className="px-4 pb-4">
        <ErrorText error={error} />
        {canWrite ? (
          <form onSubmit={submit} className="rounded-lg bg-raised px-4 py-2.5">
            <textarea
              value={draft}
              onChange={(e) => onChange(e.target.value)}
              onKeyDown={onKeyDown}
              placeholder={placeholder}
              rows={Math.min(8, draft.split("\n").length)}
              maxLength={4000}
              className="w-full resize-none bg-transparent text-sm outline-none placeholder:text-faint"
              aria-label="Message"
            />
          </form>
        ) : (
          <div className="rounded-lg bg-raised px-4 py-3 text-sm text-faint">{readOnlyReason}</div>
        )}
        <div className="h-5 pt-1 text-xs text-muted">
          {typing.length > 0 && (
            <span>
              <b>{typing.map((u) => u.display_name).join(", ")}</b> {typing.length === 1 ? "is" : "are"} typing…
            </span>
          )}
        </div>
      </div>
    </div>
  );
}

function DayDivider({ iso }: { iso: string }) {
  return (
    <div className="my-4 flex items-center gap-3 text-xs font-semibold text-faint">
      <div className="h-px flex-1 bg-line" />
      {formatDay(iso)}
      <div className="h-px flex-1 bg-line" />
    </div>
  );
}

interface RowProps {
  message: Message;
  grouped: boolean;
  mine: boolean;
  canModerate: boolean;
  editing: boolean;
  onEdit: () => void;
  onCancelEdit: () => void;
  onSaveEdit: (content: string) => Promise<void>;
  onDelete: () => void;
}

function MessageRow({ message: m, grouped, mine, canModerate, editing, onEdit, onCancelEdit, onSaveEdit, onDelete }: RowProps) {
  const [value, setValue] = useState(m.content);
  return (
    <div className={clsx("group relative -mx-4 flex gap-3 px-4 hover:bg-surface/60", grouped ? "py-0.5" : "mt-3 pt-1 pb-0.5")}>
      <div className="w-10 shrink-0">
        {!grouped && (
          <Link to={`/u/${m.author.username}`}>
            <Avatar user={m.author} />
          </Link>
        )}
      </div>
      <div className="min-w-0 flex-1">
        {!grouped && (
          <div className="flex items-baseline gap-2">
            <Link to={`/u/${m.author.username}`} className="text-sm font-semibold hover:underline">
              {m.author.display_name}
            </Link>
            <time className="text-xs text-faint" dateTime={m.created_at}>
              {formatDay(m.created_at)} {formatTime(m.created_at)}
            </time>
          </div>
        )}
        {editing ? (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void onSaveEdit(value.trim());
            }}
          >
            <textarea
              autoFocus
              className="input mt-1"
              value={value}
              onChange={(e) => setValue(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Escape") onCancelEdit();
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  if (value.trim()) void onSaveEdit(value.trim());
                }
              }}
            />
            <div className="mt-1 text-xs text-muted">
              Escape to{" "}
              <button type="button" className="text-accent" onClick={onCancelEdit}>
                cancel
              </button>{" "}
              · Enter to <button className="text-accent">save</button>
            </div>
          </form>
        ) : (
          <div className="text-sm">
            <Md compact>{m.content}</Md>
            {m.edited_at && <span className="text-[10px] text-faint"> (edited)</span>}
          </div>
        )}
      </div>
      {(mine || canModerate) && !editing && (
        <div className="absolute -top-3 right-4 hidden gap-0.5 rounded-md border border-line bg-panel p-0.5 shadow group-hover:flex">
          {mine && (
            <button className="btn-ghost p-1.5" onClick={onEdit} aria-label="Edit message">
              <Pencil size={14} />
            </button>
          )}
          <button className="btn-ghost p-1.5 hover:text-danger" onClick={onDelete} aria-label="Delete message">
            <Trash2 size={14} />
          </button>
        </div>
      )}
    </div>
  );
}
