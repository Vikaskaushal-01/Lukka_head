import { FileText, Paperclip, X } from "lucide-react";
import { useRef } from "react";
import type { PendingFile } from "@/hooks/useUploads";
import { formatSize } from "@/lib/format";
import type { Attachment } from "@/lib/types";

export function AttachButton({ onPick }: { onPick: (files: FileList) => void }) {
  const input = useRef<HTMLInputElement>(null);
  return (
    <>
      <button type="button" className="btn-ghost p-1.5" title="Attach files" aria-label="Attach files" onClick={() => input.current?.click()}>
        <Paperclip size={18} />
      </button>
      <input
        ref={input}
        type="file"
        multiple
        hidden
        onChange={(e) => {
          if (e.target.files?.length) onPick(e.target.files);
          e.target.value = ""; // so the same file can be picked again
        }}
      />
    </>
  );
}

export function PendingFiles({ files, onRemove }: { files: PendingFile[]; onRemove: (key: string) => void }) {
  if (!files.length) return null;
  return (
    <ul className="mb-2 flex flex-wrap gap-2">
      {files.map((f) => (
        <li key={f.key} className="flex max-w-full items-center gap-2 rounded-md border border-line bg-panel px-2 py-1 text-xs">
          <span className="truncate">{f.name}</span>
          <span className={f.error ? "text-danger" : "shrink-0 text-faint"}>{f.error ?? (f.uploading ? "Uploading…" : formatSize(f.size))}</span>
          <button type="button" aria-label={`Remove ${f.name}`} className="text-muted hover:text-ink" onClick={() => onRemove(f.key)}><X size={14} /></button>
        </li>
      ))}
    </ul>
  );
}

export function Attachments({ items }: { items: Attachment[] }) {
  return items.map((a) =>
    a.content_type.startsWith("image/") ? (
      <a key={a.id} href={a.url} target="_blank" rel="noreferrer" className="mt-1 block w-fit">
        <img src={a.url} alt={a.filename} loading="lazy" className="max-h-72 max-w-full rounded-md" />
      </a>
    ) : (
      <a key={a.id} href={a.url} download={a.filename} className="mt-1 flex w-fit max-w-full items-center gap-2 rounded-md border border-line bg-panel px-3 py-2 text-sm hover:border-accent/60">
        <FileText size={16} className="shrink-0 text-muted" />
        <span className="truncate">{a.filename}</span>
        <span className="shrink-0 text-xs text-faint">{formatSize(a.size)}</span>
      </a>
    ),
  );
}
