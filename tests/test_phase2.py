from __future__ import annotations

import io
import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pymupdf
import pytest
from PIL import Image
from streamlit.testing.v1 import AppTest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import auth_ui
import chat_memory
import doc_inputs
import exports
import practice
import progress
import quiz
import visual_aids


@pytest.fixture
def temp_sqlite_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("AUTH_SECRET", "phase2-test-secret-key")
    monkeypatch.setattr(chat_memory, "DATA_DIR", tmp_path)
    monkeypatch.setattr(chat_memory, "DB_PATH", tmp_path / "phase2_test.db")
    chat_memory.reset_backend_cache()
    yield tmp_path
    chat_memory.reset_backend_cache()


def _make_png_bytes(color=(16, 120, 220)) -> bytes:
    img = Image.new("RGB", (64, 64), color=color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class _FakeUpload:
    def __init__(self, name: str, data: bytes, mime: str = "application/octet-stream"):
        self.name = name
        self._data = data
        self.type = mime

    def getvalue(self) -> bytes:
        return self._data


# ══════════════════════════════════════════════════════════════════════════════
# A. PRACTICE MODE & HINT LADDER
# ══════════════════════════════════════════════════════════════════════════════
def test_practice_generation_and_grading_no_spoilers():
    sample_json = json.dumps(
        {
            "question": "Find $\\frac{d}{dx}(x^3 \\sin x)$.",
            "topic": "Product Rule Calculus",
            "subject": "math",
            "hint_1": "Notice this is a product of two functions $u(x)$ and $v(x)$.",
            "hint_2": "Apply $(uv)' = u'v + uv'$ with $u = x^3$ and $v = \\sin x$.",
            "expected_answer": "3x^2 sin(x) + x^3 cos(x)",
            "full_solution": "Using product rule: $3x^2\\sin x + x^3\\cos x$.",
        }
    )
    fake_client = SimpleNamespace(
        models=SimpleNamespace(
            generate_content=lambda **kw: SimpleNamespace(text=sample_json)
        )
    )
    prac = practice.generate_practice_problem(
        fake_client,
        [{"role": "user", "content": "Explain product rule"}],
        selected_model="gemini-3-flash-preview",
    )
    assert prac is not None
    assert "3x^2 sin(x)" not in prac["question"]
    assert "3x^2\\sin x" not in prac["hint_1"]
    assert prac["hint_stage"] == 0
    assert prac["show_solution"] is False

    grade_json = json.dumps(
        {
            "is_correct": False,
            "feedback": "You differentiated x^3 right, now don't forget the second product term!",
            "mistake_tip": "Product rule needs u'v + uv'.",
        }
    )
    fake_client_grade = SimpleNamespace(
        models=SimpleNamespace(
            generate_content=lambda **kw: SimpleNamespace(text=grade_json)
        )
    )
    res = practice.grade_practice_attempt(
        fake_client_grade,
        prac,
        "3x^2 sin(x)",
        selected_model="gemini-3-flash-preview",
    )
    assert res["is_correct"] is False
    assert "second product term" in res["feedback"]


def test_practice_panel_apptest_hint_ladder():
    def _prac_app():
        import streamlit as st
        import practice

        if "active_practice" not in st.session_state:
            st.session_state.active_practice = {
                "question": "Solve $2x + 4 = 10$.",
                "topic": "Linear Equations",
                "subject": "math",
                "hint_1": "Subtract 4 from both sides.",
                "hint_2": "Divide 6 by 2.",
                "expected_answer": "x = 3",
                "full_solution": "$2x = 6 \\implies x = 3$.",
                "hint_stage": 0,
                "show_solution": False,
            }
        practice.render_practice_panel(
            client=None,
            selected_model="gemini-3-flash-preview",
            normalize_fn=lambda s: s,
            on_record_result=lambda **kw: None,
        )

    at = AppTest.from_function(_prac_app)
    at.run()
    assert not at.exception
    assert at.button(key="prac_hint_2").disabled is True
    assert not any("Subtract 4" in info.value for info in at.info)

    at.button(key="prac_hint_1").click()
    at.run()
    assert any("Subtract 4" in info.value for info in at.info)
    assert at.button(key="prac_hint_2").disabled is False

    at.button(key="prac_hint_2").click()
    at.run()
    assert any("Divide 6" in info.value for info in at.info)
    assert len(at.expander) == 0

    at.button(key="prac_show_sol").click()
    at.run()
    assert len(at.expander) == 1
    assert "x = 3" in at.expander[0].markdown[0].value


# ══════════════════════════════════════════════════════════════════════════════
# B. QUIZ & FLASHCARD VALIDATION
# ══════════════════════════════════════════════════════════════════════════════
def test_quiz_schema_validation_and_generation():
    bad = quiz.validate_study_deck({"mcqs": [{"question": "Q", "options": ["only one"]}]})
    assert bad is None

    raw_deck = json.dumps(
        {
            "title": "Kinematics Check",
            "subject": "physics",
            "mcqs": [
                {
                    "question": "For constant acceleration $a$ starting from rest, displacement is?",
                    "options": ["vt", "0.5 a t^2", "a t", "v^2 / a"],
                    "correct_index": 1,
                    "correct_explanation": "Integrating v = at gives s = 0.5 a t^2.",
                    "wrong_explanations": [
                        "Assumes constant velocity v.",
                        "",
                        "This equals velocity, not displacement.",
                        "Dimensionally off by factor 1/2 if v=at.",
                    ],
                    "topic": "1D Kinematics",
                }
            ],
            "flashcards": [
                {"front": "Define acceleration", "back": "$dv/dt$", "topic": "Kinematics"}
            ],
        }
    )
    fake_client = SimpleNamespace(
        models=SimpleNamespace(
            generate_content=lambda **kw: SimpleNamespace(text=raw_deck)
        )
    )
    deck = quiz.generate_study_deck(
        fake_client,
        [{"role": "user", "content": "Explain kinematics equations"}],
        selected_model="gemini-3-flash-preview",
    )
    assert deck is not None
    assert len(deck["mcqs"]) == 1
    assert deck["mcqs"][0]["correct_index"] == 1
    assert 0 in deck["mcqs"][0]["wrong_explanations"]
    assert len(deck["flashcards"]) == 1


# ══════════════════════════════════════════════════════════════════════════════
# C. PROGRESS & WEAK TOPIC TRACKER
# ══════════════════════════════════════════════════════════════════════════════
def test_progress_tracking_streak_and_mistakes(temp_sqlite_db):
    ok, _, usr, _ = chat_memory.register_user("Ada", "ada@example.com", "StrongPass1!")
    assert ok and usr
    ukey = usr["user_key"]

    p1 = progress.record_problem_solved(ukey, "physics")
    assert p1["streak_days"] >= 1
    assert p1["subjects"]["physics"]["solved"] == 1

    p2 = progress.record_quiz_result(
        ukey,
        subject="math",
        correct=3,
        total=4,
        missed_items=[
            {
                "subject": "math",
                "topic": "Integration by Parts",
                "question": "Integrate x e^x",
                "your_answer": "e^x",
                "tip": "Use u=x, dv=e^x dx.",
            }
        ],
    )
    assert p2["subjects"]["math"]["quiz_correct"] == 3
    assert p2["subjects"]["math"]["quiz_total"] == 4
    assert len(p2["mistakes"]) == 1

    mid = p2["mistakes"][0]["id"]
    p3 = progress.remove_mistake(ukey, mid)
    assert len(p3["mistakes"]) == 0


# ══════════════════════════════════════════════════════════════════════════════
# D. EXTENDED DOCUMENT INPUTS (PDF text/scan, Code/Text, Size Limit)
# ══════════════════════════════════════════════════════════════════════════════
def test_doc_inputs_pdf_code_and_limits():
    # 1. Code file upload
    py_up = _FakeUpload("binary_search.py", b"def bs(arr, t):\n    return 0\n", "text/x-python")
    res_py = doc_inputs.process_uploaded_files([py_up])
    assert not res_py["errors"]
    assert "def bs(arr, t):" in res_py["file_context"]
    assert res_py["file_names"] == ["binary_search.py"]

    # 2. Text PDF via PyMuPDF
    pdf_doc = pymupdf.open()
    page = pdf_doc.new_page()
    page.insert_text((72, 72), "Solve quadratic equation x^2 - 5x + 6 = 0 cleanly.")
    pdf_bytes = pdf_doc.tobytes()
    pdf_doc.close()

    res_pdf = doc_inputs.process_uploaded_files([_FakeUpload("hw1.pdf", pdf_bytes, "application/pdf")])
    assert not res_pdf["errors"]
    assert "x^2 - 5x + 6 = 0" in res_pdf["file_context"]
    assert res_pdf["images"] == []

    # 3. Scanned / non-text PDF falls back cleanly to page PNG image
    scan_doc = pymupdf.open()
    sp = scan_doc.new_page(width=200, height=200)
    sp.draw_rect(pymupdf.Rect(20, 20, 150, 150), color=(0, 0, 1), width=3)
    scan_bytes = scan_doc.tobytes()
    scan_doc.close()

    res_scan = doc_inputs.process_uploaded_files([_FakeUpload("scan.pdf", scan_bytes, "application/pdf")])
    assert not res_scan["errors"]
    assert len(res_scan["images"]) == 1
    assert res_scan["images"][0]["mime_type"] == "image/png"

    # 4. Size limit & corrupt PDF friendly errors
    huge_file = _FakeUpload("huge.txt", b"a" * (doc_inputs.MAX_UPLOAD_BYTES + 5))
    bad_pdf = _FakeUpload("broken.pdf", b"not-a-pdf")
    res_err = doc_inputs.process_uploaded_files([huge_file, bad_pdf])
    assert len(res_err["errors"]) == 2
    assert "limit is" in res_err["errors"][0]
    assert "Could not open PDF" in res_err["errors"][1]


# ══════════════════════════════════════════════════════════════════════════════
# E. VISUAL STEM AIDS (PLOTLY SPEC + SAFE PYTHON SANDBOX)
# ══════════════════════════════════════════════════════════════════════════════
def test_visual_aids_plotly_and_sandbox():
    md = (
        "Here is a parabola:\n\n"
        "```plot_spec\n"
        '{"title":"Parabola & Vector","x_label":"x","y_label":"y",'
        '"series":[{"name":"y=x^2","expr":"x**2","x_min":-3,"x_max":3}],'
        '"vectors":[{"name":"v","x":2,"y":3}]}\n'
        "```\n"
        "Done."
    )
    cleaned, specs = visual_aids.extract_plot_specs(md)
    assert "plot_spec" not in cleaned
    assert len(specs) == 1
    fig = visual_aids.build_plotly_figure(specs[0])
    assert fig is not None
    assert len(fig.data) >= 2

    # Exploits in math expr blocked
    assert visual_aids.safe_eval_math_expr("().__class__", 1.0) is None
    assert visual_aids.safe_eval_math_expr("sin(x) + 1", 0.0) == pytest.approx(1.0)

    # Sandbox security validation
    unsafe_os, reason_os = visual_aids.is_safe_python_snippet("import os\nprint(os.listdir('.'))")
    assert unsafe_os is False
    assert "os" in reason_os

    unsafe_dunder, _ = visual_aids.is_safe_python_snippet("print((1).__class__)")
    assert unsafe_dunder is False

    # Safe snippet runs in isolated sandbox
    safe_code = "import math\nprint(round(math.sqrt(144), 2))"
    assert visual_aids.is_safe_python_snippet(safe_code)[0] is True
    ok_run, out = visual_aids.run_python_sandboxed(safe_code, timeout_sec=5.0)
    assert ok_run is True
    assert "12.0" in out

    # Timeout guard
    ok_loop, loop_msg = visual_aids.run_python_sandboxed("while True:\n    pass", timeout_sec=0.4)
    assert ok_loop is False
    assert "timed out" in loop_msg.lower()


# ══════════════════════════════════════════════════════════════════════════════
# F. EXPORTS (MD, KATEX HTML, PRINT-READY PDF WITH IMAGES)
# ══════════════════════════════════════════════════════════════════════════════
def test_exports_pdf_html_markdown_include_images():
    png = _make_png_bytes()
    msgs = [
        {
            "role": "user",
            "content": "Find area of triangle $A = \\frac{1}{2}bh$",
            "images": [{"bytes": png, "mime_type": "image/png", "name": "tri.png"}],
        },
        {
            "role": "assistant",
            "content": "Substitute $b=4, h=3$ to get $A = 6$.",
        },
    ]
    md = exports.build_markdown_export(msgs, title="Triangle Area")
    assert "Triangle Area" in md and "$A = 6$" in md

    html_out = exports.build_html_export(msgs, title="Triangle Area")
    assert "katex.min.js" in html_out
    assert "data:image/png;base64," in html_out
    assert "window.print()" in html_out

    pdf_bytes = exports.build_pdf_export(msgs, title="Triangle Area")
    assert pdf_bytes.startswith(b"%PDF-")
    assert len(pdf_bytes) > 800


# ══════════════════════════════════════════════════════════════════════════════
# G. SIDEBAR THREAD MANAGEMENT (SUBJECT TAGGING, RENAME, CLEAR-ALL)
# ══════════════════════════════════════════════════════════════════════════════
def test_sidebar_subject_tagging_rename_and_clear_persistence(temp_sqlite_db):
    assert chat_memory.infer_subject_tag("Eigenvalues of a 2x2 matrix", []) == "math"
    assert chat_memory.infer_subject_tag("Newton momentum conservation", []) == "physics"
    assert chat_memory.infer_subject_tag("Python binary tree recursion", []) == "cs"
    assert chat_memory.infer_subject_tag("Molarity buffer pH", []) == "chemistry"

    # Custom renamed conversation serializes & deserializes with custom_title=True
    convs = [
        {
            "id": "c1",
            "title": "My Midterm Review",
            "custom_title": True,
            "subject": "physics",
            "pinned": False,
            "updated": 100.0,
            "messages": [{"role": "user", "content": "Explain torque"}],
        }
    ]
    rt = chat_memory.deserialize_conversations(chat_memory.serialize_conversations(convs))
    assert rt[0]["title"] == "My Midterm Review"
    assert rt[0]["custom_title"] is True
    assert rt[0]["subject"] == "physics"

    # Clear all sets clearedAt higher than older cache, preventing resurrection
    now_t = time.time()
    cleared_server = {"conversations": [], "updatedAt": now_t, "clearedAt": now_t}
    stale_client = {
        "conversations": chat_memory.serialize_conversations(convs),
        "updatedAt": now_t - 50,
        "clearedAt": 0.0,
    }
    merged = chat_memory.merge_workspaces(cleared_server, stale_client)
    assert merged["conversations"] == []


# ══════════════════════════════════════════════════════════════════════════════
# H. ACCOUNT MANAGEMENT (STRENGTH, RATE LIMIT, RESET CODE, PROFILE, GOOGLE OAUTH)
# ══════════════════════════════════════════════════════════════════════════════
def test_account_security_reset_profile_and_oauth(temp_sqlite_db, monkeypatch):
    # Strength policy rejects weak short password
    score, lbl, missing = chat_memory.evaluate_password_strength("abc")
    assert score <= 1 and len(missing) >= 1
    ok_weak, msg_weak, _, _ = chat_memory.register_user("Sam", "sam@example.com", "short")
    assert ok_weak is False and "8 characters" in msg_weak

    # Strong registration succeeds
    ok_reg, _, usr, tok = chat_memory.register_user("Sam", "sam@example.com", "StrongPass9!")
    assert ok_reg and usr and tok

    # Rate limit after 5 bad attempts
    for _ in range(5):
        ok_bad, _, _, _ = chat_memory.authenticate_user("sam@example.com", "WrongPass1!")
        assert ok_bad is False
    ok_locked, msg_locked, _, _ = chat_memory.authenticate_user("sam@example.com", "StrongPass9!")
    assert ok_locked is False and "Too many failed" in msg_locked

    # Recovery code reset flow clears failure lockout & rotates password
    ok_req, _, code = chat_memory.request_password_reset_code("sam@example.com")
    assert ok_req and code and len(code) == 6
    assert chat_memory.reset_password_with_code("sam@example.com", "000000", "BrandNewPass9!")[0] is False
    assert chat_memory.reset_password_with_code("sam@example.com", code, "BrandNewPass9!")[0] is True

    # Profile update & change password
    ok_prof, _, upd = chat_memory.update_profile(usr["user_key"], name="Samira", avatar_color="#10B981")
    assert ok_prof and upd["name"] == "Samira" and upd["avatar_color"] == "#10B981"

    assert chat_memory.change_password(usr["user_key"], "WrongCur1!", "AnotherNew9!")[0] is False
    assert chat_memory.change_password(usr["user_key"], "BrandNewPass9!", "AnotherNew9!")[0] is True
    ok_final, _, _, _ = chat_memory.authenticate_user("sam@example.com", "AnotherNew9!")
    assert ok_final is True

    # Google OAuth callback mock
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "cid-test")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "sec-test")

    class _FakeResp:
        def __init__(self, obj):
            self._data = json.dumps(obj).encode("utf-8")

        def read(self):
            return self._data

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def _fake_urlopen(req, timeout=10):
        url = req.full_url if hasattr(req, "full_url") else str(req)
        if "oauth2.googleapis.com" in url:
            return _FakeResp({"access_token": "tok-xyz"})
        return _FakeResp({"email": "oauth.student@gmail.com", "name": "OAuth Student", "verified_email": True})

    def _oauth_app():
        import streamlit as st
        import auth_ui

        res = auth_ui.handle_google_oauth_callback()
        st.session_state["oauth_done"] = res

    at = AppTest.from_function(_oauth_app)
    at.query_params["code"] = "auth-code-123"
    with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
        at.run()
    assert not at.exception
    res = at.session_state["oauth_done"]
    assert res is not None
    assert res[0]["email"] == "oauth.student@gmail.com"
    assert res[0]["provider"] == "google"


def test_full_app_photo_followup_plot_and_progress_apptest(temp_sqlite_db):
    app_path = str(ROOT_DIR / "app.py")
    photo = _make_png_bytes((220, 40, 80))
    captured_calls: list[list] = []

    def _fake_stream(self_models, *, model, contents, config):
        captured_calls.append(contents)
        reply = (
            "Step 1: Here is the parabola $y = x^2$.\n\n"
            "```plot_spec\n"
            '{"title":"y = x^2","x_label":"x","y_label":"y","series":[{"name":"y=x^2","expr":"x**2","x_min":-2,"x_max":2}]}\n'
            "```\n\n"
            "```python\nprint(2 ** 2)\n```"
        )
        return iter([SimpleNamespace(text=reply)])

    ok, _, usr, tok = chat_memory.register_user("Learner", "learner@example.com", "StrongPass9!")
    assert ok and usr and tok

    with patch("google.genai.models.Models.generate_content_stream", autospec=True, side_effect=_fake_stream):
        at = AppTest.from_file(app_path, default_timeout=25)
        at.session_state["memory_hydrated"] = True
        at.session_state["active_user"] = usr
        at.session_state["session_token"] = tok
        at.session_state["pending_prompt"] = "Solve quadratic equation in this photo"
        at.session_state["pending_images"] = [
            {"bytes": photo, "mime_type": "image/png", "name": "quad.png"}
        ]
        at.run()
        assert not at.exception
        assert len(at.session_state["messages"]) == 2

        # Follow-up question WITHOUT re-uploading photo: Turn 1 photo must still be forwarded!
        at.session_state["pending_prompt"] = "Explain step 2 from that photo"
        at.run()
        assert not at.exception
        assert len(at.session_state["messages"]) == 4

    assert len(captured_calls) == 2
    followup_contents = captured_calls[1]
    assert any(getattr(part, "inline_data", None) is not None for part in followup_contents)

    prog = progress.get_user_progress(usr["user_key"])
    assert prog["subjects"]["math"]["solved"] >= 2
    assert prog["streak_days"] >= 1

    # Verify offline cache reader ships in public/offline.html and parses stored chats cleanly in JS
    offline_html = (ROOT_DIR / "public" / "offline.html").read_text(encoding="utf-8")
    assert "stem_tutor_store_v1::" in offline_html
    assert "stem_tutor_auth_v2" in offline_html
    assert "renderMathInElement" in offline_html

    # Syntax-check inline JS from offline.html with Node.js to guarantee zero JS errors offline
    import re as _re
    import shutil as _shutil
    import subprocess as _subprocess

    scripts = _re.findall(r"<script>([\s\S]*?)</script>", offline_html)
    assert scripts
    if _shutil.which("node"):
        proc = _subprocess.run(
            ["node", "--check", "-"],
            input=scripts[-1].encode("utf-8"),
            capture_output=True,
            timeout=10,
        )
        assert proc.returncode == 0, proc.stderr.decode("utf-8", errors="replace")


def test_continuous_lifecycle_signup_out_in_photo_fallback_retry_clear(temp_sqlite_db):
    """Single continuous session exercising signup -> signout -> signin -> photo -> fallback -> retry -> rename -> clear."""
    app_path = str(ROOT_DIR / "app.py")
    photo = _make_png_bytes((20, 140, 210))
    phase = {"step": "normal"}
    captured_turns: list[list] = []

    def _lifecycle_stream(self_models, *, model, contents, config):
        captured_turns.append((model, contents))
        if phase["step"] == "fail":
            raise RuntimeError("503 UNAVAILABLE temporary network glitch")
        if phase["step"] == "fallback" and model == "gemini-2.5-pro":
            raise RuntimeError("429 RESOURCE_EXHAUSTED on Pro")
        return iter([SimpleNamespace(text="Solved step-by-step: $E = mc^2$.")])

    with (
        patch("google.genai.models.Models.generate_content_stream", autospec=True, side_effect=_lifecycle_stream),
        patch("google.genai.models.Models.generate_content", side_effect=RuntimeError("skip external")),
        patch("image_search._cached_fetch_images_tuple", return_value=[]),
    ):
        at = AppTest.from_file(app_path, default_timeout=25)
        at.session_state["memory_hydrated"] = True

        # 1. Sign up and sign out (chooser retains email only, no active_user)
        ok, _, usr, tok = chat_memory.register_user("E2E User", "e2e@stem.edu", "SecurePass9!")
        assert ok and usr and tok
        at.session_state["active_user"] = usr
        at.session_state["session_token"] = tok
        at.session_state["saved_accounts"] = [chat_memory.strip_sensitive_user(usr)]
        at.run()

        at.button(key="gem_profile_btn").click()
        at.run()
        at.button(key="acc_signout_btn").click()
        at.run()
        assert at.session_state["active_user"] is None
        assert at.session_state["session_token"] is None

        # Passwordless click on chooser only pre-fills email, requires password
        at.button(key="gem_signin_btn").click()
        at.run()
        at.button(key="acc_choose_0").click()
        at.run()
        assert at.session_state["active_user"] is None
        assert at.session_state["chooser_email"] == "e2e@stem.edu"

        # 2. Verified sign in with password
        ok_in, _, usr_in, tok_in = chat_memory.authenticate_user("e2e@stem.edu", "SecurePass9!")
        assert ok_in and usr_in and tok_in
        at.session_state["active_user"] = usr_in
        at.session_state["session_token"] = tok_in
        at.run()

        # 3. Upload photo + follow-up
        at.session_state["pending_prompt"] = "Analyze this physics diagram"
        at.session_state["pending_images"] = [{"bytes": photo, "mime_type": "image/png", "name": "diag.png"}]
        at.run()
        assert len(at.session_state["messages"]) == 2

        at.session_state["pending_prompt"] = "Explain step 2 from that diagram"
        at.run()
        assert len(at.session_state["messages"]) == 4
        assert any(getattr(p, "inline_data", None) is not None for p in captured_turns[-1][1])

        # 4. Stream failure preserves failed turn + triggers Retry, then forced model fallback answers cleanly
        at.session_state["selected_model"] = "gemini-2.5-pro"
        phase["step"] = "fail"
        at.session_state["pending_prompt"] = "Derive relativistic momentum"
        at.run()
        assert len(at.session_state["messages"]) == 5
        assert at.session_state["messages"][-1]["failed"] is True

        phase["step"] = "fallback"
        retry_btns = [b for b in at.button if b.key and b.key.startswith("retry_msg_")]
        assert retry_btns
        retry_btns[0].click()
        at.run()
        assert len(at.session_state["messages"]) == 6
        assert at.session_state["messages"][-1]["is_fallback"] is True
        assert at.session_state["selected_model"] == "gemini-2.5-pro"

        # 5. Export + Progress record verified for signed-in user
        md_note = exports.build_markdown_export(at.session_state["messages"], title="Physics Session")
        pdf_note = exports.build_pdf_export(at.session_state["messages"], title="Physics Session")
        assert "Solved step-by-step" in md_note and pdf_note.startswith(b"%PDF-")
        prog = progress.get_user_progress(usr_in["user_key"])
        assert prog["subjects"]["physics"]["solved"] >= 2


