import { useRef, useState } from "react";
import { api } from "@/lib/api";
import type { Attachment } from "@/lib/types";

// The server enforces these too (services/files.py).
export const MAX_FILES = 5;
export const MAX_FILE_SIZE = 8 * 1024 * 1024;

export interface PendingFile {
  key: string;
  name: string;
  size: number;
  error?: string;
  uploading?: boolean;
  id?: string;
}

/** Uploads files as soon as they are picked, so sending the message is instant. */
export function useUploads() {
  const [files, setFiles] = useState<PendingFile[]>([]);
  const next = useRef(0);

  const patch = (key: string, change: Partial<PendingFile>) =>
    setFiles((all) => all.map((f) => (f.key === key ? { ...f, ...change } : f)));

  function add(list: FileList) {
    for (const file of [...list].slice(0, MAX_FILES - files.length)) {
      const key = String(next.current++);
      const tooBig = file.size > MAX_FILE_SIZE;
      setFiles((all) => [...all, { key, name: file.name, size: file.size, uploading: !tooBig, error: tooBig ? "Files can be up to 8 MB" : undefined }]);
      if (tooBig) continue;
      const form = new FormData();
      form.append("file", file);
      api<Attachment>("/uploads", { method: "POST", body: form }).then(
        (a) => patch(key, { id: a.id, uploading: false }),
        (err: Error) => patch(key, { error: err.message, uploading: false }),
      );
    }
  }

  return {
    files,
    add,
    remove: (key: string) => setFiles((all) => all.filter((f) => f.key !== key)),
    clear: () => setFiles([]),
    ids: files.flatMap((f) => f.id ?? []),
    busy: files.some((f) => f.uploading),
  };
}
