"""Auto-generated MCQ quizzes and interactive flip-style flashcards from any chat."""

from __future__ import annotations

import json
import re
from typing import Any

from google.genai import types
import streamlit as st

from llm_helpers import build_candidate_models


def _parse_json(raw_text: str) -> dict[str, Any] | None:
    text = (raw_text or "").strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if fence:
        text = fence.group(1).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        obj = json.loads(text[start : end + 1])
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def validate_study_deck(data: dict[str, Any] | None) -> dict[str, Any] | None:
    """Validate structured MCQ + Flashcard JSON before rendering."""
    if not isinstance(data, dict):
        return None

    valid_mcqs: list[dict[str, Any]] = []
    for item in data.get("mcqs") or []:
        if not isinstance(item, dict):
            continue
        q = str(item.get("question") or "").strip()
        opts = [str(o).strip() for o in (item.get("options") or []) if str(o).strip()]
        try:
            cidx = int(item.get("correct_index"))
        except (TypeError, ValueError):
            continue
        if not q or len(opts) < 2 or cidx < 0 or cidx >= len(opts):
            continue
        wrong_raw = item.get("wrong_explanations") or []
        wrong_map: dict[int, str] = {}
        if isinstance(wrong_raw, list):
            for idx, txt in enumerate(wrong_raw):
                if idx != cidx and str(txt).strip():
                    wrong_map[idx] = str(txt).strip()
        elif isinstance(wrong_raw, dict):
            for k, txt in wrong_raw.items():
                try:
                    idx = int(k)
                    if idx != cidx and str(txt).strip():
                        wrong_map[idx] = str(txt).strip()
                except ValueError:
                    pass
        for idx in range(len(opts)):
            if idx != cidx and idx not in wrong_map:
                wrong_map[idx] = "This option does not satisfy the key condition or equation from the problem."

        valid_mcqs.append(
            {
                "question": q,
                "options": opts[:4],
                "correct_index": cidx,
                "correct_explanation": str(
                    item.get("correct_explanation") or "Matches the exact derivation."
                ).strip(),
                "wrong_explanations": wrong_map,
                "topic": str(item.get("topic") or "Concept Check").strip(),
            }
        )

    valid_cards: list[dict[str, str]] = []
    for card in data.get("flashcards") or []:
        if not isinstance(card, dict):
            continue
        front = str(card.get("front") or "").strip()
        back = str(card.get("back") or "").strip()
        if front and back:
            valid_cards.append(
                {
                    "front": front,
                    "back": back,
                    "topic": str(card.get("topic") or "Concept").strip(),
                }
            )

    if not valid_mcqs and not valid_cards:
        return None
    subj = str(data.get("subject") or "general").strip().lower()
    if subj not in ("math", "physics", "cs", "chem_bio", "general"):
        subj = "general"
    return {
        "title": str(data.get("title") or "STEM Study Deck").strip(),
        "subject": subj,
        "mcqs": valid_mcqs[:5],
        "flashcards": valid_cards[:6],
    }


def generate_study_deck(
    client,
    messages: list[dict[str, Any]],
    *,
    selected_model: str,
    level: str = "Undergraduate",
) -> dict[str, Any] | None:
    """Generate validated MCQs and flashcards from the current conversation."""
    excerpt = "\n".join(
        f"{'Student' if m.get('role') == 'user' else 'Tutor'}: {str(m.get('content') or '')[:700]}"
        for m in (messages or [])[-8:]
    )
    if not excerpt.strip():
        return None

    prompt = f"""Generate a focused {level} study quiz and flashcards from this conversation.

Conversation:
{excerpt}

Return ONLY valid JSON matching this schema:
{{
  "title": "Short title",
  "subject": "one of: math, physics, cs, chem_bio, general",
  "mcqs": [
    {{
      "question": "Clear question (LaTeX allowed with $...$)",
      "options": ["Option A", "Option B", "Option C", "Option D"],
      "correct_index": 0,
      "correct_explanation": "Why the correct answer works",
      "wrong_explanations": ["", "Why B is wrong", "Why C is wrong", "Why D is wrong"],
      "topic": "Short topic label"
    }}
  ],
  "flashcards": [
    {{
      "front": "Prompt or concept question",
      "back": "Concise answer, formula, or rule",
      "topic": "Short topic"
    }}
  ]
}}
Include 3 to 4 MCQs and 4 flashcards."""

    for mid in build_candidate_models(selected_model):
        try:
            resp = client.models.generate_content(
                model=mid,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.25,
                    response_mime_type="application/json",
                ),
            )
            deck = validate_study_deck(_parse_json(getattr(resp, "text", "") or ""))
            if deck:
                return deck
        except Exception:
            continue
    return None


def render_quiz_flashcard_dialog(
    deck: dict[str, Any],
    *,
    normalize_fn,
    on_record_quiz,
) -> None:
    """Render interactive graded MCQs (with per-distractor explanations) + flip flashcards."""
    tab_quiz, tab_cards = st.tabs(["Quiz (MCQs)", "Flashcards"])

    with tab_quiz:
        mcqs = deck.get("mcqs") or []
        if not mcqs:
            st.info("No multiple-choice questions were generated for this chat yet.")
        else:
            answers_map: dict[int, int] = st.session_state.setdefault("quiz_answers", {})
            submitted = bool(st.session_state.get("quiz_submitted", False))

            for idx, q in enumerate(mcqs):
                st.markdown(f"**Q{idx + 1}.** {normalize_fn(q['question'])}")
                choice_label = st.radio(
                    f"Select answer for Q{idx + 1}",
                    options=list(range(len(q["options"]))),
                    format_func=lambda opt_i, opts=q["options"]: opts[opt_i],
                    index=answers_map.get(idx, None),
                    key=f"quiz_radio_{idx}",
                    disabled=submitted,
                    label_visibility="collapsed",
                )
                if choice_label is not None:
                    answers_map[idx] = int(choice_label)

                if submitted:
                    chosen = answers_map.get(idx)
                    cidx = q["correct_index"]
                    if chosen == cidx:
                        st.success(f"Correct! {q['correct_explanation']}")
                    else:
                        why_wrong = q["wrong_explanations"].get(
                            chosen, "Review the underlying formula carefully."
                        )
                        if chosen is None:
                            st.warning(f"No answer selected. Correct: **{q['options'][cidx]}** — {q['correct_explanation']}")
                        else:
                            st.error(f"Why **{q['options'][chosen]}** is incorrect: {why_wrong}")
                            st.info(f"Correct answer (**{q['options'][cidx]}**): {q['correct_explanation']}")

                    with st.expander("Why each wrong option is incorrect"):
                        for opt_i, opt_txt in enumerate(q["options"]):
                            if opt_i != cidx:
                                st.markdown(f"- **{opt_txt}:** {q['wrong_explanations'].get(opt_i, '')}")
                st.divider()

            if not submitted:
                if st.button("Grade Quiz", type="primary", width="stretch", key="quiz_grade_btn"):
                    st.session_state.quiz_submitted = True
                    correct_cnt = sum(
                        1 for idx, q in enumerate(mcqs) if answers_map.get(idx) == q["correct_index"]
                    )
                    missed = [
                        {
                            "subject": deck.get("subject", "general"),
                            "topic": q["topic"],
                            "question": q["question"],
                            "your_answer": q["options"][answers_map[idx]] if idx in answers_map else "(skipped)",
                            "tip": q["correct_explanation"],
                        }
                        for idx, q in enumerate(mcqs)
                        if answers_map.get(idx) != q["correct_index"]
                    ]
                    on_record_quiz(
                        subject=deck.get("subject", "general"),
                        correct=correct_cnt,
                        total=len(mcqs),
                        missed_items=missed,
                    )
                    st.rerun(scope="fragment")
            else:
                correct_cnt = sum(
                    1 for idx, q in enumerate(mcqs) if answers_map.get(idx) == q["correct_index"]
                )
                st.metric("Quiz Score", f"{correct_cnt} / {len(mcqs)}")
                if st.button("Retake Quiz", width="stretch", key="quiz_retake_btn"):
                    st.session_state.quiz_submitted = False
                    st.session_state.quiz_answers = {}
                    st.rerun(scope="fragment")

    with tab_cards:
        cards = deck.get("flashcards") or []
        if not cards:
            st.info("No flashcards available for this session yet.")
            return
        idx = int(st.session_state.get("flashcard_idx", 0)) % len(cards)
        flipped = bool(st.session_state.get("flashcard_flipped", False))
        card = cards[idx]

        side_lbl = "ANSWER (Back)" if flipped else "PROMPT (Front)"
        side_color = "#10B981" if flipped else "#8AB4F8"
        body_text = card["back"] if flipped else card["front"]

        st.html(f"""
        <div style="
          padding: 24px 20px;
          border-radius: 18px;
          background: linear-gradient(135deg, rgba(30,31,36,0.95), rgba(22,23,28,0.98));
          border: 1px solid {side_color}55;
          box-shadow: 0 10px 28px rgba(0,0,0,0.35);
          min-height: 150px;
          display: flex;
          flex-direction: column;
          justify-content: center;
          align-items: center;
          text-align: center;
          gap: 8px;
        ">
          <span style="font-size:0.72rem;font-weight:700;letter-spacing:0.08em;color:{side_color};">{side_lbl} · {card['topic']}</span>
        </div>
        """)
        st.markdown(normalize_fn(body_text))

        c_prev, c_flip, c_next = st.columns(3, gap="small")
        with c_prev:
            if st.button("← Prev", key="fc_prev", width="stretch"):
                st.session_state.flashcard_idx = (idx - 1) % len(cards)
                st.session_state.flashcard_flipped = False
                st.rerun(scope="fragment")
        with c_flip:
            if st.button("Flip card", type="primary", key="fc_flip", width="stretch"):
                st.session_state.flashcard_flipped = not flipped
                st.rerun(scope="fragment")
        with c_next:
            if st.button("Next →", key="fc_next", width="stretch"):
                st.session_state.flashcard_idx = (idx + 1) % len(cards)
                st.session_state.flashcard_flipped = False
                st.rerun(scope="fragment")
        st.caption(f"Card {idx + 1} of {len(cards)}")
