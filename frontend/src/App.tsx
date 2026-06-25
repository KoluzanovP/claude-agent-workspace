import * as React from "react";
import { useEffect, useRef, useState } from "react";
import {
  authenticate,
  streamChat,
  type AgentEvent,
  type Session,
  type Turn,
} from "./api";

/** A tool invocation surfaced inside an assistant message. */
interface ToolCall {
  id: string;
  name: string;
  input: Record<string, unknown>;
  result?: string;
  isError?: boolean;
}

/** A message rendered in the transcript. */
interface ChatMessage {
  role: "user" | "assistant";
  content: string;
  toolCalls: ToolCall[];
  streaming?: boolean;
}

export function App() {
  const [session, setSession] = useState<Session | null>(null);
  const [username, setUsername] = useState("demo");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);

  // Auto-scroll to the newest content as the stream grows.
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  async function handleLogin(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      setSession(await authenticate(username.trim() || "demo"));
    } catch (err) {
      setError(String(err));
    }
  }

  async function handleSend(e: React.FormEvent) {
    e.preventDefault();
    if (!session || busy || !input.trim()) return;

    const userText = input.trim();
    setInput("");
    setError(null);
    setBusy(true);

    // Snapshot history (Anthropic-format) BEFORE adding the new turn.
    const history: Turn[] = messages.map((m) => ({
      role: m.role,
      content: m.content,
    }));

    // Optimistically render the user message + an empty streaming assistant msg.
    setMessages((prev) => [
      ...prev,
      { role: "user", content: userText, toolCalls: [] },
      { role: "assistant", content: "", toolCalls: [], streaming: true },
    ]);

    // Mutate the last (assistant) message as events arrive.
    const onEvent = (event: AgentEvent) => {
      setMessages((prev) => {
        const next = [...prev];
        const last = { ...next[next.length - 1] };
        last.toolCalls = [...last.toolCalls];

        switch (event.type) {
          case "token":
            last.content += event.text;
            break;
          case "tool_use":
            last.toolCalls.push({
              id: event.id,
              name: event.name,
              input: event.input,
            });
            break;
          case "tool_result": {
            const tc = last.toolCalls.find((t) => t.id === event.id);
            if (tc) {
              tc.result = event.content;
              tc.isError = event.is_error;
            }
            break;
          }
          case "done":
            last.streaming = false;
            break;
          case "error":
            last.content += `\n\n[error] ${event.message}`;
            last.streaming = false;
            break;
        }

        next[next.length - 1] = last;
        return next;
      });
    };

    try {
      await streamChat(session, userText, history, onEvent);
    } catch (err) {
      setError(String(err));
      setMessages((prev) => {
        const next = [...prev];
        next[next.length - 1] = { ...next[next.length - 1], streaming: false };
        return next;
      });
    } finally {
      setBusy(false);
    }
  }

  if (!session) {
    return (
      <div style={styles.centered}>
        <form onSubmit={handleLogin} style={styles.loginCard}>
          <h1 style={styles.title}>Claude Agent Workspace</h1>
          <p style={styles.subtitle}>
            Chat with an agent that can search docs, query a graph, classify
            text, and run SQL.
          </p>
          <input
            style={styles.input}
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            placeholder="username"
            aria-label="username"
          />
          <button style={styles.primaryButton} type="submit">
            Start chatting
          </button>
          {error && <div style={styles.error}>{error}</div>}
        </form>
      </div>
    );
  }

  return (
    <div style={styles.app}>
      <header style={styles.header}>
        <strong>Claude Agent Workspace</strong>
        <span style={styles.headerMeta}>
          {session.username} · {session.sessionId.slice(0, 8)}
        </span>
      </header>

      <main style={styles.transcript}>
        {messages.length === 0 && (
          <div style={styles.empty}>
            Try: <em>“Who works on project Nimbus, and how many orders shipped
            in the last 30 days?”</em>
          </div>
        )}

        {messages.map((m, i) => (
          <MessageBubble key={i} message={m} />
        ))}
        <div ref={bottomRef} />
      </main>

      <form onSubmit={handleSend} style={styles.composer}>
        <input
          style={styles.composerInput}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder={busy ? "Agent is working…" : "Ask the agent…"}
          disabled={busy}
          aria-label="message"
        />
        <button style={styles.primaryButton} type="submit" disabled={busy}>
          Send
        </button>
      </form>
      {error && <div style={styles.error}>{error}</div>}
    </div>
  );
}

function MessageBubble({ message }: { message: ChatMessage }) {
  const isUser = message.role === "user";
  return (
    <div style={{ ...styles.row, justifyContent: isUser ? "flex-end" : "flex-start" }}>
      <div
        style={{
          ...styles.bubble,
          background: isUser ? "#2563eb" : "#1e293b",
          color: isUser ? "#fff" : "#e2e8f0",
        }}
      >
        {message.toolCalls.map((tc) => (
          <ToolCallView key={tc.id} call={tc} />
        ))}
        <div style={styles.bubbleText}>
          {message.content || (message.streaming ? "▍" : "")}
          {message.streaming && message.content ? "▍" : ""}
        </div>
      </div>
    </div>
  );
}

function ToolCallView({ call }: { call: ToolCall }) {
  const [open, setOpen] = useState(false);
  const pending = call.result === undefined;
  return (
    <div style={styles.tool}>
      <button style={styles.toolHeader} onClick={() => setOpen((v) => !v)} type="button">
        <span style={styles.toolBadge}>tool</span>
        <code style={styles.toolName}>{call.name}</code>
        <span style={styles.toolStatus}>
          {pending ? "running…" : call.isError ? "error" : "done"}
        </span>
        <span style={styles.toolChevron}>{open ? "▾" : "▸"}</span>
      </button>
      {open && (
        <div style={styles.toolBody}>
          <div style={styles.toolLabel}>input</div>
          <pre style={styles.pre}>{JSON.stringify(call.input, null, 2)}</pre>
          {!pending && (
            <>
              <div style={styles.toolLabel}>result</div>
              <pre style={{ ...styles.pre, color: call.isError ? "#fca5a5" : "#a7f3d0" }}>
                {formatResult(call.result!)}
              </pre>
            </>
          )}
        </div>
      )}
    </div>
  );
}

function formatResult(raw: string): string {
  try {
    return JSON.stringify(JSON.parse(raw), null, 2);
  } catch {
    return raw;
  }
}

// ── Styles (inline to keep the SPA dependency-free) ──────────────────────────
const styles: Record<string, React.CSSProperties> = {
  centered: {
    minHeight: "100vh",
    display: "flex",
    alignItems: "center",
    justifyContent: "center",
    background: "#0f172a",
    fontFamily: "system-ui, sans-serif",
  },
  loginCard: {
    display: "flex",
    flexDirection: "column",
    gap: 12,
    width: 360,
    padding: 32,
    background: "#1e293b",
    borderRadius: 16,
    color: "#e2e8f0",
  },
  title: { margin: 0, fontSize: 22 },
  subtitle: { margin: 0, fontSize: 14, color: "#94a3b8" },
  app: {
    display: "flex",
    flexDirection: "column",
    height: "100vh",
    background: "#0f172a",
    color: "#e2e8f0",
    fontFamily: "system-ui, sans-serif",
  },
  header: {
    display: "flex",
    justifyContent: "space-between",
    alignItems: "center",
    padding: "14px 20px",
    borderBottom: "1px solid #1e293b",
  },
  headerMeta: { fontSize: 13, color: "#94a3b8" },
  transcript: {
    flex: 1,
    overflowY: "auto",
    padding: 20,
    display: "flex",
    flexDirection: "column",
    gap: 14,
  },
  empty: { color: "#64748b", textAlign: "center", marginTop: 40, fontSize: 14 },
  row: { display: "flex" },
  bubble: {
    maxWidth: "75%",
    padding: "12px 16px",
    borderRadius: 14,
    fontSize: 15,
    lineHeight: 1.5,
  },
  bubbleText: { whiteSpace: "pre-wrap", wordBreak: "break-word" },
  tool: {
    border: "1px solid #334155",
    borderRadius: 10,
    marginBottom: 10,
    background: "#0f172a",
    overflow: "hidden",
  },
  toolHeader: {
    display: "flex",
    alignItems: "center",
    gap: 8,
    width: "100%",
    padding: "8px 10px",
    background: "transparent",
    border: "none",
    color: "#e2e8f0",
    cursor: "pointer",
    fontSize: 13,
  },
  toolBadge: {
    fontSize: 10,
    textTransform: "uppercase",
    background: "#334155",
    padding: "2px 6px",
    borderRadius: 6,
    letterSpacing: 0.5,
  },
  toolName: { color: "#7dd3fc" },
  toolStatus: { marginLeft: "auto", color: "#94a3b8" },
  toolChevron: { color: "#94a3b8" },
  toolBody: { padding: "8px 10px", borderTop: "1px solid #334155" },
  toolLabel: {
    fontSize: 11,
    color: "#64748b",
    textTransform: "uppercase",
    margin: "4px 0",
  },
  pre: {
    margin: 0,
    fontSize: 12,
    whiteSpace: "pre-wrap",
    wordBreak: "break-word",
    fontFamily: "ui-monospace, monospace",
  },
  composer: {
    display: "flex",
    gap: 10,
    padding: 16,
    borderTop: "1px solid #1e293b",
  },
  composerInput: {
    flex: 1,
    padding: "12px 14px",
    borderRadius: 10,
    border: "1px solid #334155",
    background: "#1e293b",
    color: "#e2e8f0",
    fontSize: 15,
  },
  input: {
    padding: "12px 14px",
    borderRadius: 10,
    border: "1px solid #334155",
    background: "#0f172a",
    color: "#e2e8f0",
    fontSize: 15,
  },
  primaryButton: {
    padding: "12px 20px",
    borderRadius: 10,
    border: "none",
    background: "#2563eb",
    color: "#fff",
    fontSize: 15,
    cursor: "pointer",
  },
  error: {
    color: "#fca5a5",
    fontSize: 13,
    padding: "0 16px 12px",
  },
};
