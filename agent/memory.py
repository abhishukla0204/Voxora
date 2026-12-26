"""Zero-latency rolling context compaction for Groq's 8K TPM free-tier limit.

Design choice:
- Older turns pruned from the live LLM window are deterministically compacted
  into ``InterviewState.rolling_summary`` with 0 ms added voice latency and
  0 extra Groq RPM/TPM calls.
- The FULL verbatim transcript remains in ``InterviewState.transcript`` for
  post-interview evidence-grounded grading by Gemini.
"""

from __future__ import annotations

import math
from typing import Any

from state import InterviewState

MEMORY_PREFIX = "[Earlier interview memory]"


def estimate_tokens(text: str) -> int:
    """Fast ~4 chars/token heuristic (avoids tokenizer latency/dependencies)."""
    if not text:
        return 0
    return max(1, math.ceil(len(text) / 4))


def _item_text(item: Any) -> str:
    content = getattr(item, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for c in content:
            if isinstance(c, str):
                parts.append(c)
            elif isinstance(c, dict) and "text" in c:
                parts.append(str(c["text"]))
        return " ".join(parts)
    return str(content or "")


def _item_role(item: Any) -> str:
    return str(getattr(item, "role", "") or "")


def _item_type(item: Any) -> str:
    return str(getattr(item, "type", "message") or "message")


def _is_instruction_item(item: Any) -> bool:
    return _item_type(item) == "message" and _item_role(item) in ("system", "developer")


def _is_memory_item(item: Any) -> bool:
    return _is_instruction_item(item) and _item_text(item).startswith(MEMORY_PREFIX)


def _compact_snippet(role: str, text: str, max_len: int = 120) -> str:
    cleaned = " ".join(text.split())
    if len(cleaned) > max_len:
        cleaned = cleaned[: max_len - 3].rstrip() + "..."
    tag = "C" if role == "user" else "I"
    return f"{tag}: {cleaned}"


def compact_into_summary(existing: str, dropped_items: list[Any], max_chars: int = 900) -> str:
    """Append compact snippets from dropped message items while capping total size."""
    snippets: list[str] = []
    for item in dropped_items:
        if _item_type(item) != "message" or _is_instruction_item(item):
            continue
        txt = _item_text(item)
        if not txt.strip():
            continue
        snippets.append(_compact_snippet(_item_role(item), txt))

    if not snippets:
        return existing[:max_chars]

    combined = f"{existing} | {' | '.join(snippets)}" if existing else " | ".join(snippets)
    if len(combined) <= max_chars:
        return combined

    # Drop oldest pipe-delimited snippets from the front until within budget.
    parts = [p.strip() for p in combined.split(" | ") if p.strip()]
    while len(parts) > 1 and len(" | ".join(parts)) > max_chars:
        parts.pop(0)
    result = " | ".join(parts)
    return result[-max_chars:]


def estimate_chat_tokens(items: list[Any]) -> int:
    total = 0
    for item in items:
        if _item_type(item) == "message":
            total += estimate_tokens(_item_text(item)) + 4
        else:
            total += estimate_tokens(str(item))
    return total


def prune_chat_context(
    turn_ctx: Any,
    state: InterviewState,
    *,
    keep_last_messages: int = 8,
    max_prompt_tokens: int = 2200,
    max_summary_chars: int = 900,
) -> dict[str, int]:
    """Compact oldest non-instruction items in ``turn_ctx`` in-place.

    Preserves:
    - Leading system/developer instructions (excluding any previous memory item)
    - Most recent conversational items (avoiding orphaned leading tool outputs)
    - A fresh ``[Earlier interview memory]`` message when older turns were pruned
    """
    items: list[Any] = list(getattr(turn_ctx, "items", []))
    before_tokens = estimate_chat_tokens(items)

    leading_instructions: list[Any] = []
    conv_items: list[Any] = []
    seen_conv = False
    for item in items:
        if _is_memory_item(item):
            continue
        if not seen_conv and _is_instruction_item(item):
            leading_instructions.append(item)
        else:
            seen_conv = True
            conv_items.append(item)

    if len(conv_items) <= keep_last_messages and before_tokens <= max_prompt_tokens:
        # Still attach existing memory if earlier handoffs compacted turns.
        if state.rolling_summary:
            _rebuild_items(turn_ctx, leading_instructions, conv_items, state.rolling_summary)
        after_tokens = estimate_chat_tokens(list(getattr(turn_ctx, "items", [])))
        return {"before_tokens": before_tokens, "after_tokens": after_tokens, "dropped": 0}

    keep_count = min(len(conv_items), max(2, keep_last_messages))
    dropped = conv_items[:-keep_count]
    kept = conv_items[-keep_count:]

    # Never start the kept window with an orphaned function call/output.
    while kept and _item_type(kept[0]) in ("function_call", "function_call_output"):
        dropped.append(kept.pop(0))

    # Enforce hard token budget by trimming further from the oldest kept turns (always keep >= 2).
    while len(kept) > 2:
        cand_tokens = estimate_chat_tokens(leading_instructions) + estimate_chat_tokens(kept)
        if cand_tokens + estimate_tokens(state.rolling_summary) <= max_prompt_tokens:
            break
        dropped.append(kept.pop(0))
        while len(kept) > 2 and _item_type(kept[0]) in ("function_call", "function_call_output"):
            dropped.append(kept.pop(0))

    state.rolling_summary = compact_into_summary(
        state.rolling_summary, dropped, max_chars=max_summary_chars
    )
    _rebuild_items(turn_ctx, leading_instructions, kept, state.rolling_summary)

    after_tokens = estimate_chat_tokens(list(getattr(turn_ctx, "items", [])))
    return {
        "before_tokens": before_tokens,
        "after_tokens": after_tokens,
        "dropped": len(dropped),
    }


def _rebuild_items(
    turn_ctx: Any,
    leading_instructions: list[Any],
    kept: list[Any],
    rolling_summary: str,
) -> None:
    """Replace ``turn_ctx._items`` while keeping LiveKit's ChatContext API intact."""
    # Support both real LiveKit ChatContext and lightweight test doubles.
    if hasattr(turn_ctx, "_items"):
        turn_ctx._items[:] = [*leading_instructions]
        if rolling_summary:
            turn_ctx.add_message(
                role="system",
                content=f"{MEMORY_PREFIX} {rolling_summary}",
            )
        turn_ctx._items.extend(kept)
    else:
        new_items = [*leading_instructions]
        if rolling_summary:
            new_items.append({"type": "message", "role": "system", "content": f"{MEMORY_PREFIX} {rolling_summary}"})
        new_items.extend(kept)
        turn_ctx.items[:] = new_items
