// SSE：POST 不能用 EventSource，改用 fetch + ReadableStream 自己解析。
// 格式（backend/src/ai_ta/api/sse.py）：每個事件是 "event: X\ndata: {json}\n\n"。

import { ApiError, toApiError } from "./client";
import type { SSEEvent } from "./types";

/** 逐步餵入文字，吐出完整的事件；跨 chunk 的半個事件會留在緩衝區。 */
export class SSEParser {
  private buffer = "";

  push(text: string): SSEEvent[] {
    this.buffer += text.replace(/\r\n/g, "\n");
    const out: SSEEvent[] = [];
    let idx: number;
    while ((idx = this.buffer.indexOf("\n\n")) >= 0) {
      const block = this.buffer.slice(0, idx);
      this.buffer = this.buffer.slice(idx + 2);
      const ev = parseBlock(block);
      if (ev) out.push(ev);
    }
    return out;
  }

  /** 串流結束時處理最後一段（沒有以空行結尾的事件）。 */
  flush(): SSEEvent[] {
    const rest = this.buffer.trim();
    this.buffer = "";
    const ev = rest ? parseBlock(rest) : null;
    return ev ? [ev] : [];
  }
}

function parseBlock(block: string): SSEEvent | null {
  let event = "message";
  const data: string[] = [];
  for (const line of block.split("\n")) {
    if (line.startsWith(":")) continue; // 註解（keep-alive）
    if (line.startsWith("event:")) event = line.slice(6).trim();
    else if (line.startsWith("data:")) data.push(line.slice(5).replace(/^ /, ""));
  }
  if (!data.length) return null;
  try {
    return { event, data: JSON.parse(data.join("\n")) } as SSEEvent;
  } catch {
    return null;
  }
}

/** POST 並逐一回呼 SSE 事件。HTTP 錯誤（例如 409 問題串已關閉）轉成 ApiError 丟出。 */
export async function postSSE<E = SSEEvent>(
  path: string,
  body: unknown,
  onEvent: (ev: E) => void,
  signal?: AbortSignal,
): Promise<void> {
  let resp: Response;
  try {
    resp = await fetch("/api" + path, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
      body: JSON.stringify(body),
      signal,
    });
  } catch (e) {
    if (e instanceof DOMException && e.name === "AbortError") throw e;
    throw new ApiError(0, "network", "連不到後端", "確認後端已啟動：ai-ta serve --env dev");
  }
  if (!resp.ok) throw await toApiError(resp);
  if (!resp.body) throw new ApiError(0, "stream", "瀏覽器不支援串流回應");

  const reader = resp.body.pipeThrough(new TextDecoderStream()).getReader();
  const parser = new SSEParser();
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    for (const ev of parser.push(value)) onEvent(ev as E);
  }
  for (const ev of parser.flush()) onEvent(ev as E);
}
