from __future__ import annotations

import base64
import io
import json
import sys
import urllib.error
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from PIL import Image
from streamlit.testing.v1 import AppTest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import chat_memory
import exports
import image_search
import llm_helpers


@pytest.fixture
def temp_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("AUTH_SECRET", "stop-images-secret")
    monkeypatch.setattr(chat_memory, "DATA_DIR", tmp_path)
    monkeypatch.setattr(chat_memory, "DB_PATH", tmp_path / "stop_images.db")
    chat_memory.reset_backend_cache()
    yield tmp_path
    chat_memory.reset_backend_cache()


def _make_jpeg_b64() -> str:
    img = Image.new("RGB", (64, 48), (40, 130, 220))
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


# ══════════════════════════════════════════════════════════════════════════════
# FEATURE 1 TESTS: STOP GENERATING
# ══════════════════════════════════════════════════════════════════════════════
def test_close_open_markdown_fences_handles_latex_and_code():
    raw_code = "Here is Python:\n```python\ndef f(x):\n    return x"
    closed_code = llm_helpers.close_open_markdown_fences(raw_code)
    assert closed_code.endswith("\n```")

    raw_dd = "Derivation:\n$$\nx^2 + y^2"
    closed_dd = llm_helpers.close_open_markdown_fences(raw_dd)
    assert closed_dd.endswith("\n$$")

    raw_inline = r"It costs \$5 and $a + b"
    closed_inline = llm_helpers.close_open_markdown_fences(raw_inline)
    assert closed_inline.endswith("$a + b$")

    already_clean = "Complete $E = mc^2$ and\n```python\nprint(1)\n```"
    assert llm_helpers.close_open_markdown_fences(already_clean) == already_clean


def test_stop_generation_saves_partial_skips_fallback_closes_stream_and_continues(temp_db):
    app_path = str(ROOT_DIR / "app.py")
    called_models: list[str] = []
    stream_closed = {"closed": False}

    class _InterruptibleStream:
        def __init__(self, chunks, on_chunk_yielded=None):
            self._chunks = iter(chunks)
            self._on_yield = on_chunk_yielded

        def __iter__(self):
            return self

        def __next__(self):
            item = next(self._chunks)
            if self._on_yield:
                self._on_yield()
            return item

        def close(self):
            stream_closed["closed"] = True

    import streamlit as st

    at = AppTest.from_file(app_path, default_timeout=25)

    def _stream_with_stop(self_models, *, model, contents, config):
        called_models.append(model)
        if not called_models or len(called_models) == 1:
            # First run: yield partial LaTeX text, then simulate user clicking Stop mid-stream!
            count = {"n": 0}

            def _after_chunk():
                count["n"] += 1
                if count["n"] >= 2:
                    st.session_state["stop_requested"] = True

            return _InterruptibleStream(
                [
                    SimpleNamespace(text="Step 1: Momentum is "),
                    SimpleNamespace(text="$p = mv"),
                    SimpleNamespace(text=" should never appear"),
                ],
                on_chunk_yielded=_after_chunk,
            )
        # Continue generating run:
        return iter([SimpleNamespace(text="$ and kinetic energy is $K = \\frac{1}{2}mv^2$.")])

    with patch("google.genai.models.Models.generate_content_stream", autospec=True, side_effect=_stream_with_stop):
        at.session_state["memory_hydrated"] = True
        at.session_state["selected_model"] = "gemini-2.5-pro"
        at.session_state["pending_prompt"] = "Explain momentum and kinetic energy"
        at.run()
        assert not at.exception

        # 1. Verify stream was closed & fallback was NEVER attempted after Stop
        assert stream_closed["closed"] is True
        assert called_models == ["gemini-2.5-pro"]

        # 2. Flags reset and chat input re-enabled
        assert at.session_state["is_generating"] is False
        assert at.session_state["stop_requested"] is False
        assert at.session_state["partial_response"] == ""
        assert at.chat_input(key="stem_chat_input").disabled is False

        # 3. Partial text saved in message + persisted in chat_memory with stopped=True
        msgs = at.session_state["messages"]
        assert len(msgs) == 2
        assert msgs[1]["role"] == "assistant"
        assert msgs[1]["stopped"] is True
        assert "$p = mv" in msgs[1]["content"]
        assert "should never appear" not in msgs[1]["content"]

        saved_ws = chat_memory.load_workspace("guest")
        assert saved_ws is not None
        assert saved_ws["conversations"][0]["messages"][1]["stopped"] is True

        # 4. No Retry button rendered; Continue generating + Regenerate buttons appear
        assert not [b for b in at.button if b.key and b.key.startswith("retry_msg_")]
        cont_btn = at.button(key="act_continue_1")
        assert cont_btn is not None
        assert at.button(key="act_regen_1") is not None

        # 5. Clicking Continue generating resumes seamlessly cleanly without duplicating message
        cont_btn.click()
        at.run()
        assert not at.exception
        msgs_after_cont = at.session_state["messages"]
        assert len(msgs_after_cont) == 2
        assert msgs_after_cont[1]["stopped"] is False
        assert "kinetic energy" in msgs_after_cont[1]["content"]


def test_stop_race_on_already_finalized_turn_does_not_duplicate(temp_db):
    app_path = str(ROOT_DIR / "app.py")
    at = AppTest.from_file(app_path, default_timeout=25)
    at.session_state["memory_hydrated"] = True
    at.session_state["messages"] = [
        {"role": "user", "content": "Hello"},
        {"role": "assistant", "content": "Done answer.", "stopped": False},
    ]
    # Simulate late Stop click hitting rerun after turn 'turn-99' was already finalized
    at.session_state["pending_turn_id"] = "turn-99"
    at.session_state["finalized_turn_ids"] = {"turn-99"}
    at.session_state["is_generating"] = True
    at.session_state["stop_requested"] = True
    at.session_state["partial_response"] = "Done answer."
    at.run()
    assert not at.exception
    assert len(at.session_state["messages"]) == 2
    assert at.session_state["is_generating"] is False
    assert at.session_state["stop_requested"] is False


# ══════════════════════════════════════════════════════════════════════════════
# FEATURE 2 TESTS: RELEVANT IMAGES IN ANSWERS
# ══════════════════════════════════════════════════════════════════════════════
def test_extract_image_queries_valid_malformed_and_max_cap():
    sample_valid = (
        "Blood circulates through four heart chambers.\n\n"
        "```image_query\n"
        '{"queries": ["q1 heart", "q2 valve", "q3 aorta", "q4 ventricle", "q5 extra", "q6 ignored"],'
        ' "captions": ["Cap 1", "Cap 2", "Cap 3"]}\n'
        "```"
    )
    cleaned, items = image_search.extract_image_queries(sample_valid)
    assert "image_query" not in cleaned
    assert "Blood circulates through four heart chambers." in cleaned
    assert len(items) == 4
    assert items[0] == {"query": "q1 heart", "caption": "Cap 1"}
    assert items[3] == {"query": "q4 ventricle", "caption": "q4 ventricle"}

    # Malformed JSON inside image_query must still be stripped and return []
    malformed = "Explanation here.\n\n```image_query\n{bad: json,,,\n```"
    cleaned_bad, items_bad = image_search.extract_image_queries(malformed)
    assert items_bad == []
    assert "image_query" not in cleaned_bad
    assert "bad: json" not in cleaned_bad


def test_image_search_wikimedia_and_failure_fallback(monkeypatch):
    image_search._cached_fetch_images_tuple.clear()

    mock_commons_payload = {
        "query": {
            "pages": {
                "10": {
                    "index": 1,
                    "title": "File:Tiny icon.png",
                    "imageinfo": [
                        {
                            "url": "https://upload.wikimedia.org/tiny.png",
                            "thumburl": "https://upload.wikimedia.org/tiny_thumb.png",
                            "mime": "image/png",
                            "width": 64,
                            "height": 64,
                            "descriptionurl": "https://commons.wikimedia.org/wiki/File:Tiny",
                        }
                    ],
                },
                "11": {
                    "index": 2,
                    "title": "File:Diagram_of_the_human_heart.svg",
                    "imageinfo": [
                        {
                            "url": "https://upload.wikimedia.org/heart.svg",
                            "thumburl": "https://upload.wikimedia.org/heart_680.png",
                            "mime": "image/svg+xml",
                            "width": 900,
                            "height": 700,
                            "descriptionurl": "https://commons.wikimedia.org/wiki/File:Heart",
                            "extmetadata": {
                                "LicenseShortName": {"value": "CC BY-SA 3.0"},
                                "Artist": {"value": "<b>Medical Artist</b>"},
                            },
                        }
                    ],
                },
            }
        }
    }

    class _MockResp:
        def __init__(self, body: bytes):
            self._body = body
            self.status = 200

        def read(self, *_a):
            return self._body

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    thumb_bytes = base64.b64decode(_make_jpeg_b64())

    def _fake_urlopen(req, timeout=4.0):
        u = req.full_url if hasattr(req, "full_url") else str(req)
        if "commons.wikimedia.org/w/api.php" in u:
            return _MockResp(json.dumps(mock_commons_payload).encode("utf-8"))
        return _MockResp(thumb_bytes)

    with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
        imgs = image_search.fetch_relevant_images(
            [{"query": "human heart labeled diagram", "caption": "Human Heart"}]
        )
    assert len(imgs) == 1
    assert imgs[0]["thumb_url"] == "https://upload.wikimedia.org/heart_680.png"
    assert imgs[0]["source_name"] == "Wikimedia Commons"
    assert imgs[0]["license"] == "CC BY-SA 3.0"
    assert imgs[0]["author"] == "Medical Artist"
    assert imgs[0]["thumb_b64"]

    # Network failure falls back silently (never raises)
    image_search._cached_fetch_images_tuple.clear()
    with patch("urllib.request.urlopen", side_effect=urllib.error.URLError("offline")):
        empty_res = image_search.fetch_relevant_images(
            [{"query": "circuit diagram", "caption": "RC Circuit"}]
        )
    assert empty_res == []


def test_exports_strip_image_query_and_embed_attributed_images():
    b64 = _make_jpeg_b64()
    msgs = [
        {"role": "user", "content": "Explain photosynthesis chloropast."},
        {
            "role": "assistant",
            "content": (
                "Chloroplasts capture light.\n\n"
                "```image_query\n"
                '{"queries": ["chloroplast structure diagram"], "captions": ["Chloroplast anatomy"]}\n'
                "```"
            ),
            "relevant_images": [
                {
                    "url": "https://example.org/chloro.png",
                    "thumb_url": "https://example.org/chloro_sm.jpg",
                    "thumb_b64": b64,
                    "title": "Chloroplast",
                    "caption": "Chloroplast anatomy",
                    "source_name": "Wikimedia Commons",
                    "source_url": "https://commons.wikimedia.org/wiki/File:Chloroplast",
                    "license": "CC BY 4.0",
                    "author": "Bio Illustrator",
                }
            ],
        },
    ]

    md = exports.build_markdown_export(msgs, title="Biology Notes")
    assert "image_query" not in md
    assert "Chloroplasts capture light." in md

    html_out = exports.build_html_export(msgs, title="Biology Notes")
    assert "image_query" not in html_out
    assert "Chloroplast anatomy" in html_out
    assert "Wikimedia Commons" in html_out
    assert f"data:image/jpeg;base64,{b64}" in html_out

    pdf_bytes = exports.build_pdf_export(msgs, title="Biology Notes")
    assert pdf_bytes.startswith(b"%PDF-")
    assert len(pdf_bytes) > 900


def test_apptest_inline_relevant_images_persistence_and_hide_toggle(temp_db):
    app_path = str(ROOT_DIR / "app.py")
    b64 = _make_jpeg_b64()
    fake_fetched = [
        {
            "url": "https://upload.wikimedia.org/circuit.png",
            "thumb_url": "https://upload.wikimedia.org/circuit_sm.png",
            "thumb_b64": b64,
            "title": "RLC Circuit",
            "caption": "Series RLC circuit",
            "source_name": "Wikimedia Commons",
            "source_url": "https://commons.wikimedia.org/wiki/File:RLC",
            "license": "CC0",
            "author": "",
        }
    ]

    def _stream_with_img_query(self_models, *, model, contents, config):
        return iter(
            [
                SimpleNamespace(
                    text=(
                        "A series RLC circuit contains resistor, inductor, and capacitor.\n\n"
                        "```image_query\n"
                        '{"queries": ["series RLC circuit diagram"], "captions": ["Series RLC circuit"]}\n'
                        "```"
                    )
                )
            ]
        )

    with (
        patch("google.genai.models.Models.generate_content_stream", autospec=True, side_effect=_stream_with_img_query),
        patch("image_search._cached_fetch_images_tuple", return_value=fake_fetched),
    ):
        at = AppTest.from_file(app_path, default_timeout=25)
        at.session_state["memory_hydrated"] = True
        at.session_state["pending_prompt"] = "Explain series RLC circuit diagram"
        at.run()
        assert not at.exception

    msgs = at.session_state["messages"]
    assert len(msgs) == 2
    assert msgs[1].get("relevant_images")
    assert msgs[1]["relevant_images"][0]["caption"] == "Series RLC circuit"
    # Stripped from visible markdown elements
    rendered_md = "\n".join(m.value for m in at.markdown)
    assert "image_query" not in rendered_md

    # Verify DB persistence preserves relevant_images & hide_images toggle
    ws = chat_memory.load_workspace("guest")
    assert ws is not None
    deser = chat_memory.deserialize_conversations(ws["conversations"])
    assert deser[0]["messages"][1]["relevant_images"][0]["source_name"] == "Wikimedia Commons"

    # Toggle hide_images ON and confirm zero crash & flag stored cleanly
    at.session_state["hide_images"] = True
    at.run()
    assert not at.exception
    assert at.session_state["hide_images"] is True


def test_auto_image_extraction_and_multiprovider_wikipedia_openverse():
    # Pure numeric arithmetic should NOT trigger automatic image search
    assert image_search.should_consider_auto_images("Solve 2x + 3 = 11", "x = 4") is False

    # Visual / structural / ASCII-box answers MUST trigger automatic image search
    ascii_ans = "SENDER\n[L7 Data]\n  |\n  v\n[L6 Data]"
    assert image_search.should_consider_auto_images("Explain OSI model encapsulation", ascii_ans) is True
    heur = image_search.extract_heuristic_image_queries("Explain OSI model encapsulation", ascii_ans)
    assert heur and "osi" in heur[0]["query"].lower()

    # Auto extraction uses fast JSON model output when available, else falls back cleanly
    fake_client_empty = SimpleNamespace(
        models=SimpleNamespace(
            generate_content=lambda **kw: (_ for _ in ()).throw(RuntimeError("offline"))
        )
    )
    auto_items = image_search.auto_extract_image_queries(
        fake_client_empty,
        "Show me OSI model encapsulation in image format",
        ascii_ans,
    )
    assert len(auto_items) >= 1 and "osi" in auto_items[0]["query"].lower()

    # Wikipedia & Openverse + non-English Wikimedia filter
    image_search._cached_fetch_images_tuple.clear()
    wiki_payload = {
        "query": {
            "pages": {
                "1": {
                    "index": 1,
                    "title": "OSI model",
                    "fullurl": "https://en.wikipedia.org/wiki/OSI_model",
                    "thumbnail": {
                        "source": "https://upload.wikimedia.org/wikipedia/commons/thumb/4/41/OSI-model.png",
                        "width": 720,
                        "height": 540,
                    },
                }
            }
        }
    }
    openverse_payload = {
        "results": [
            {
                "title": "Modern Glass Skyscraper",
                "thumbnail": "https://api.openverse.org/v1/images/sky/thumb/",
                "url": "https://api.openverse.org/v1/images/sky/",
                "width": 800,
                "height": 600,
                "source": "flickr",
                "license": "by",
                "creator": "Arch Photog",
                "foreign_landing_url": "https://flickr.com/photos/123",
            }
        ]
    }
    wikimedia_ar_only = {
        "query": {
            "pages": {
                "5": {
                    "index": 1,
                    "title": "File:OSI Model - ar.png",
                    "imageinfo": [
                        {
                            "url": "https://upload.wikimedia.org/osi_ar.png",
                            "thumburl": "https://upload.wikimedia.org/osi_ar.png",
                            "mime": "image/png",
                            "width": 800,
                            "height": 600,
                        }
                    ],
                }
            }
        }
    }

    class _MockHttpResp:
        def __init__(self, body: bytes):
            self._body = body
            self.status = 200

        def read(self, *_a):
            return self._body

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    thumb_bytes = base64.b64decode(_make_jpeg_b64())

    def _route_urlopen(req, timeout=4.0):
        u = req.full_url if hasattr(req, "full_url") else str(req)
        if "commons.wikimedia.org" in u:
            return _MockHttpResp(json.dumps(wikimedia_ar_only).encode("utf-8"))
        if "en.wikipedia.org" in u:
            return _MockHttpResp(json.dumps(wiki_payload).encode("utf-8"))
        if "api.openverse.org" in u:
            return _MockHttpResp(json.dumps(openverse_payload).encode("utf-8"))
        return _MockHttpResp(thumb_bytes)

    with patch("urllib.request.urlopen", side_effect=_route_urlopen):
        assert image_search._search_wikimedia("OSI model diagram", "OSI") == []
        osi_imgs = image_search.fetch_relevant_images([{"query": "OSI model diagram", "caption": "OSI 7 Layers"}])
        assert len(osi_imgs) == 1 and osi_imgs[0]["source_name"] == "Wikipedia"
        photo_imgs = image_search.fetch_relevant_images([{"query": "tall building photography", "caption": "Skyscraper"}])
        assert len(photo_imgs) == 1 and "Openverse" in photo_imgs[0]["source_name"]


def test_apptest_ascii_diagram_triggers_automatic_inline_images(temp_db):
    """Even when the model ignores image_query and outputs text/ASCII, inline images still attach automatically."""
    app_path = str(ROOT_DIR / "app.py")
    thumb_bytes = base64.b64decode(_make_jpeg_b64())
    image_search._cached_fetch_images_tuple.clear()

    wiki_osi = {
        "query": {
            "pages": {
                "1": {
                    "index": 1,
                    "title": "OSI model",
                    "fullurl": "https://en.wikipedia.org/wiki/OSI_model",
                    "thumbnail": {
                        "source": "https://upload.wikimedia.org/wikipedia/commons/thumb/4/41/OSI-model.png",
                        "width": 720,
                        "height": 540,
                    },
                }
            }
        }
    }

    class _MockHttpResp:
        def __init__(self, body: bytes):
            self._body = body
            self.status = 200

        def read(self, *_a):
            return self._body

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def _route_urlopen(req, timeout=4.0):
        u = req.full_url if hasattr(req, "full_url") else str(req)
        if "en.wikipedia.org" in u:
            return _MockHttpResp(json.dumps(wiki_osi).encode("utf-8"))
        return _MockHttpResp(thumb_bytes)

    def _stream_no_img_query(self_models, *, model, contents, config):
        return iter(
            [
                SimpleNamespace(
                    text=(
                        "Here is how encapsulation moves down the OSI stack:\n\n"
                        "```\n[L7 Data]\n  |\n  v\n[L4 Header | Data]\n```"
                    )
                )
            ]
        )

    def _fast_auto_json(self_models, *, model, contents, config):
        return SimpleNamespace(
            text=json.dumps(
                {
                    "queries": ["OSI model encapsulation diagram"],
                    "captions": ["OSI 7-Layer Encapsulation"],
                }
            )
        )

    with (
        patch("google.genai.models.Models.generate_content_stream", autospec=True, side_effect=_stream_no_img_query),
        patch("google.genai.models.Models.generate_content", autospec=True, side_effect=_fast_auto_json),
        patch("urllib.request.urlopen", side_effect=_route_urlopen),
    ):
        at = AppTest.from_file(app_path, default_timeout=25)
        at.session_state["memory_hydrated"] = True
        at.session_state["pending_prompt"] = "Explain OSI encapsulation with images"
        at.run()
        assert not at.exception

    msgs = at.session_state["messages"]
    assert len(msgs) == 2
    assert len(msgs[1].get("relevant_images") or []) == 1
    assert msgs[1]["relevant_images"][0]["caption"] == "OSI 7-Layer Encapsulation"
    assert msgs[1]["relevant_images"][0]["source_name"] == "Wikipedia"
    assert msgs[1]["relevant_images"][0].get("thumb_b64")


def test_auto_smooth_scroll_nonce_and_js_syntax(temp_db):
    import shutil
    import subprocess
    import scroll_helper

    # Strip ES export keyword cleanly for Node syntax check
    js_for_node = scroll_helper._SCROLL_JS.replace("export default function", "function _entry")
    if shutil.which("node"):
        proc = subprocess.run(
            ["node", "--check", "-"],
            input=js_for_node.encode("utf-8"),
            capture_output=True,
            timeout=10,
        )
        assert proc.returncode == 0, proc.stderr.decode("utf-8", errors="replace")

    assert "behavior" in scroll_helper._SCROLL_JS
    assert '"smooth"' in scroll_helper._SCROLL_JS
    assert "MutationObserver" in scroll_helper._SCROLL_JS

    app_path = str(ROOT_DIR / "app.py")

    def _quick_stream(self_models, *, model, contents, config):
        return iter([SimpleNamespace(text="Quick answer: $x = 5$.")])

    with (
        patch("google.genai.models.Models.generate_content_stream", autospec=True, side_effect=_quick_stream),
        patch("google.genai.models.Models.generate_content", side_effect=RuntimeError("skip")),
        patch("image_search._cached_fetch_images_tuple", return_value=[]),
    ):
        at = AppTest.from_file(app_path, default_timeout=25)
        at.session_state["memory_hydrated"] = True
        at.run()
        initial_nonce = at.session_state["scroll_bottom_nonce"]

        # Submitting a prompt must bump scroll_bottom_nonce on both start & finish
        at.session_state["pending_prompt"] = "Solve 2x = 10"
        at.run()
        assert not at.exception
        after_first_nonce = at.session_state["scroll_bottom_nonce"]
        assert after_first_nonce > initial_nonce

        # Explain simpler / Continue / Regenerate also bump scroll_bottom_nonce cleanly
        at.button(key="act_simple_1").click()
        at.run()
        assert not at.exception
        assert at.session_state["scroll_bottom_nonce"] > after_first_nonce


def test_stop_button_renders_inside_composer_shell_while_generating(temp_db):
    app_path = str(ROOT_DIR / "app.py")
    at = AppTest.from_file(app_path, default_timeout=25)
    at.session_state["memory_hydrated"] = True
    # Render active generation state without generation_request loop blocking script finish
    at.session_state["is_generating"] = True
    at.session_state["stop_requested"] = False
    at.session_state["generation_request"] = None
    at.run()
    assert not at.exception

    stop_btn = at.button(key="stop_generating_btn")
    assert stop_btn is not None
    assert stop_btn.icon == ":material/stop:"
    assert at.chat_input(key="stem_chat_input").disabled is True
    # Composer shell CSS overlays Stop inside stChatInput rather than external column
    html_all = "\n".join(str(getattr(h, "body", "") or getattr(h, "value", "")) for h in at.get("html"))
    assert ".st-key-stem_composer_shell:has(.st-key-stop_generating_btn)" in html_all



