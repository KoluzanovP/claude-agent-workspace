"""The agentic tool-use loop on ``claude-opus-4-8``.

This module owns every call into the Anthropic SDK. The public entrypoint,
:func:`run_agent`, is a *generator* that yields structured events as the turn
unfolds:

    {"type": "token",        "text": "..."}        # streamed assistant text
    {"type": "tool_use",     "id", "name", "input"} # Claude requested a tool
    {"type": "tool_result",  "id", "name", "is_error", "content"}
    {"type": "done",         "text": "<full final assistant text>"}
    {"type": "error",        "message": "..."}

The FastAPI layer turns these into Server-Sent Events. Keeping the loop a plain
generator (no FastAPI/asyncio concepts leak in here) makes it easy to test and
reason about.

Claude API correctness notes baked in below:
  * model id from ``settings.claude_model`` (default ``claude-opus-4-8``)
  * ``thinking={"type": "adaptive"}`` — no budget_tokens / temperature / top_p
  * long output via ``client.messages.stream(...)`` + ``get_final_message()``
  * loop while ``stop_reason == "tool_use"``; one user message of tool_results
  * stable system prompt carries ``cache_control={"type": "ephemeral"}``
"""
from __future__ import annotations

from typing import Any, Iterator

import anthropic

from agent.prompts import system_blocks
from agent.tools import TOOL_SCHEMAS, dispatch
from config import settings

# A single shared client; it reads ANTHROPIC_API_KEY from the environment.
_client = anthropic.Anthropic(api_key=settings.anthropic_api_key or None)

# Generous output budget. We stream, so large values are safe (no HTTP timeout
# risk) and the model has room to think and answer across tool calls.
_MAX_TOKENS = 16000

# Hard ceiling on tool-use iterations to guarantee the loop terminates even if
# the model keeps requesting tools.
_MAX_ITERATIONS = 8


def run_agent(history: list[dict[str, Any]]) -> Iterator[dict[str, Any]]:
    """Run one assistant turn over ``history`` and yield events.

    ``history`` is the full conversation as Anthropic message dicts (roles
    ``user`` / ``assistant``). It is mutated in place as the loop appends the
    assistant response and the tool results, so the caller ends up with the
    complete transcript for persistence.
    """
    try:
        yield from _run(history)
    except anthropic.APIStatusError as exc:  # 4xx/5xx from the API
        yield {"type": "error", "message": f"Claude API error ({exc.status_code}): {exc.message}"}
    except anthropic.APIConnectionError:
        yield {"type": "error", "message": "Could not reach the Claude API. Check connectivity."}
    except Exception as exc:  # last-resort guard so the SSE stream always closes cleanly
        yield {"type": "error", "message": f"Agent failed: {exc}"}


def _run(history: list[dict[str, Any]]) -> Iterator[dict[str, Any]]:
    final_text = ""

    for _ in range(_MAX_ITERATIONS):
        assistant_text_parts: list[str] = []

        # Stream the model's response so the UI sees tokens immediately.
        with _client.messages.stream(
            model=settings.claude_model,
            max_tokens=_MAX_TOKENS,
            thinking={"type": "adaptive"},
            system=system_blocks(),
            tools=TOOL_SCHEMAS,
            messages=history,
        ) as stream:
            for text in stream.text_stream:
                assistant_text_parts.append(text)
                yield {"type": "token", "text": text}

            # Recover the complete, structured message after streaming finishes.
            response = stream.get_final_message()

        # Append the assistant turn verbatim (including any tool_use blocks) —
        # the API requires the exact content back on the next request.
        history.append({"role": "assistant", "content": response.content})
        final_text = "".join(assistant_text_parts)

        if response.stop_reason != "tool_use":
            # end_turn (or max_tokens / refusal) — the turn is complete.
            break

        # Execute every requested tool and collect the results.
        tool_results: list[dict[str, Any]] = []
        for block in response.content:
            if block.type != "tool_use":
                continue

            yield {
                "type": "tool_use",
                "id": block.id,
                "name": block.name,
                "input": block.input,
            }

            result_text, is_error = dispatch(block.name, dict(block.input))

            yield {
                "type": "tool_result",
                "id": block.id,
                "name": block.name,
                "is_error": is_error,
                "content": result_text,
            }

            tool_results.append(
                {
                    "type": "tool_result",
                    "tool_use_id": block.id,  # must match the tool_use block id
                    "content": result_text,
                    "is_error": is_error,
                }
            )

        # All tool results go back in a SINGLE user message, then we loop.
        history.append({"role": "user", "content": tool_results})

    yield {"type": "done", "text": final_text}
