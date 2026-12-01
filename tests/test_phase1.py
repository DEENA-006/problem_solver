"""Automated pytest suite verifying all Phase 1 bug fixes and PWA endpoints."""

from __future__ import annotations

import io
from pathlib import Path
import time
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image
import pytest
from starlette.testclient import TestClient
from streamlit.testing.v1 import AppTest

import chat_memory
import llm_helpers
import pwa_server

APP_PATH = str(Path(__file__).resolve().parents[1] / "app.py")


def _make_png_bytes(color=(66, 133, 244), size=(120, 120)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture
def isolated_db(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("AUTH_SECRET", "unit-test-secret-key")
    monkeypatch.setattr(chat_memory, "DATA_DIR", tmp_path)
    monkeypatch.setattr(chat_memory, "DB_PATH", tmp_path / "test_memory.db")
    chat_memory.reset_backend_cache()
    yield tmp_path
    chat_memory.reset_backend_cache()


def test_model_catalog_and_fallback_mapping():
    for fb in llm_helpers.FALLBACK_SEQUENCE:
        assert fb in llm_helpers.MODEL_OPTIONS
        friendly = llm_helpers.get_model_friendly_name(fb)
        assert "gemini-" not in friendly.lower()

    selectable_ids = {m["id"] for m in llm_helpers.get_selectable_models()}
    assert "gemini-2.5-pro" in selectable_ids
    assert llm_helpers.normalize_selected_model("gemini-2.5-pro") == "gemini-2.5-pro"
    assert llm_helpers.normalize_selected_model("nonexistent-model") == llm_helpers.DEFAULT_MODEL_ID

    cands = llm_helpers.build_candidate_models("gemini-2.5-pro")
    assert cands[0] == "gemini-2.5-pro"
    assert "gemini-2.5-flash" in cands


def test_multimodal_history_retains_images_and_first_turn_budget():
    img1 = _make_png_bytes((255, 0, 0), size=(1600, 1200))
    img2 = _make_png_bytes((0, 255, 0))
    img3 = _make_png_bytes((0, 0, 255))
    img4 = _make_png_bytes((255, 255, 0))

    messages = [
        {"role": "user", "content": "Original photo problem: solve integral", "images": [{"bytes": img1, "mime_type": "image/png", "name": "q1.png"}]},
        {"role": "assistant", "content": "A" * 4000},
        {"role": "user", "content": "Turn 2 middle question", "images": [{"bytes": img2, "mime_type": "image/png", "name": "q2.png"}]},
        {"role": "assistant", "content": "B" * 4000},
        {"role": "user", "content": "Turn 3 middle question", "images": [{"bytes": img3, "mime_type": "image/png", "name": "q3.png"}]},
        {"role": "assistant", "content": "C" * 500},
        {"role": "user", "content": "Follow-up: explain step 2 from photo", "images": [{"bytes": img4, "mime_type": "image/png", "name": "q4.png"}]},
    ]
    contents, meta = llm_helpers.build_multimodal_contents(
        messages, max_char_budget=2500, max_images=3, max_image_px=512
    )
    joined_text = "\n".join(str(x) for x in contents if isinstance(x, str))
    assert "Original photo problem: solve integral" in joined_text
    assert "Follow-up: explain step 2 from photo" in joined_text
    assert "Earlier conversation summary" in joined_text
    assert meta["dropped_count"] >= 1
    assert meta["image_count"] == 3


def test_follow_up_includes_earlier_image_when_turn2_has_no_new_image():
    img1 = _make_png_bytes((100, 149, 237))
    messages = [
        {"role": "user", "content": "Analyze this diagram", "images": [{"bytes": img1, "mime_type": "image/png", "name": "diag.png"}]},
        {"role": "assistant", "content": "That shows a triangle."},
        {"role": "user", "content": "Explain step 2 from that photo"},
    ]
    contents, meta = llm_helpers.build_multimodal_contents(messages)
    assert meta["image_count"] == 1
    assert any(not isinstance(part, str) for part in contents)


def test_auth_security_sessions_and_rate_limiting(isolated_db):
    ok, _, usr, tok = chat_memory.register_user("Deena K", "deena@stem.edu", "StrongPass9")
    assert ok and usr and tok
    assert "pw_hash" not in usr

    hint = chat_memory.strip_sensitive_user(usr)
    assert hint and "pw_hash" not in hint

    # Verified session works
    verified = chat_memory.verify_session_token(tok)
    assert verified and verified["email"] == "deena@stem.edu"

    # Revoking token (Sign out) invalidates token replay
    chat_memory.revoke_session_token(tok)
    assert chat_memory.verify_session_token(tok) is None

    # Rate limit after 5 failed attempts
    for _ in range(5):
        ok_fail, _, _, _ = chat_memory.authenticate_user("deena@stem.edu", "wrongpass")
        assert not ok_fail
    ok_lock, msg_lock, _, _ = chat_memory.authenticate_user("deena@stem.edu", "StrongPass9")
    assert not ok_lock and "Too many failed" in msg_lock


def test_no_silent_conversation_cap_and_database_url_routing(isolated_db, monkeypatch):
    # Create 40 conversations -> all 40 preserved (previously silently capped at 30)
    convs = [
        {
            "id": f"c{i}",
            "title": f"Topic {i}",
            "pinned": False,
            "updated": float(i),
            "messages": [{"role": "user", "content": f"Question {i}"}],
        }
        for i in range(40)
    ]
    saved = chat_memory.save_workspace("user:bulk@test.com", {"conversations": convs})
    assert len(saved["conversations"]) == 40
    loaded = chat_memory.load_workspace("user:bulk@test.com")
    assert loaded and len(loaded["conversations"]) == 40

    # Verify DATABASE_URL normalization for Postgres backend
    monkeypatch.setenv("DATABASE_URL", "postgres://user:pass@db.example.com:5432/postgres")
    assert chat_memory.get_database_url().startswith("postgresql://")


def test_apptest_cold_hydration_lock_and_no_passwordless_chooser(isolated_db):
    ok, _, usr, tok = chat_memory.register_user("Alex Rivera", "alex@stem.edu", "ValidPass1")
    assert ok and usr and tok
    hint = chat_memory.strip_sensitive_user(usr)

    # Pre-hydrate lock check: starter cards disabled until memory_hydrated=True
    at_locked = AppTest.from_file(APP_PATH, default_timeout=25)
    at_locked.run()
    assert not at_locked.exception
    assert at_locked.button(key="sug_card_0").disabled is True

    # Account chooser must require password (never sign in passwordless)
    at = AppTest.from_file(APP_PATH, default_timeout=25)
    at.session_state["memory_hydrated"] = True
    at.session_state["saved_accounts"] = [hint]
    at.run()
    at.button(key="gem_signin_btn").click()
    at.run()
    at.button(key="acc_choose_0").click()
    at.run()
    assert not at.exception
    assert at.session_state["active_user"] is None
    assert at.session_state["chooser_email"] == "alex@stem.edu"

    # Reopen dialog in AppTest and test wrong password then remove account from device
    at.button(key="gem_signin_btn").click()
    at.run()
    assert at.text_input(key="stem_signin_email_input").value == "alex@stem.edu"
    at.button(key="acc_remove_0").click()
    at.run()
    assert at.session_state["saved_accounts"] == []


def test_apptest_model_fallback_and_retry_flow(isolated_db):
    img_bytes = _make_png_bytes((50, 180, 255))

    def fail_then_succeed(self_models, *, model, contents, config):
        if not getattr(fail_then_succeed, "should_succeed", False):
            raise RuntimeError("503 UNAVAILABLE")
        if model == "gemini-2.5-pro":
            raise RuntimeError("model overloaded")
        return iter([SimpleNamespace(text="The root is $x = 2$.")])

    fail_then_succeed.should_succeed = False

    with patch("google.genai.models.Models.generate_content_stream", autospec=True, side_effect=fail_then_succeed):
        at = AppTest.from_file(APP_PATH, default_timeout=25)
        at.session_state["memory_hydrated"] = True
        at.session_state["selected_model"] = "gemini-2.5-pro"
        at.session_state["pending_prompt"] = "Solve x = 2"
        at.session_state["pending_images"] = [{"bytes": img_bytes, "mime_type": "image/png", "name": "eq.png"}]
        at.run()
        assert not at.exception

        # Failed message MUST remain in history with failed=True and image preserved
        msgs = at.session_state["messages"]
        assert len(msgs) == 1 and msgs[0]["failed"] is True
        assert len(msgs[0]["images"]) == 1

        retry_btns = [b for b in at.button if b.key and b.key.startswith("retry_msg_")]
        assert len(retry_btns) == 1

        # Now let fallback model (gemini-3.5-flash) answer Retry
        fail_then_succeed.should_succeed = True
        retry_btns[0].click()
        at.run()
        assert not at.exception

        msgs_after = at.session_state["messages"]
        assert len(msgs_after) == 2
        assert msgs_after[0].get("failed") is not True
        assert msgs_after[1]["is_fallback"] is True
        assert msgs_after[1]["model_used"] == "gemini-3.5-flash"
        # User's chosen selected_model MUST NOT be overwritten by fallback
        assert at.session_state["selected_model"] == "gemini-2.5-pro"
        captions = "\n".join(c.body for c in at.caption)
        assert "Answered with Flash 3.5 (fallback)" in captions


def test_pwa_routes_v5_and_offline_katex_assets():
    from streamlit.runtime import Runtime

    prev_runtime = Runtime._instance
    Runtime._instance = None
    try:
        starlette_app = pwa_server.app._build_starlette_app()
        with TestClient(starlette_app) as client:
            r_root = client.get("/")
            assert r_root.status_code == 200
            assert "stem-boot-splash" in r_root.text
            assert "/pwa-assets/icon-192.png?v=6" in r_root.text
            assert "/manifest.webmanifest?v=6" in r_root.text
            assert 'href="./favicon.png"' not in r_root.text

            # Verify every favicon/PWA icon route returns our custom STEM PNG (never Streamlit's 1KB crown)
            for icon_route in (
                "/favicon.png",
                "/static/favicon.png",
                "/app/static/favicon.png",
                "/icon-192.png",
                "/icon-512.png",
                "/apple-touch-icon.png",
                "/pwa-assets/icon-192.png?v=6",
            ):
                resp = client.get(icon_route)
                assert resp.status_code == 200
                assert resp.headers.get("content-type", "").startswith("image/png")
                assert len(resp.content) > 4000

            assert client.get("/offline.html").status_code == 200
            assert "/vendor/katex/katex.min.css" in client.get("/offline.html").text
            assert client.get("/waking.html").status_code == 200
            assert "Waking up the server" in client.get("/waking.html").text
            assert client.get("/vendor/katex/katex.min.css").status_code == 200
            assert client.get("/vendor/katex/katex.min.js").status_code == 200
            assert client.get("/vendor/katex/fonts/KaTeX_Main-Regular.woff2").status_code == 200
            sw = client.get("/sw.js")
            assert sw.status_code == 200 and 'CACHE_VERSION = "v6"' in sw.text
            assert client.get("/_stcore/health").status_code == 200
    finally:
        Runtime._instance = prev_runtime
