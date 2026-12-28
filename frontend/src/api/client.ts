// fetch 包裝：統一錯誤格式（後端回 {detail: {code, message, hint}}），讓畫面可以直接顯示「怎麼修」。

export class ApiError extends Error {
  readonly code: string;
  readonly hint: string;
  readonly status: number;

  constructor(status: number, code: string, message: string, hint = "") {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.hint = hint;
  }
}

const BASE = "/api";

export async function toApiError(resp: Response): Promise<ApiError> {
  let body: unknown = null;
  try {
    body = await resp.json();
  } catch {
    // 非 JSON（例如代理伺服器的錯誤頁）
  }
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (detail && typeof detail === "object" && !Array.isArray(detail)) {
    const d = detail as { code?: string; message?: string; hint?: string };
    return new ApiError(resp.status, d.code ?? "error", d.message ?? resp.statusText, d.hint ?? "");
  }
  if (Array.isArray(detail)) {
    // FastAPI 的欄位驗證錯誤
    const msg = detail
      .map((d: { loc?: unknown[]; msg?: string }) => `${(d.loc ?? []).slice(1).join(".")}：${d.msg ?? ""}`)
      .join("；");
    return new ApiError(resp.status, "invalid", `輸入內容有誤：${msg}`);
  }
  if (resp.status === 502 || resp.status === 503 || resp.status === 504) {
    return new ApiError(
      resp.status,
      "backend_unavailable",
      "連不到後端",
      "先啟動後端：ai-ta serve --env dev",
    );
  }
  return new ApiError(resp.status, "error", typeof detail === "string" ? detail : resp.statusText);
}

function networkError(e: unknown): ApiError {
  if (e instanceof ApiError) return e;
  if (e instanceof DOMException && e.name === "AbortError") throw e;
  return new ApiError(0, "network", "連不到後端", "確認後端已啟動：ai-ta serve --env dev");
}

export async function request<T>(
  method: string,
  path: string,
  body?: unknown,
  init?: RequestInit,
): Promise<T> {
  let resp: Response;
  try {
    resp = await fetch(BASE + path, {
      method,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
      ...init,
    });
  } catch (e) {
    throw networkError(e);
  }
  if (!resp.ok) throw await toApiError(resp);
  const type = resp.headers.get("content-type") ?? "";
  return (type.includes("application/json") ? await resp.json() : await resp.text()) as T;
}

export const api = {
  get: <T>(path: string, params?: Record<string, string | number | boolean | undefined | null>) => {
    const qs = new URLSearchParams();
    for (const [k, v] of Object.entries(params ?? {}))
      if (v !== undefined && v !== null && v !== "") qs.set(k, String(v));
    const q = qs.toString();
    return request<T>("GET", q ? `${path}?${q}` : path);
  },
  post: <T>(path: string, body?: unknown) => request<T>("POST", path, body ?? {}),
  put: <T>(path: string, body: unknown) => request<T>("PUT", path, body),
  patch: <T>(path: string, body: unknown) => request<T>("PATCH", path, body),
};

/** 下載檔案（匯出、報告），回傳伺服器附上的雜湊值等標頭。 */
export async function download(path: string, fallbackName: string): Promise<Headers> {
  let resp: Response;
  try {
    resp = await fetch(BASE + path);
  } catch (e) {
    throw networkError(e);
  }
  if (!resp.ok) throw await toApiError(resp);
  const blob = await resp.blob();
  const cd = resp.headers.get("content-disposition") ?? "";
  const name = /filename="?([^";]+)"?/.exec(cd)?.[1] ?? fallbackName;
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = decodeURIComponent(name);
  a.click();
  URL.revokeObjectURL(url);
  return resp.headers;
}
