export const getToken = () => localStorage.getItem("cs_token") || "";
export const setToken = (t: string) =>
  t ? localStorage.setItem("cs_token", t) : localStorage.removeItem("cs_token");
export const msg = (e: any): string => e?.message || "Terjadi kesalahan.";

export class ApiError extends Error {
  status: number;
  viaApp = true;      // false = the response came from a proxy/tunnel, not from the app
  offset?: number;    // server's upload offset (409 responses)
  timedOut = false;   // request exceeded its time limit (slow connection)
  constructor(m: string, s: number) { super(m); this.status = s; }
}

/** Human message that says WHO answered and with what status, so failures are diagnosable. */
function explain(status: number, data: any, viaApp: boolean): string {
  if (typeof data?.detail === "string") return data.detail;
  if (Array.isArray(data?.detail)) return "Input tidak valid. Periksa kembali isian Anda.";
  if (!viaApp) {
    return status === 413
      ? "Ditolak oleh jaringan/proxy karena ukuran permintaan terlalu besar (HTTP 413)."
      : `Ditolak oleh jaringan atau proxy sebelum sampai ke aplikasi (HTTP ${status}).`;
  }
  return `Kesalahan server (HTTP ${status}). Cek log server.`;
}

export async function api<T = any>(path: string, opts: { method?: string; body?: any } = {}): Promise<T> {
  let res: Response;
  try {
    res = await fetch("/api" + path, {
      method: opts.method || "GET",
      headers: { ...(opts.body ? { "Content-Type": "application/json" } : {}), Authorization: "Bearer " + getToken() },
      body: opts.body ? JSON.stringify(opts.body) : undefined,
    });
  } catch {
    throw new ApiError("Tidak bisa terhubung ke server.", 0);
  }
  const viaApp = res.headers.get("X-Clipper") === "1";
  // Only a 401 from the app itself means our token is bad; a proxy 401 must not log us out.
  if (res.status === 401 && viaApp && !path.startsWith("/auth/")) { setToken(""); location.reload(); }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const e = new ApiError(explain(res.status, data, viaApp), res.status);
    e.viaApp = viaApp;
    throw e;
  }
  return data as T;
}

// ---------- resumable chunked upload ----------
export type UploadOpts = {
  language: string; clip_seconds: number; max_clips: number; aspect: string;
  preset: string; blur_bg: boolean; whisper_model: string;
};

/** Android sometimes hands over names without an extension; derive it from the MIME type. */
export function guessName(file: File): string {
  if (/\.(mp4|mov|webm)$/i.test(file.name)) return file.name;
  const ext = ({ "video/mp4": ".mp4", "video/quicktime": ".mov", "video/webm": ".webm" } as Record<string, string>)[file.type] || "";
  return (file.name || "video") + ext;
}

const abortErr = () => new DOMException("Upload dibatalkan.", "AbortError");
const sleep = (ms: number, signal: AbortSignal) => new Promise<void>((res, rej) => {
  if (signal.aborted) return rej(abortErr());
  const t = setTimeout(res, ms);
  signal.addEventListener("abort", () => { clearTimeout(t); rej(abortErr()); }, { once: true });
});

function putChunk(id: string, offset: number, blob: Blob, signal: AbortSignal, onBytes: (n: number) => void): Promise<number> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("PUT", `/api/uploads/${id}?offset=${offset}`);
    xhr.setRequestHeader("Authorization", "Bearer " + getToken());
    xhr.setRequestHeader("Content-Type", "application/octet-stream");
    xhr.timeout = 120000;
    xhr.upload.onprogress = (e) => { if (e.lengthComputable) onBytes(e.loaded); };
    const onAbort = () => xhr.abort();
    signal.addEventListener("abort", onAbort, { once: true });
    const cleanup = () => signal.removeEventListener("abort", onAbort);
    xhr.onabort = () => { cleanup(); reject(abortErr()); };
    xhr.onerror = () => { cleanup(); reject(new ApiError("Koneksi terputus saat mengunggah.", 0)); };
    xhr.ontimeout = () => { cleanup(); const e = new ApiError("Koneksi terlalu lambat (timeout).", 0); e.timedOut = true; reject(e); };
    xhr.onload = () => {
      cleanup();
      let data: any = {};
      try { data = JSON.parse(xhr.responseText); } catch {}
      const viaApp = xhr.getResponseHeader("X-Clipper") === "1";
      if (xhr.status >= 200 && xhr.status < 300 && typeof data.offset === "number") return resolve(data.offset);
      const e = new ApiError(explain(xhr.status, data, viaApp), xhr.status);
      e.viaApp = viaApp;
      e.offset = data?.offset;
      reject(e);
    };
    xhr.send(blob);
  });
}

export async function uploadFile(
  file: File, opts: UploadOpts, onProgress: (frac: number, info: string) => void, signal: AbortSignal,
): Promise<any> {
  const init = await api("/uploads", { method: "POST", body: { filename: guessName(file), size: file.size, ...opts } });
  const id: string = init.upload_id;
  let offset: number = init.offset || 0;
  let chunk: number = init.chunk_size || 4 * 1024 * 1024;
  const MIN_CHUNK = 128 * 1024;
  let fails = 0;
  try {
    while (offset < file.size) {
      if (signal.aborted) throw abortErr();
      const base = offset;
      const end = Math.min(offset + chunk, file.size);
      try {
        offset = await putChunk(id, offset, file.slice(offset, end), signal, (n) => onProgress((base + n) / file.size, ""));
        fails = 0;
        onProgress(offset / file.size, "");
      } catch (e: any) {
        if (e?.name === "AbortError") throw e;
        if (e instanceof ApiError && e.status === 409 && typeof e.offset === "number") { offset = e.offset; continue; }
        if (e instanceof ApiError && e.viaApp && e.status >= 400 && e.status < 500) throw e;   // app said no: do not retry
        const proxyRejected = e instanceof ApiError && e.status > 0 && !e.viaApp;
        const slow = e instanceof ApiError && e.timedOut;
        if ((proxyRejected || slow) && chunk > MIN_CHUNK) {   // proxy refused this size, or the link is slow: retry smaller
          chunk = Math.max(MIN_CHUNK, Math.floor(chunk / 2));
          onProgress(offset / file.size, "Menyesuaikan ukuran potongan...");
          continue;
        }
        fails++;
        if (fails > 6) throw e;
        onProgress(offset / file.size, `Mencoba lagi (${fails}/6)...`);
        await sleep(Math.min(1000 * 2 ** (fails - 1), 8000), signal);
        try { offset = (await api(`/uploads/${id}`)).offset; } catch { /* keep local offset */ }
      }
    }
    onProgress(1, "");
    for (let attempt = 0; ; attempt++) {   // 'complete' is idempotent on the server, so retrying is safe
      try { return await api(`/uploads/${id}/complete`, { method: "POST" }); }
      catch (e: any) { if (!(e instanceof ApiError) || e.status !== 0 || attempt >= 3) throw e; await sleep(1500, signal); }
    }
  } catch (e: any) {
    if (e?.name === "AbortError") { api(`/uploads/${id}`, { method: "DELETE" }).catch(() => {}); }
    throw e;
  }
}

export async function mediaUrl(kind: "video" | "export", id: string, download = false): Promise<string> {
  const { token } = await api("/media-token", { method: "POST", body: { kind, id } });
  return `/api/media/${kind}/${id}?t=${encodeURIComponent(token)}${download ? "&download=1" : ""}`;
}

export const fmtTime = (s: number) => {
  s = Math.max(0, s || 0);
  const m = Math.floor(s / 60);
  return `${m}:${(s - m * 60).toFixed(1).padStart(4, "0")}`;
};
export const fmtDate = (ts: number) => new Date(ts * 1000).toLocaleString("id-ID", { dateStyle: "medium", timeStyle: "short" });
