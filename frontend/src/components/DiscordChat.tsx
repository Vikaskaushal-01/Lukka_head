import { useQueryClient } from "@tanstack/react-query";
import { BarChart3, CircleDot, Pencil, Reply, X } from "lucide-react";
import { type FormEvent, type KeyboardEvent, useEffect, useMemo, useRef, useState } from "react";
import { useDiscordMessages, useIntegrationKeys } from "@/hooks/integrations";
import { MAX_FILES, MAX_FILE_SIZE } from "@/hooks/useUploads";
import { api } from "@/lib/api";
import { formatDay, formatTime } from "@/lib/format";
import type { DiscordChannel, DiscordMessage, DiscordPoll } from "@/lib/types";
import { IntegrationErrorView } from "./ConnectionsBar";
import { AttachButton, PendingFiles } from "./Files";
import { Avatar, ConfirmButton, ErrorText, Md, Modal, Spinner } from "./ui";

const PAGE = 50;
const older = (a: string, b: string) => BigInt(a) < BigInt(b);

export interface ChatProps {
  draft: string;
  setDraft: (text: string) => void;
  /** Absent when GitHub isn't connected. */
  onMakeIssue: ((message: DiscordMessage) => void) | null;
}

/** Joins the live latest page with history loaded so far. The live page wins where both cover a message. */
function useHistory(url: string, live: DiscordMessage[] | undefined) {
  const [seen, setSeen] = useState<DiscordMessage[]>([]);
  const [atStart, setAtStart] = useState(false);
  const [loading, setLoading] = useState(false);

  // Remember live messages, because they scroll out of the latest page as new ones come in.
  useEffect(() => {
    if (live?.length) setSeen((old) => [...old.filter((m) => older(m.id, live[0].id)), ...live]);
  }, [live]);

  const messages = useMemo(() => {
    if (!live?.length) return live;
    return [...seen.filter((m) => older(m.id, live[0].id)), ...live];
  }, [seen, live]);

  async function loadOlder() {
    const first = messages?.[0];
    if (!first) return;
    setLoading(true);
    try {
      const page = await api<DiscordMessage[]>(url, { query: { before: first.id } });
      setSeen((old) => [...page, ...old]);
      setAtStart(page.length < PAGE);
    } finally {
      setLoading(false);
    }
  }

  const forget = (id: string) => setSeen((old) => old.filter((m) => m.id !== id));
  const hasOlder = !atStart && (messages?.length ?? 0) >= PAGE;
  return { messages, loadOlder, hasOlder, loading, forget };
}

export function DiscordChat({ guildId, channel, draft, setDraft, onMakeIssue }: ChatProps & { guildId: string; channel: DiscordChannel }) {
  const qc = useQueryClient();
  const keys = useIntegrationKeys();
  const base = `/discord/guilds/${guildId}/channels/${channel.id}`;
  const { data, error } = useDiscordMessages(guildId, channel.id);
  const { messages, loadOlder, hasOlder, loading, forget } = useHistory(`${base}/messages`, data);
  const [replyTo, setReplyTo] = useState<DiscordMessage | null>(null);
  const [actionError, setActionError] = useState<unknown>(null);
  const [sending, setSending] = useState(false);
  const [polling, setPolling] = useState(false);
  const [files, setFiles] = useState<File[]>([]);
  const scroller = useRef<HTMLDivElement>(null);
  const atBottom = useRef(true);
  const lastId = messages?.at(-1)?.id;
  const refresh = () => qc.invalidateQueries({ queryKey: keys.messages(channel.id) });

  // Follow new messages, unless the reader has scrolled up.
  useEffect(() => {
    if (atBottom.current && scroller.current) scroller.current.scrollTop = scroller.current.scrollHeight;
  }, [lastId]);

  async function showOlder() {
    const el = scroller.current;
    const fromBottom = el ? el.scrollHeight - el.scrollTop : 0;
    try {
      await loadOlder();
      // Keep the reader where they were, now that there is more above.
      requestAnimationFrame(() => el && (el.scrollTop = el.scrollHeight - fromBottom));
    } catch (err) {
      setActionError(err);
    }
  }

  async function send(e?: FormEvent) {
    e?.preventDefault();
    const content = draft.trim();
    if ((!content && !files.length) || sending) return;
    setSending(true);
    setActionError(null);
    try {
      if (files.length) {
        const form = new FormData();
        files.forEach((f) => form.append("files", f));
        form.append("content", content);
        if (replyTo) form.append("reply_to", replyTo.id);
        await api(`${base}/files`, { method: "POST", body: form });
      } else {
        await api(`${base}/messages`, { method: "POST", body: { content, reply_to: replyTo?.id } });
      }
      setDraft("");
      setFiles([]);
      setReplyTo(null);
      atBottom.current = true;
      void refresh();
    } catch (err) {
      setActionError(err);
    } finally {
      setSending(false);
    }
  }

  function pick(list: FileList) {
    if (!channel.can_attach) return;
    const next = [...files, ...list];
    if (next.length > MAX_FILES) setActionError(new Error(`You can send up to ${MAX_FILES} files at once.`));
    else if (next.some((f) => f.size > MAX_FILE_SIZE)) setActionError(new Error("Files can be up to 8 MB."));
    else if (next.reduce((n, f) => n + f.size, 0) > 25 * 1024 * 1024) setActionError(new Error("Files can be up to 25 MB together."));
    else {
      setActionError(null);
      setFiles(next);
    }
  }

  async function remove(m: DiscordMessage) {
    setActionError(null);
    try {
      await api(`${base}/messages/${m.id}`, { method: "DELETE" });
      forget(m.id);
      await refresh();
    } catch (err) {
      setActionError(err);
    }
  }

  function onKeyDown(e: KeyboardEvent) {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      void send();
    }
  }

  return (
    <>
      <div
        ref={scroller}
        className="min-h-0 flex-1 overflow-y-auto p-4"
        onScroll={(e) => {
          const el = e.currentTarget;
          atBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40;
        }}
      >
        {hasOlder && <button className="btn-ghost mx-auto mb-2 flex" disabled={loading} onClick={showOlder}>{loading ? "Loading…" : "Load earlier messages"}</button>}
        {error && !messages ? (
          <IntegrationErrorView error={error} provider="discord" />
        ) : !messages ? (
          <Spinner />
        ) : !messages.length ? (
          <p className="text-sm text-faint">No messages in {channel.name} yet.</p>
        ) : (
          messages.map((m) => (
            <MessageRow
              key={m.id}
              message={m}
              url={`${base}/messages/${m.id}`}
              onReply={channel.can_send ? () => setReplyTo(m) : null}
              onMakeIssue={onMakeIssue && (() => onMakeIssue(m))}
              onDelete={() => remove(m)}
              onEdited={refresh}
            />
          ))
        )}
      </div>
      <form onSubmit={send} className="border-t border-line p-3">
        <ErrorText error={actionError} />
        {replyTo && (
          <p className="mb-2 flex items-center gap-2 text-xs text-muted">
            <span className="min-w-0 flex-1 truncate">Replying to {replyTo.author}: {replyTo.content}</span>
            <button type="button" className="btn-ghost p-1" aria-label="Cancel reply" onClick={() => setReplyTo(null)}><X size={14} /></button>
          </p>
        )}
        <PendingFiles files={files.map((f, i) => ({ key: String(i), name: f.name, size: f.size }))} onRemove={(key) => setFiles(files.filter((_, i) => String(i) !== key))} />
        <div className="flex items-end gap-2">
          {channel.can_attach && <AttachButton onPick={pick} />}
          {channel.can_poll && (
            <button type="button" className="btn-ghost p-2" title="Start a poll" aria-label="Start a poll" onClick={() => setPolling(true)}><BarChart3 size={18} /></button>
          )}
          <textarea
            className="input resize-none"
            rows={draft.includes("\n") ? 3 : 1}
            maxLength={1900}
            aria-label={`Message ${channel.name}`}
            placeholder={channel.can_send ? `Message ${channel.name}` : "You can't send messages here"}
            disabled={!channel.can_send}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={onKeyDown}
            onPaste={(e) => e.clipboardData.files.length && pick(e.clipboardData.files)}
          />
          <button className="btn-primary" disabled={!channel.can_send || sending || (!draft.trim() && !files.length)}>Send</button>
        </div>
      </form>
      {polling && <PollModal url={`${base}/polls`} onClose={() => setPolling(false)} onCreated={() => { setPolling(false); void refresh(); }} />}
    </>
  );
}

interface RowProps {
  message: DiscordMessage;
  url: string;
  onReply: (() => void) | null;
  onMakeIssue: (() => void) | null;
  onDelete: () => void;
  onEdited: () => void;
}

function MessageRow({ message: m, url, onReply, onMakeIssue, onDelete, onEdited }: RowProps) {
  const [editing, setEditing] = useState(false);
  return (
    <article className="group flex gap-3 py-2">
      <Avatar user={{ username: m.author, display_name: m.author, avatar_url: m.avatar_url }} size={32} />
      <div className="min-w-0 flex-1">
        {m.reply_to && <p className="truncate text-xs text-faint">Replying to {m.reply_to.author}: {m.reply_to.content}</p>}
        <p className="text-xs text-faint">
          <b className="mr-2 text-sm text-ink">{m.author}</b>
          {formatDay(m.created_at)} {formatTime(m.created_at)}{m.edited && " (edited)"}
        </p>
        {editing ? (
          <EditForm url={url} text={m.my_text ?? ""} onDone={(changed) => { setEditing(false); if (changed) onEdited(); }} />
        ) : (
          m.content && <Md compact>{m.content}</Md>
        )}
        {m.poll && <PollView poll={m.poll} url={m.url} />}
        {m.attachments.map((a) => (
          <a key={a.url} href={a.url} target="_blank" rel="noreferrer" className="mt-1 block w-fit max-w-full truncate text-sm text-accent hover:underline">
            {a.is_image ? <img src={a.url} alt={a.name} loading="lazy" className="max-h-60 max-w-full rounded-md" /> : a.name}
          </a>
        ))}
        {m.reactions.length > 0 && (
          <p className="mt-1 flex flex-wrap gap-1">
            {m.reactions.map((r, i) => (
              <span key={i} className="flex items-center gap-1 rounded bg-raised px-1.5 py-0.5 text-xs">
                {r.image_url ? <img src={r.image_url} alt={r.name} className="h-4 w-4" /> : r.name} {r.count}
              </span>
            ))}
          </p>
        )}
      </div>
      <div className="flex items-start self-start opacity-0 group-focus-within:opacity-100 group-hover:opacity-100 [@media(hover:none)]:opacity-100">
        {onReply && <button className="btn-ghost p-1.5" title="Reply" aria-label={`Reply to ${m.author}`} onClick={onReply}><Reply size={15} /></button>}
        {onMakeIssue && <button className="btn-ghost p-1.5" title="Create GitHub issue" aria-label="Create GitHub issue from this message" onClick={onMakeIssue}><CircleDot size={15} /></button>}
        {m.my_text !== null && !m.poll && <button className="btn-ghost p-1.5" title="Edit" aria-label="Edit message" onClick={() => setEditing(true)}><Pencil size={15} /></button>}
        {m.my_text !== null && <ConfirmButton className="btn-ghost p-1.5 text-xs" confirm="Delete message" onConfirm={onDelete}>Delete</ConfirmButton>}
      </div>
    </article>
  );
}

function EditForm({ url, text, onDone }: { url: string; text: string; onDone: (changed: boolean) => void }) {
  const [value, setValue] = useState(text);
  const [error, setError] = useState<unknown>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    try {
      await api(url, { method: "PATCH", body: { content: value } });
      onDone(true);
    } catch (err) {
      setError(err);
    }
  }

  return (
    <form onSubmit={submit} className="mt-1 space-y-2">
      <textarea className="input" rows={2} maxLength={1900} autoFocus aria-label="Edit message" value={value} onChange={(e) => setValue(e.target.value)} onKeyDown={(e) => e.key === "Escape" && onDone(false)} />
      <ErrorText error={error} />
      <div className="flex gap-2">
        <button className="btn-primary py-1" disabled={!value.trim()}>Save</button>
        <button type="button" className="btn-ghost py-1" onClick={() => onDone(false)}>Cancel</button>
      </div>
    </form>
  );
}

function PollView({ poll, url }: { poll: DiscordPoll; url: string }) {
  const total = poll.answers.reduce((n, a) => n + a.votes, 0);
  const ended = poll.is_final || (poll.ends_at !== null && new Date(poll.ends_at) < new Date());
  return (
    <div className="mt-1 max-w-md rounded-md border border-line p-3 text-sm">
      <p className="font-semibold">{poll.question}</p>
      <ul className="my-2 space-y-2">
        {poll.answers.map((a, i) => (
          <li key={i}>
            <div className="flex justify-between gap-2"><span className="break-words">{a.text}</span><span className="shrink-0 text-muted">{a.votes}</span></div>
            <div className="mt-1 h-1.5 rounded-full bg-raised" aria-hidden><div className="h-full rounded-full bg-accent" style={{ width: total ? `${(a.votes / total) * 100}%` : 0 }} /></div>
          </li>
        ))}
      </ul>
      <p className="text-xs text-faint">
        {total} vote{total === 1 ? "" : "s"}. {ended ? "Poll ended." : <a className="text-accent hover:underline" href={url} target="_blank" rel="noreferrer">Vote in Discord</a>}
      </p>
    </div>
  );
}

const DURATIONS = [[1, "1 hour"], [4, "4 hours"], [8, "8 hours"], [24, "1 day"], [72, "3 days"], [168, "1 week"]] as const;

function PollModal({ url, onClose, onCreated }: { url: string; onClose: () => void; onCreated: () => void }) {
  const [question, setQuestion] = useState("");
  const [answers, setAnswers] = useState(["", ""]);
  const [hours, setHours] = useState(24);
  const [multiselect, setMultiselect] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api(url, { method: "POST", body: { question: question.trim(), answers: answers.map((a) => a.trim()).filter(Boolean), hours, multiselect } });
      onCreated();
    } catch (err) {
      setError(err);
      setBusy(false);
    }
  }

  const ready = question.trim() && answers.filter((a) => a.trim()).length >= 2;
  return (
    <Modal title="Start a poll" onClose={onClose}>
      <form onSubmit={submit} className="space-y-4">
        <div><label className="label" htmlFor="poll-q">Question</label><input id="poll-q" className="input" autoFocus required maxLength={300} value={question} onChange={(e) => setQuestion(e.target.value)} /></div>
        <fieldset className="space-y-2">
          <legend className="label">Answers</legend>
          {answers.map((a, i) => (
            <input key={i} className="input" maxLength={55} aria-label={`Answer ${i + 1}`} value={a} onChange={(e) => setAnswers(answers.map((old, j) => (j === i ? e.target.value : old)))} />
          ))}
          {answers.length < 10 && <button type="button" className="btn-ghost" onClick={() => setAnswers([...answers, ""])}>Add answer</button>}
        </fieldset>
        <div>
          <label className="label" htmlFor="poll-h">Open for</label>
          <select id="poll-h" className="input" value={hours} onChange={(e) => setHours(Number(e.target.value))}>{DURATIONS.map(([h, label]) => <option key={h} value={h}>{label}</option>)}</select>
        </div>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={multiselect} onChange={(e) => setMultiselect(e.target.checked)} /> People can pick more than one answer</label>
        <ErrorText error={error} />
        <div className="flex justify-end gap-2">
          <button type="button" className="btn-ghost" onClick={onClose}>Cancel</button>
          <button className="btn-primary" disabled={busy || !ready}>Start poll</button>
        </div>
      </form>
    </Modal>
  );
}
