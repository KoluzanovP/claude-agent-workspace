/**
 * Network layer for the chat SPA.
 *
 * All backend access goes through this module — components never call `fetch`
 * directly. The `/chat` endpoint streams Server-Sent Events; `streamChat`
 * parses those frames and invokes `onEvent` for each one.
 */

const API_BASE: string =
  (import.meta as { env?: Record<string, string> }).env?.VITE_API_BASE ??
  "http://localhost:8000";

/** A single conversation turn as kept by the frontend and replayed to /chat. */
export interface Turn {
  role: "user" | "assistant";
  content: string;
}

/** Events emitted by the backend SSE stream (mirrors agent/loop.py). */
export type AgentEvent =
  | { type: "token"; text: string }
  | { type: "tool_use"; id: string; name: string; input: Record<string, unknown> }
  | {
      type: "tool_result";
      id: string;
      name: string;
      is_error: boolean;
      content: string;
    }
  | { type: "done"; text: string }
  | { type: "error"; message: string };

export interface Session {
  token: string;
  username: string;
  sessionId: string;
}

/** Exchange a username for a signed token + a fresh session id. */
export async function authenticate(username: string): Promise<Session> {
  const res = await fetch(`${API_BASE}/auth`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username }),
  });
  if (!res.ok) {
    throw new Error(`auth failed: ${res.status}`);
  }
  const data = (await res.json()) as {
    token: string;
    username: string;
    session_id: string;
  };
  return { token: data.token, username: data.username, sessionId: data.session_id };
}

/**
 * Send a message and stream the agent's response.
 *
 * `onEvent` is called for every SSE frame as it arrives. The returned promise
 * resolves once the stream closes.
 */
export async function streamChat(
  session: Session,
  message: string,
  history: Turn[],
  onEvent: (event: AgentEvent) => void
): Promise<void> {
  const res = await fetch(`${API_BASE}/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      token: session.token,
      session_id: session.sessionId,
      message,
      history,
    }),
  });

  if (!res.ok || !res.body) {
    throw new Error(`chat failed: ${res.status}`);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  // Read the stream and split on SSE frame boundaries ("\n\n").
  // eslint-disable-next-line no-constant-condition
  while (true) {
    const { value, done } = await reader.read();
    if (done) break;

    buffer += decoder.decode(value, { stream: true });

    let boundary = buffer.indexOf("\n\n");
    while (boundary !== -1) {
      const frame = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      boundary = buffer.indexOf("\n\n");

      // Each frame is one or more "data: ..." lines.
      const dataLine = frame
        .split("\n")
        .filter((l) => l.startsWith("data:"))
        .map((l) => l.slice(5).trim())
        .join("");

      if (dataLine) {
        try {
          onEvent(JSON.parse(dataLine) as AgentEvent);
        } catch {
          // Ignore malformed frames rather than aborting the whole stream.
        }
      }
    }
  }
}
