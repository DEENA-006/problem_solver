"""Model registry, multimodal history budgeting, and friendly error utilities."""

from __future__ import annotations

import io
from typing import Any

from google.genai import types
from PIL import Image

# Single source of truth for both selectable models and fallback targets.
MODEL_CATALOG: dict[str, dict[str, Any]] = {
    "gemini-3.5-flash": {
        "label": "Flash 3.5",
        "short": "3.5 Flash",
        "workspace": "Gemini 3.5 Flash",
        "selectable": True,
    },
    "gemini-3.5-flash-lite": {
        "label": "Flash 3.5 Lite",
        "short": "3.5 Lite",
        "workspace": "Gemini 3.5 Lite",
        "selectable": True,
    },
    "gemini-3.8-flash": {
        "label": "Flash 3.8",
        "short": "3.8 Flash",
        "workspace": "Gemini 3.8 Flash",
        "selectable": True,
    },
    "gemini-2.5-pro": {
        "label": "Pro 2.5",
        "short": "2.5 Pro",
        "workspace": "Gemini 2.5 Pro",
        "selectable": True,
    },
    "gemini-3-flash-preview": {
        "label": "Flash 3 Preview",
        "short": "3 Preview",
        "workspace": "Gemini 3 Flash Preview",
        "selectable": False,
    },
    "gemini-2.5-flash": {
        "label": "Flash 2.5",
        "short": "2.5 Flash",
        "workspace": "Gemini 2.5 Flash",
        "selectable": False,
    },
    "gemini-2.5-flash-lite": {
        "label": "Flash 2.5 Lite",
        "short": "2.5 Lite",
        "workspace": "Gemini 2.5 Lite",
        "selectable": False,
    },
}

DEFAULT_MODEL_ID = "gemini-3.5-flash"
MODEL_OPTIONS: dict[str, str] = {mid: meta["label"] for mid, meta in MODEL_CATALOG.items()}
FALLBACK_SEQUENCE: tuple[str, ...] = (
    "gemini-3.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-3-flash-preview",
    "gemini-2.5-flash",
)


def get_selectable_models() -> list[dict[str, str]]:
    """Return UI-selectable models for the sidebar switcher."""
    return [
        {
            "id": mid,
            "label": meta["label"],
            "short": meta["short"],
            "workspace": meta["workspace"],
        }
        for mid, meta in MODEL_CATALOG.items()
        if meta.get("selectable")
    ]


def is_selectable_model(model_id: str | None) -> bool:
    """Return True if model_id is a valid user-selectable entry."""
    return bool(model_id in MODEL_CATALOG and MODEL_CATALOG[model_id].get("selectable"))


def normalize_selected_model(model_id: str | None) -> str:
    """Ensure selected_model is always a valid selectable catalog ID."""
    if is_selectable_model(model_id):
        return str(model_id)
    return DEFAULT_MODEL_ID


def get_model_friendly_name(model_id: str | None) -> str:
    """Return a clean human-readable model label (never a raw model ID if known)."""
    if not model_id:
        return MODEL_CATALOG[DEFAULT_MODEL_ID]["label"]
    if model_id in MODEL_CATALOG:
        return MODEL_CATALOG[model_id]["label"]
    cleaned = model_id.removeprefix("models/").replace("gemini-", "").replace("-", " ").title()
    return cleaned or "Standard AI"


def build_candidate_models(selected_model: str | None) -> list[str]:
    """Build ordered fallback list starting with the user's selected model."""
    preferred = selected_model if selected_model in MODEL_CATALOG else DEFAULT_MODEL_ID
    ordered = [preferred, *FALLBACK_SEQUENCE]
    seen: set[str] = set()
    return [mid for mid in ordered if not (mid in seen or seen.add(mid))]


def downscale_image_bytes(
    raw_bytes: bytes,
    mime_type: str = "image/jpeg",
    *,
    max_px: int = 1024,
) -> tuple[bytes, str]:
    """Downscale an image safely for API upload while keeping text sharp."""
    if not raw_bytes:
        return b"", mime_type
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            w, h = img.size
            if max(w, h) <= max_px and mime_type in ("image/jpeg", "image/png", "image/webp") and len(raw_bytes) <= 450_000:
                return raw_bytes, mime_type
            converted = img.convert("RGB")
            converted.thumbnail((max_px, max_px), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            converted.save(buf, format="JPEG", quality=82, optimize=True)
            return buf.getvalue(), "image/jpeg"
    except Exception:
        return raw_bytes, mime_type or "image/jpeg"


def extract_message_images(msg: dict[str, Any]) -> list[dict[str, Any]]:
    """Normalize single legacy image_bytes and multi-image attachments into a uniform list."""
    out: list[dict[str, Any]] = []
    for item in msg.get("images") or []:
        if isinstance(item, dict) and item.get("bytes"):
            out.append(
                {
                    "bytes": bytes(item["bytes"]),
                    "mime_type": item.get("mime_type") or "image/jpeg",
                    "name": item.get("name") or "attachment",
                }
            )
    legacy = msg.get("image_bytes")
    if legacy and not out:
        out.append(
            {
                "bytes": bytes(legacy),
                "mime_type": msg.get("image_mime") or "image/jpeg",
                "name": "image",
            }
        )
    return out


def _summarize_dropped_messages(dropped: list[dict[str, Any]], max_chars: int = 1200) -> str:
    """Create a concise running summary of older conversation turns dropped from window."""
    if not dropped:
        return ""
    lines = ["Earlier conversation summary (oldest middle turns):"]
    total = len(lines[0])
    for idx, msg in enumerate(dropped, 1):
        role = "Student" if msg.get("role") == "user" else "Tutor"
        snippet = " ".join(str(msg.get("content") or "").split())
        if len(snippet) > 140:
            snippet = snippet[:137] + "..."
        img_note = " [+image]" if extract_message_images(msg) else ""
        line = f"- {role}{img_note}: {snippet}"
        if total + len(line) + 1 > max_chars:
            lines.append("- (...earlier discussion omitted for length)")
            break
        lines.append(line)
        total += len(line) + 1
    return "\n".join(lines)


def build_multimodal_contents(
    messages: list[dict[str, Any]],
    *,
    max_char_budget: int = 18_000,
    max_images: int = 3,
    max_image_px: int = 1024,
) -> tuple[list[Any], dict[str, Any]]:
    """Build multimodal Gemini contents respecting char/token budget and image caps.

    Always retains the first user message (the original problem) plus as many newest
    turns as fit within ``max_char_budget``. Dropped middle turns are condensed into
    a brief running summary. Up to ``max_images`` images (prioritizing recent turns
    while preserving the original problem image when within budget) are sent as bytes
    parts so follow-up questions about earlier photos retain full visual context.
    """
    clean_msgs = [
        m for m in (messages or []) if not (m.get("role") == "user" and m.get("failed") and m is not messages[-1])
    ]
    if not clean_msgs:
        return [], {"kept_indices": [], "dropped_count": 0, "image_count": 0}

    # Locate the first user message (original problem)
    first_user_idx = next((i for i, m in enumerate(clean_msgs) if m.get("role") == "user"), 0)
    last_idx = len(clean_msgs) - 1

    # Select indices to keep: always first_user_idx and last_idx, then fill newest-first within char budget
    kept: set[int] = {first_user_idx, last_idx}
    budget_used = sum(len(str(clean_msgs[i].get("content") or "")) for i in kept)

    for idx in range(last_idx - 1, first_user_idx, -1):
        msg_len = len(str(clean_msgs[idx].get("content") or "")) + 32
        if budget_used + msg_len <= max_char_budget:
            kept.add(idx)
            budget_used += msg_len

    kept_sorted = sorted(kept)
    dropped = [clean_msgs[i] for i in range(len(clean_msgs)) if i not in kept]
    summary_text = _summarize_dropped_messages(dropped)

    # Select up to max_images across kept turns: prioritize newest turn images, plus original problem image if space allows
    image_slots: list[tuple[int, dict[str, Any]]] = []
    # Reverse kept turns so most recent photos get priority
    for idx in reversed(kept_sorted):
        imgs = extract_message_images(clean_msgs[idx])
        for img in reversed(imgs):
            image_slots.append((idx, img))

    selected_imgs_by_idx: dict[int, list[dict[str, Any]]] = {}
    chosen_total = 0

    # Ensure current turn images go first, then earlier recent turns, preserving first_user_idx if <= max_images
    ordered_candidates: list[tuple[int, dict[str, Any]]] = []
    # Current turn (last_idx)
    for idx, img in image_slots:
        if idx == last_idx:
            ordered_candidates.append((idx, img))
    # First user problem image (if not last_idx)
    for idx, img in image_slots:
        if idx == first_user_idx and idx != last_idx:
            ordered_candidates.append((idx, img))
    # Remaining recent images
    for idx, img in image_slots:
        if idx not in (last_idx, first_user_idx):
            ordered_candidates.append((idx, img))

    seen_slots: set[tuple[int, int]] = set()
    for idx, img in ordered_candidates:
        if chosen_total >= max_images:
            break
        key = (idx, id(img))
        if key in seen_slots:
            continue
        seen_slots.add(key)
        scaled_bytes, scaled_mime = downscale_image_bytes(
            img["bytes"], img.get("mime_type", "image/jpeg"), max_px=max_image_px
        )
        if scaled_bytes:
            selected_imgs_by_idx.setdefault(idx, []).append(
                {
                    "bytes": scaled_bytes,
                    "mime_type": scaled_mime,
                    "name": img.get("name", "image"),
                }
            )
            chosen_total += 1

    contents: list[Any] = []
    if summary_text:
        contents.append(summary_text)

    for turn_pos, idx in enumerate(kept_sorted, 1):
        msg = clean_msgs[idx]
        speaker = "Student" if msg.get("role") == "user" else "Tutor"
        text = str(msg.get("content") or "").strip()
        extra_files = msg.get("file_context")
        if extra_files:
            text = f"{text}\n\n[Attached study material]\n{extra_files}".strip()

        label = f"Turn {turn_pos} [{speaker}]: {text}"
        if idx == last_idx and msg.get("role") == "user":
            label = f"Student's Current Question: {text}"
        contents.append(label)

        for img_idx, img_part in enumerate(selected_imgs_by_idx.get(idx, []), 1):
            contents.append(f"[Image {img_idx} attached by {speaker} in Turn {turn_pos}]")
            contents.append(
                types.Part.from_bytes(
                    data=img_part["bytes"],
                    mime_type=img_part["mime_type"],
                )
            )

    return contents, {
        "kept_indices": kept_sorted,
        "dropped_count": len(dropped),
        "image_count": chosen_total,
    }


def format_friendly_api_error(exc: Exception | None) -> str:
    """Translate raw API/network errors into safe, user-friendly guidance."""
    if exc is None:
        return "The tutor service did not return a response. Please tap Retry."
    msg = str(exc).upper()
    if "API_KEY" in msg or "API KEY" in msg or "PERMISSION_DENIED" in msg or "UNAUTHENTICATED" in msg:
        return "The AI service API key is missing or invalid. Please check the app configuration."
    if "429" in msg or "RESOURCE_EXHAUSTED" in msg or "QUOTA" in msg:
        return "The tutor is handling high traffic right now. Wait a few seconds and tap Retry."
    if "503" in msg or "UNAVAILABLE" in msg or "OVERLOAD" in msg or "DEMAND" in msg or "TIMEOUT" in msg:
        return "The AI service took too long or is temporarily busy. Tap Retry to send again."
    if "NOT_FOUND" in msg or "404" in msg:
        return "The selected model was unavailable and fallback models did not respond. Please tap Retry."
    if "NETWORK" in msg or "CONNECTION" in msg or "DNS" in msg:
        return "Network connection interrupted while contacting the tutor. Check your connection and tap Retry."
    return "Could not complete this answer right now. Your question is saved — tap Retry to try again."


def close_open_markdown_fences(text: str) -> str:
    """Auto-close incomplete ``` code fences, $$ display math, and $ inline math delimiters."""
    if not text:
        return ""
    res = str(text)

    # 1. Close unclosed triple-backtick fenced blocks
    fence_count = 0
    i = 0
    n = len(res)
    while i < n - 2:
        if res[i : i + 3] == "```":
            # Count preceding backslashes
            bs = 0
            k = i - 1
            while k >= 0 and res[k] == "\\":
                bs += 1
                k -= 1
            if bs % 2 == 0:
                fence_count += 1
            i += 3
        else:
            i += 1
    if fence_count % 2 == 1:
        res = res.rstrip() + "\n```"

    # 2. Scan outside fenced & inline code for open $$ or $ math delimiters
    in_fence = False
    in_inline_code = False
    in_display_math = False
    in_inline_math = False
    i = 0
    n = len(res)
    while i < n:
        ch = res[i]
        if ch == "\\":
            i += 2
            continue
        if res[i : i + 3] == "```" and not in_inline_code:
            in_fence = not in_fence
            i += 3
            continue
        if in_fence:
            i += 1
            continue
        if ch == "`":
            in_inline_code = not in_inline_code
            i += 1
            continue
        if in_inline_code:
            i += 1
            continue
        if res[i : i + 2] == "$$":
            in_display_math = not in_display_math
            in_inline_math = False
            i += 2
            continue
        if ch == "\n" and i + 1 < n and res[i + 1] == "\n":
            in_inline_math = False
        if ch == "$" and not in_display_math:
            in_inline_math = not in_inline_math
        i += 1

    if in_display_math:
        res = res.rstrip() + "\n$$"
    elif in_inline_math:
        res = res.rstrip() + "$"
    return res
