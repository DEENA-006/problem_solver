"""Per-user STEM progress tracker, streak counter, and weak-topic mistake review."""

from __future__ import annotations

from datetime import date, timedelta
import time
from typing import Any
import uuid

import streamlit as st

import chat_memory

SUBJECT_LABELS = {
    "math": "Mathematics",
    "physics": "Physics",
    "cs": "Computer Science",
    "chem_bio": "Chemistry & Biology",
    "general": "General STEM",
}


def empty_progress() -> dict[str, Any]:
    return {
        "streak_days": 0,
        "last_active_date": "",
        "subjects": {
            k: {"solved": 0, "quiz_correct": 0, "quiz_total": 0}
            for k in SUBJECT_LABELS
        },
        "mistakes": [],
    }


def _normalize_progress(raw: dict[str, Any] | None) -> dict[str, Any]:
    base = empty_progress()
    if not isinstance(raw, dict):
        return base
    base["streak_days"] = int(raw.get("streak_days") or 0)
    base["last_active_date"] = str(raw.get("last_active_date") or "")
    raw_sub = raw.get("subjects") or {}
    for k in SUBJECT_LABELS:
        if isinstance(raw_sub.get(k), dict):
            base["subjects"][k] = {
                "solved": int(raw_sub[k].get("solved") or 0),
                "quiz_correct": int(raw_sub[k].get("quiz_correct") or 0),
                "quiz_total": int(raw_sub[k].get("quiz_total") or 0),
            }
    base["mistakes"] = [m for m in (raw.get("mistakes") or []) if isinstance(m, dict)][:50]
    return base


def _touch_streak(prog: dict[str, Any], today_str: str | None = None) -> None:
    today = date.fromisoformat(today_str) if today_str else date.today()
    last_s = prog.get("last_active_date") or ""
    if last_s == today.isoformat():
        return
    if last_s == (today - timedelta(days=1)).isoformat():
        prog["streak_days"] = int(prog.get("streak_days") or 0) + 1
    else:
        prog["streak_days"] = 1
    prog["last_active_date"] = today.isoformat()


def get_user_progress(user_key: str) -> dict[str, Any]:
    return _normalize_progress(chat_memory.load_progress_data(user_key))


def _norm_subject(subject: str | None) -> str:
    s = (subject or "general").strip().lower()
    if s in ("chemistry", "biology", "chem", "bio"):
        return "chem_bio"
    return s if s in SUBJECT_LABELS else "general"


def record_problem_solved(user_key: str, subject: str = "general") -> dict[str, Any]:
    prog = get_user_progress(user_key)
    subj = _norm_subject(subject)
    _touch_streak(prog)
    prog["subjects"][subj]["solved"] += 1
    chat_memory.save_progress_data(user_key, prog)
    return prog


def record_mistake_or_practice(
    user_key: str,
    *,
    subject: str,
    topic: str,
    question: str,
    your_answer: str,
    is_correct: bool,
    tip: str = "",
) -> dict[str, Any]:
    prog = get_user_progress(user_key)
    subj = _norm_subject(subject)
    _touch_streak(prog)
    if is_correct:
        prog["subjects"][subj]["solved"] += 1
    else:
        prog["mistakes"].insert(
            0,
            {
                "id": str(uuid.uuid4())[:8],
                "subject": subj,
                "topic": topic or "STEM Review",
                "question": question[:320],
                "your_answer": your_answer[:180],
                "tip": tip[:260],
                "ts": time.time(),
            },
        )
        prog["mistakes"] = prog["mistakes"][:50]
    chat_memory.save_progress_data(user_key, prog)
    return prog


def record_quiz_result(
    user_key: str,
    *,
    subject: str,
    correct: int,
    total: int,
    missed_items: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    prog = get_user_progress(user_key)
    subj = _norm_subject(subject)
    _touch_streak(prog)
    prog["subjects"][subj]["quiz_correct"] += max(0, int(correct))
    prog["subjects"][subj]["quiz_total"] += max(0, int(total))
    for miss in missed_items or []:
        prog["mistakes"].insert(
            0,
            {
                "id": str(uuid.uuid4())[:8],
                "subject": _norm_subject(miss.get("subject")) if miss.get("subject") else subj,
                "topic": str(miss.get("topic") or "Quiz Review"),
                "question": str(miss.get("question") or "")[:320],
                "your_answer": str(miss.get("your_answer") or "")[:180],
                "tip": str(miss.get("tip") or "")[:260],
                "ts": time.time(),
            },
        )
    prog["mistakes"] = prog["mistakes"][:50]
    chat_memory.save_progress_data(user_key, prog)
    return prog


def remove_mistake(user_key: str, mistake_id: str) -> dict[str, Any]:
    prog = get_user_progress(user_key)
    prog["mistakes"] = [m for m in prog["mistakes"] if m.get("id") != mistake_id]
    chat_memory.save_progress_data(user_key, prog)
    return prog


def render_progress_dialog(user_key: str, *, on_review_mistake) -> None:
    """Render student progress dashboard & Mistakes to Review inside dialog."""
    prog = get_user_progress(user_key)
    total_solved = sum(s["solved"] for s in prog["subjects"].values())
    q_correct = sum(s["quiz_correct"] for s in prog["subjects"].values())
    q_total = sum(s["quiz_total"] for s in prog["subjects"].values())
    acc_str = f"{round((q_correct / q_total) * 100)}%" if q_total else "—"

    c1, c2, c3 = st.columns(3)
    c1.metric("Problems Solved", total_solved)
    c2.metric("Quiz Accuracy", acc_str, f"{q_correct}/{q_total}" if q_total else None)
    c3.metric("Study Streak", f"{prog['streak_days']}d")

    st.subheader("By Subject", divider="gray")
    for k, label in SUBJECT_LABELS.items():
        stats = prog["subjects"][k]
        if stats["solved"] == 0 and stats["quiz_total"] == 0:
            continue
        q_note = (
            f" · Quiz {stats['quiz_correct']}/{stats['quiz_total']}"
            if stats["quiz_total"]
            else ""
        )
        st.markdown(f"- **{label}**: {stats['solved']} solved{q_note}")

    if total_solved == 0 and q_total == 0:
        st.caption("Ask STEM questions, check Practice problems, or take a Quiz to build your study stats.")

    st.subheader("Mistakes to Review", divider="gray")
    mistakes = prog.get("mistakes") or []
    if not mistakes:
        st.success("No unreviewed mistakes right now.")
        return

    for idx, m in enumerate(mistakes[:12]):
        mid = m.get("id", str(idx))
        subj_lbl = SUBJECT_LABELS.get(m.get("subject", "general"), "STEM")
        with st.container(border=True):
            st.markdown(f"**{m.get('topic', 'Topic')}** · `{subj_lbl}`")
            st.caption(m.get("question", ""))
            if m.get("tip"):
                st.markdown(f"*Takeaway:* {m['tip']}")
            b1, b2 = st.columns(2, gap="small")
            with b1:
                if st.button("Practice again", key=f"rev_prac_{mid}", width="stretch"):
                    on_review_mistake(m)
            with b2:
                if st.button("Mark mastered", key=f"rev_done_{mid}", width="stretch"):
                    remove_mistake(user_key, mid)
                    st.rerun(scope="fragment")
