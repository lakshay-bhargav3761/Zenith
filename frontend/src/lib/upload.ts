import { api, get, post, del } from "./api";
import type { Resource } from "./types";

interface InitOut { upload_id: string; chunk_size: number; total_parts: number; received_parts: number[] }

const KEY = "zenith-uploads";
const fileKey = (f: File, folder: string | null) => `${f.name}|${f.size}|${f.lastModified}|${folder ?? ""}`;

function readStore(): Record<string, string> {
  try {
    return JSON.parse(localStorage.getItem(KEY) || "{}");
  } catch {
    return {};
  }
}
/** Read, change and write in one step: several files upload at once, and each must keep the others' records. */
function remember(key: string, uploadId: string | null) {
  const s = readStore();
  if (uploadId) s[key] = uploadId;
  else delete s[key];
  localStorage.setItem(KEY, JSON.stringify(s));
}

/** Upload ids this browser started and can resume when the same file is chosen again. */
export function resumableIds(): Set<string> {
  return new Set(Object.values(readStore()));
}
export function forgetUpload(uploadId: string) {
  for (const [k, id] of Object.entries(readStore())) if (id === uploadId) remember(k, null);
}

export interface UploadHandle {
  promise: Promise<Resource>;
  cancel: () => void;
}

/**
 * Chunked, resumable upload. If the same file was partly uploaded earlier (same name, size, modified
 * time and folder), the server's list of received parts is used to skip what already arrived.
 * Each part is retried up to three times with backoff.
 */
export function uploadFile(file: File, folderId: string | null, onProgress: (fraction: number) => void): UploadHandle {
  const ctrl = new AbortController();
  let uploadId: string | null = null;
  const k = fileKey(file, folderId);

  const run = async (): Promise<Resource> => {
    let info: InitOut | null = null;
    const earlier = readStore()[k];
    if (earlier) {
      try {
        const s = await get<InitOut & { status: string }>(`/resources/uploads/${earlier}`);
        if (s.status === "active") info = s;
      } catch {
        /* expired or gone: start fresh */
      }
    }
    if (!info) {
      info = await post<InitOut>("/resources/uploads", { filename: file.name, size_bytes: file.size, mime_type: file.type, folder_id: folderId });
      remember(k, info.upload_id);
    }
    uploadId = info.upload_id;
    const done = new Set(info.received_parts);
    const total = info.total_parts;
    onProgress(done.size / total);
    for (let part = 0; part < total; part++) {
      if (done.has(part)) continue;
      const blob = file.slice(part * info.chunk_size, Math.min(file.size, (part + 1) * info.chunk_size));
      for (let attempt = 0; ; attempt++) {
        if (ctrl.signal.aborted) throw new DOMException("Upload cancelled", "AbortError");
        try {
          await api(`/resources/uploads/${uploadId}/parts/${part}`, { method: "PUT", body: blob, signal: ctrl.signal, headers: { "Content-Type": "application/octet-stream" } });
          break;
        } catch (e) {
          const status = (e as { status?: number }).status;
          if (ctrl.signal.aborted || (status && status < 500 && status !== 429) || attempt >= 2) throw e;
          await new Promise((r) => setTimeout(r, 800 * 2 ** attempt));
        }
      }
      done.add(part);
      onProgress(done.size / total);
    }
    const res = await post<Resource>(`/resources/uploads/${uploadId}/complete`);
    remember(k, null);
    return res;
  };

  return {
    promise: run(),
    cancel: () => {
      ctrl.abort();
      if (uploadId) {
        del(`/resources/uploads/${uploadId}`).catch(() => undefined);
        remember(k, null);
      }
    },
  };
}
