import clsx from "clsx";
import { X } from "lucide-react";
import { type ReactNode, useEffect, useState } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { UserPublic } from "@/lib/types";

const AVATAR_COLORS = ["#6366f1", "#0ea5e9", "#14b8a6", "#f59e0b", "#ec4899", "#8b5cf6", "#22c55e"];

function colorFor(seed: string): string {
  let h = 0;
  for (const c of seed) h = (h * 31 + c.charCodeAt(0)) | 0;
  return AVATAR_COLORS[Math.abs(h) % AVATAR_COLORS.length];
}

export function Avatar({ user, size = 40 }: { user: Pick<UserPublic, "username" | "display_name" | "avatar_url">; size?: number }) {
  if (user.avatar_url) {
    return <img src={user.avatar_url} alt="" width={size} height={size} className="shrink-0 rounded-full object-cover" style={{ width: size, height: size }} />;
  }
  return (
    <div
      aria-hidden
      className="flex shrink-0 items-center justify-center rounded-full font-semibold text-white select-none"
      style={{ width: size, height: size, background: colorFor(user.username), fontSize: size * 0.4 }}
    >
      {(user.display_name || user.username).slice(0, 1).toUpperCase()}
    </div>
  );
}

export function CommunityIcon({ name, iconUrl, size = 48, className }: { name: string; iconUrl?: string | null; size?: number; className?: string }) {
  const initials = name
    .split(/\s+/)
    .map((w) => w[0])
    .join("")
    .slice(0, 3)
    .toUpperCase();
  if (iconUrl) return <img src={iconUrl} alt="" className={clsx("object-cover", className)} style={{ width: size, height: size }} />;
  return (
    <div className={clsx("flex items-center justify-center font-semibold text-white", className)} style={{ width: size, height: size, background: colorFor(name), fontSize: size * 0.32 }}>
      {initials}
    </div>
  );
}

export function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm" onMouseDown={onClose}>
      <div role="dialog" aria-modal aria-label={title} className="card w-full max-w-md p-6 shadow-2xl" onMouseDown={(e) => e.stopPropagation()}>
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-lg font-semibold">{title}</h2>
          <button className="btn-ghost p-1.5" onClick={onClose} aria-label="Close">
            <X size={18} />
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}

export function Md({ children, compact }: { children: string; compact?: boolean }) {
  return (
    <div className={clsx("prose-dev break-words", compact && "prose-compact")}>
      <Markdown remarkPlugins={[remarkGfm]} components={{ a: (p) => <a {...p} target="_blank" rel="noreferrer noopener" /> }}>
        {children}
      </Markdown>
    </div>
  );
}

export function Spinner({ className }: { className?: string }) {
  return <div className={clsx("h-5 w-5 animate-spin rounded-full border-2 border-line border-t-accent", className)} />;
}

export function ErrorText({ error }: { error: unknown }) {
  if (!error) return null;
  return <p className="text-sm text-danger">{error instanceof Error ? error.message : String(error)}</p>;
}

export function Empty({ icon, title, children }: { icon: ReactNode; title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 px-6 py-16 text-center">
      <div className="mb-2 text-faint">{icon}</div>
      <p className="font-semibold">{title}</p>
      {children && <div className="max-w-sm text-sm text-muted">{children}</div>}
    </div>
  );
}

export function RoleBadge({ role }: { role: string }) {
  if (role === "member") return null;
  const styles: Record<string, string> = {
    owner: "bg-amber-500/15 text-amber-400",
    admin: "bg-rose-500/15 text-rose-400",
    moderator: "bg-sky-500/15 text-sky-400",
  };
  return <span className={clsx("rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase", styles[role])}>{role}</span>;
}

/** For actions that can't be undone: the first click asks, the second does it. */
export function ConfirmButton({ children, confirm, onConfirm, className = "btn-ghost", disabled }: { children: ReactNode; confirm: string; onConfirm: () => void; className?: string; disabled?: boolean }) {
  const [asking, setAsking] = useState(false);
  if (!asking) return <button type="button" className={className} disabled={disabled} onClick={() => setAsking(true)}>{children}</button>;
  return (
    <span className="inline-flex items-center gap-1">
      <button type="button" autoFocus className="btn-danger" disabled={disabled} onClick={() => { setAsking(false); onConfirm(); }}>{confirm}</button>
      <button type="button" className="btn-ghost" onClick={() => setAsking(false)}>Cancel</button>
    </span>
  );
}
