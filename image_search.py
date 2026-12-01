"""Relevant STEM image & diagram search, auto-query extraction, open-license attribution, and inline ChatGPT-style gallery UI."""

from __future__ import annotations

import base64
import html
import io
import json
import os
import re
import urllib.parse
import urllib.request
from typing import Any

from PIL import Image
import streamlit as st

MAX_IMAGES_PER_ANSWER = 4
_REQUEST_TIMEOUT_SEC = 4.0
_CACHE_TTL_SEC = 86_400
_MIN_IMAGE_WIDTH = 180
_MIN_IMAGE_HEIGHT = 140
_THUMB_MAX_PX = 640

_IMAGE_QUERY_RE = re.compile(r"```image_query\s*([\s\S]*?)```", re.IGNORECASE)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_NON_ENGLISH_FILE_RE = re.compile(
    r"(?:[-_\s(])(ar|zh|ru|ja|ko|fa|hi|ta|te|bn|ur|th|vi|uk|pl|tr|nl|de|fr|es|it|pt|sv)(?:[.)\s]|$)",
    re.IGNORECASE,
)
_UNSAFE_TERMS = {
    "nsfw",
    "nude",
    "nudity",
    "porn",
    "xxx",
    "gore",
    "erotic",
    "hentai",
    "explicit",
}
_PHOTO_FIRST_TERMS = (
    "photo",
    "photograph",
    "photography",
    "camera",
    "building",
    "skyscraper",
    "architecture",
    "landscape",
    "sunset",
    "mountain",
    "street",
    "bridge",
    "city",
    "wildlife",
    "flower",
    "monument",
    "museum",
)
_EXPLICIT_VISUAL_TERMS = (
    "image",
    "images",
    "photo",
    "photos",
    "photograph",
    "picture",
    "pictures",
    "diagram",
    "diagrams",
    "illustration",
    "visual",
    "flowchart",
    "draw",
    "show me",
    "look like",
)
_CONCEPT_VISUAL_TERMS = (
    "osi",
    "tcp/ip",
    "layer",
    "encapsulation",
    "architecture",
    "anatomy",
    "heart",
    "brain",
    "lung",
    "cell",
    "chloroplast",
    "mitochondria",
    "dna",
    "circuit",
    "transistor",
    "capacitor",
    "solar system",
    "planet",
    "volcano",
    "molecule",
    "orbital",
    "photosynthesis",
    "nervous system",
    "digestive",
    "engine",
    "turbine",
    "microscope",
    "telescope",
    "binary tree",
    "linked list",
    "neural network",
    "history",
    "building",
    "photography",
)
_PURE_MATH_ARITH_RE = re.compile(
    r"^\s*(?:solve|compute|calculate|evaluate|simplify|factor|differentiate|integrate|what is)?\s*"
    r"[\d\s+\-*/^=()xXyYzZ.,]+\??\s*$"
)
_ASCII_DIAGRAM_RE = re.compile(r"(?:\[[^\]]{2,30}\].*\||\+---+|----->|<-----|\|\s*\n\s*v)")
_STOP_WORDS = {
    "a", "an", "the", "and", "or", "for", "with", "in", "on", "of", "to", "from", "by", "at", "as",
    "explain", "describe", "tell", "me", "about", "what", "is", "are", "how", "does", "do", "can",
    "you", "please", "briefly", "detail", "details", "format", "image", "images", "photo", "photos",
    "picture", "pictures", "visual", "show", "like", "chatgpt", "conversation", "respond", "answer",
    "step", "by", "using", "give", "want", "need",
}
_USER_AGENT = "STEMTutorPWA/1.0 (+https://problem-solver-tlzv.onrender.com)"


def _clean_text(raw: str | None, limit: int = 140) -> str:
    txt = _HTML_TAG_RE.sub("", str(raw or ""))
    txt = " ".join(html.unescape(txt).split()).strip()
    if len(txt) > limit:
        return txt[: limit - 1].rstrip() + "…"
    return txt


def _is_safe_candidate(title: str, query: str) -> bool:
    combined = f"{title} {query}".lower()
    return not any(term in combined for term in _UNSAFE_TERMS)


def strip_image_query_blocks(markdown_text: str) -> str:
    """Remove all ```image_query ... ``` blocks (valid or malformed) from text."""
    cleaned = _IMAGE_QUERY_RE.sub("", markdown_text or "")
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def extract_image_queries(
    markdown_text: str,
    *,
    max_queries: int = MAX_IMAGES_PER_ANSWER,
) -> tuple[str, list[dict[str, str]]]:
    """Extract sanitized image search queries and strip ```image_query``` blocks cleanly."""
    items: list[dict[str, str]] = []
    seen_queries: set[str] = set()

    for match in _IMAGE_QUERY_RE.finditer(markdown_text or ""):
        raw = match.group(1).strip()
        try:
            obj = json.loads(raw)
        except Exception:
            continue
        if not isinstance(obj, dict):
            continue

        raw_queries = obj.get("queries")
        if isinstance(raw_queries, str):
            raw_queries = [raw_queries]
        if not isinstance(raw_queries, list):
            continue

        raw_captions = obj.get("captions")
        if not isinstance(raw_captions, list):
            raw_captions = []

        for idx, q_raw in enumerate(raw_queries):
            q_clean = _clean_text(str(q_raw or ""), limit=120)
            q_norm = q_clean.lower()
            if not q_clean or len(q_clean) < 3 or q_norm in seen_queries:
                continue
            if not _is_safe_candidate(q_clean, q_clean):
                continue
            cap_raw = raw_captions[idx] if idx < len(raw_captions) else q_clean
            cap_clean = _clean_text(str(cap_raw or q_clean), limit=90) or q_clean
            seen_queries.add(q_norm)
            items.append({"query": q_clean, "caption": cap_clean})
            if len(items) >= max_queries:
                break

        if len(items) >= max_queries:
            break

    return strip_image_query_blocks(markdown_text), items[:max_queries]


def should_consider_auto_images(prompt_text: str, response_text: str) -> bool:
    """Return True if the conversation likely benefits from inline images/diagrams."""
    p = " ".join(str(prompt_text or "").lower().split())
    r = str(response_text or "")
    if not p or len(p) < 4:
        return False
    if p in ("hi", "hello", "hey", "ok", "okay", "thanks", "thank you", "yes", "no"):
        return False

    has_explicit_visual = any(t in p for t in _EXPLICIT_VISUAL_TERMS)
    has_concept_term = any(t in p for t in _CONCEPT_VISUAL_TERMS)
    has_ascii_art = bool(_ASCII_DIAGRAM_RE.search(r))
    if has_explicit_visual or has_concept_term or has_ascii_art:
        return True

    if _PURE_MATH_ARITH_RE.match(p):
        return False

    # Descriptive conceptual answers (>= 240 chars outside pure code tracebacks) benefit from visuals
    return len(r.strip()) >= 240


def extract_heuristic_image_queries(prompt_text: str, response_text: str = "") -> list[dict[str, str]]:
    """Deterministically build 1-2 clean search queries from the topic if LLM omitted image_query."""
    raw = str(prompt_text or "").strip()
    tokens = [
        tok
        for tok in re.findall(r"[A-Za-z0-9+/.-]{2,}", raw)
        if tok.lower() not in _STOP_WORDS
    ]
    if not tokens:
        return []
    core = " ".join(tokens[:6]).strip()
    if len(core) < 3:
        return []

    lower_core = core.lower()
    is_photo = any(t in lower_core for t in _PHOTO_FIRST_TERMS)
    if is_photo:
        q1 = f"{core} photography" if "photograph" not in lower_core else core
    elif any(k in lower_core for k in ("osi", "tcp", "architecture", "circuit", "heart", "cell", "cycle", "system", "model", "tree", "network")):
        q1 = f"{core} diagram" if "diagram" not in lower_core else core
    else:
        q1 = core

    cap = _clean_text(core.title(), limit=75)
    return [{"query": _clean_text(q1, limit=100), "caption": cap}]


def auto_extract_image_queries(
    client,
    prompt_text: str,
    response_text: str,
    *,
    model_id: str | None = None,
) -> list[dict[str, str]]:
    """Fast post-stream query extraction when the model omitted an ```image_query``` block."""
    if not should_consider_auto_images(prompt_text, response_text):
        return []

    p_lower = str(prompt_text or "").lower()
    force_visual = (
        any(t in p_lower for t in _EXPLICIT_VISUAL_TERMS)
        or bool(_ASCII_DIAGRAM_RE.search(response_text or ""))
    )

    if client is not None:
        try:
            from google.genai import types
            from llm_helpers import build_candidate_models

            candidates = [
                "gemini-3.5-flash-lite",
                *(build_candidate_models(model_id)[:2]),
            ]
            seen_m: set[str] = set()
            ordered_models = [m for m in candidates if not (m in seen_m or seen_m.add(m))]

            snippet = (response_text or "")[:1100]
            prompt = f"""Suggest helpful real photographs or educational diagrams to show inline below this chat answer (like ChatGPT inline images).
User prompt: {prompt_text[:350]}
Answer summary: {snippet}

Rules:
- If pure algebra/arithmetic calculation with nothing physical/visual OR tiny syntax typo, output {{"queries": []}} (unless user explicitly asked for images/diagrams).
- Otherwise output 1 to 3 concise English image search queries suitable for Wikipedia/Wikimedia/Openverse (e.g. "OSI model 7 layers diagram", "low angle tall building architecture photography").
Return ONLY valid JSON: {{"queries": ["..."], "captions": ["..."]}}"""

            for mid in ordered_models:
                try:
                    resp = client.models.generate_content(
                        model=mid,
                        contents=prompt,
                        config=types.GenerateContentConfig(
                            temperature=0.1,
                            max_output_tokens=180,
                            response_mime_type="application/json",
                        ),
                    )
                    raw_txt = getattr(resp, "text", "") or ""
                    start = raw_txt.find("{")
                    end = raw_txt.rfind("}")
                    if start != -1 and end > start:
                        obj = json.loads(raw_txt[start : end + 1])
                        qs = obj.get("queries") if isinstance(obj, dict) else None
                        caps = obj.get("captions") if isinstance(obj, dict) else None
                        if isinstance(qs, list):
                            cleaned_items: list[dict[str, str]] = []
                            for idx, q in enumerate(qs[:MAX_IMAGES_PER_ANSWER]):
                                q_str = _clean_text(str(q or ""), limit=110)
                                if not q_str or len(q_str) < 3 or not _is_safe_candidate(q_str, q_str):
                                    continue
                                cap_str = (
                                    _clean_text(str(caps[idx]), limit=85)
                                    if isinstance(caps, list) and idx < len(caps)
                                    else q_str
                                )
                                cleaned_items.append({"query": q_str, "caption": cap_str or q_str})
                            if cleaned_items:
                                return cleaned_items
                            if not force_visual:
                                return []
                except Exception:
                    continue
        except Exception:
            pass

    if force_visual or any(t in p_lower for t in _CONCEPT_VISUAL_TERMS):
        return extract_heuristic_image_queries(prompt_text, response_text)
    return []


def _http_get_json(url: str, headers: dict[str, str] | None = None) -> dict[str, Any] | None:
    """Perform JSON HTTP GET with 4s timeout and a single automatic retry."""
    req_headers = {"User-Agent": _USER_AGENT}
    if headers:
        req_headers.update(headers)

    for attempt in range(2):
        try:
            req = urllib.request.Request(url, headers=req_headers, method="GET")
            with urllib.request.urlopen(req, timeout=_REQUEST_TIMEOUT_SEC) as resp:
                if getattr(resp, "status", 200) >= 400:
                    continue
                payload = resp.read().decode("utf-8", errors="replace")
                parsed = json.loads(payload)
                return parsed if isinstance(parsed, dict) else None
        except Exception:
            if attempt == 0:
                continue
            return None
    return None


def download_thumbnail_b64(url: str, *, max_px: int = _THUMB_MAX_PX) -> str:
    """Fetch crisp thumbnail bytes into base64 JPEG for reliable browser/offline/PDF display."""
    if not url or not url.startswith(("https://", "http://")):
        return ""
    for attempt in range(2):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT}, method="GET")
            with urllib.request.urlopen(req, timeout=_REQUEST_TIMEOUT_SEC) as resp:
                raw = resp.read(3_000_000)
            if not raw:
                return ""
            with Image.open(io.BytesIO(raw)) as img:
                # Flatten transparent PNG/SVG diagrams onto soft dark-friendly or crisp white card background
                if img.mode in ("RGBA", "LA") or ("transparency" in img.info):
                    rgba = img.convert("RGBA")
                    bg = Image.new("RGBA", rgba.size, (245, 247, 250, 255))
                    bg.alpha_composite(rgba)
                    rgb = bg.convert("RGB")
                else:
                    rgb = img.convert("RGB")
                rgb.thumbnail((max_px, max_px), Image.Resampling.LANCZOS)
                buf = io.BytesIO()
                rgb.save(buf, format="JPEG", quality=76, optimize=True)
                encoded = base64.b64encode(buf.getvalue()).decode("ascii")
                return encoded if len(encoded) <= 130_000 else ""
        except Exception:
            if attempt == 0:
                continue
            return ""
    return ""


def _search_wikipedia(query: str, caption: str, limit: int = 2) -> list[dict[str, str]]:
    """Query English Wikipedia curated page lead images (free, no API key, English labels)."""
    params = {
        "action": "query",
        "generator": "search",
        "gsrsearch": query,
        "gsrlimit": str(max(4, limit * 3)),
        "prop": "pageimages|info",
        "piprop": "thumbnail|original",
        "pithumbsize": "720",
        "inprop": "url",
        "format": "json",
    }
    url = "https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode(params)
    data = _http_get_json(url)
    pages = (data or {}).get("query", {}).get("pages", {})
    if not isinstance(pages, dict):
        return []

    ordered = sorted(
        pages.values(),
        key=lambda p: int(p.get("index", 9999)) if isinstance(p, dict) else 9999,
    )
    results: list[dict[str, str]] = []
    for page in ordered:
        if not isinstance(page, dict):
            continue
        thumb_obj = page.get("thumbnail") or {}
        thumb_url = str(thumb_obj.get("source") or "")
        orig_obj = page.get("original") or {}
        orig_url = str(orig_obj.get("source") or thumb_url)
        w = int(thumb_obj.get("width") or 0)
        h = int(thumb_obj.get("height") or 0)
        if not thumb_url.startswith("https://"):
            continue
        if (w and w < _MIN_IMAGE_WIDTH) or (h and h < _MIN_IMAGE_HEIGHT):
            continue
        title = _clean_text(page.get("title") or query, limit=100)
        if not _is_safe_candidate(title, query) or _NON_ENGLISH_FILE_RE.search(thumb_url):
            continue

        display_orig = orig_url if (orig_url.startswith("https://") and not orig_url.lower().endswith(".svg")) else thumb_url
        results.append(
            {
                "url": display_orig,
                "thumb_url": thumb_url,
                "title": title,
                "caption": caption or title,
                "source_name": "Wikipedia",
                "source_url": str(page.get("fullurl") or "https://en.wikipedia.org"),
                "license": "CC BY-SA / Wikipedia",
                "author": "",
                "query": query,
            }
        )
        if len(results) >= limit:
            break
    return results


def _search_wikimedia(query: str, caption: str, limit: int = 2) -> list[dict[str, str]]:
    """Query Wikimedia Commons (free, open-licensed, zero API key required)."""
    params = {
        "action": "query",
        "generator": "search",
        "gsrnamespace": "6",
        "gsrsearch": f"{query} filetype:bitmap|drawing",
        "gsrlimit": str(max(6, limit * 4)),
        "prop": "imageinfo",
        "iiprop": "url|size|mime|extmetadata",
        "iiurlwidth": "720",
        "format": "json",
        "origin": "*",
    }
    url = "https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(params)
    data = _http_get_json(url)
    pages = (data or {}).get("query", {}).get("pages", {})
    if not isinstance(pages, dict):
        return []

    results: list[dict[str, str]] = []
    ordered_pages = sorted(
        pages.values(),
        key=lambda p: int(p.get("index", 9999)) if isinstance(p, dict) else 9999,
    )
    ascii_query = all(ord(ch) < 128 for ch in query)

    for page in ordered_pages:
        if not isinstance(page, dict):
            continue
        raw_title = str(page.get("title") or "").removeprefix("File:")
        if ascii_query and _NON_ENGLISH_FILE_RE.search(raw_title):
            continue
        title = _clean_text(raw_title, limit=100)
        if not _is_safe_candidate(title, query):
            continue
        infos = page.get("imageinfo") or []
        if not infos or not isinstance(infos[0], dict):
            continue
        info = infos[0]
        mime = str(info.get("mime") or "").lower()
        if not (mime.startswith("image/") or mime == "application/svg+xml"):
            continue

        width = int(info.get("width") or 0)
        height = int(info.get("height") or 0)
        if width and width < _MIN_IMAGE_WIDTH:
            continue
        if height and height < _MIN_IMAGE_HEIGHT:
            continue

        thumb_url = str(info.get("thumburl") or "")
        orig_url = str(info.get("url") or "")
        display_url = thumb_url or orig_url
        if not display_url.startswith("https://"):
            continue
        full_url = orig_url if (orig_url.startswith("https://") and mime != "image/svg+xml") else display_url

        meta = info.get("extmetadata") or {}
        lic = _clean_text(((meta.get("LicenseShortName") or {}).get("value")), limit=40) or "Open License"
        author = _clean_text(((meta.get("Artist") or {}).get("value")), limit=60)
        source_url = str(info.get("descriptionurl") or "https://commons.wikimedia.org")

        results.append(
            {
                "url": full_url,
                "thumb_url": display_url,
                "title": title,
                "caption": caption or title,
                "source_name": "Wikimedia Commons",
                "source_url": source_url,
                "license": lic,
                "author": author,
                "query": query,
            }
        )
        if len(results) >= limit:
            break
    return results


def _search_openverse(query: str, caption: str, limit: int = 2) -> list[dict[str, str]]:
    """Query Openverse Creative Commons API (free, no key needed; photography & diagrams)."""
    url = "https://api.openverse.org/v1/images/?" + urllib.parse.urlencode(
        {"q": query, "page_size": str(max(4, limit * 2)), "mature": "false"}
    )
    data = _http_get_json(url)
    items = (data or {}).get("results") or []
    results: list[dict[str, str]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        w = int(item.get("width") or 0)
        h = int(item.get("height") or 0)
        if (w and w < _MIN_IMAGE_WIDTH) or (h and h < _MIN_IMAGE_HEIGHT):
            continue
        thumb = str(item.get("thumbnail") or item.get("url") or "")
        full = str(item.get("url") or thumb)
        if not thumb.startswith("https://"):
            continue
        title = _clean_text(item.get("title") or query, limit=100)
        if not _is_safe_candidate(title, query):
            continue
        src_label = str(item.get("source") or "Openverse").title()
        if src_label.lower() == "flickr":
            src_label = "Openverse / Flickr"
        elif src_label.lower() == "wikimedia":
            src_label = "Wikimedia Commons"
        lic = str(item.get("license") or "CC").upper()
        results.append(
            {
                "url": full if full.startswith("https://") else thumb,
                "thumb_url": thumb,
                "title": title,
                "caption": caption or title,
                "source_name": src_label,
                "source_url": str(item.get("foreign_landing_url") or full or thumb),
                "license": f"CC-{lic}" if not lic.startswith("CC") else lic,
                "author": _clean_text(item.get("creator"), limit=60),
                "query": query,
            }
        )
        if len(results) >= limit:
            break
    return results


def _search_pexels(query: str, caption: str, limit: int = 2) -> list[dict[str, str]]:
    api_key = (os.getenv("PEXELS_API_KEY") or "").strip()
    if not api_key:
        return []
    url = "https://api.pexels.com/v1/search?" + urllib.parse.urlencode(
        {"query": query, "per_page": str(max(2, limit * 2))}
    )
    data = _http_get_json(url, headers={"Authorization": api_key})
    photos = (data or {}).get("photos") or []
    results: list[dict[str, str]] = []
    for p in photos:
        if not isinstance(p, dict):
            continue
        if int(p.get("width") or 0) < _MIN_IMAGE_WIDTH or int(p.get("height") or 0) < _MIN_IMAGE_HEIGHT:
            continue
        src = p.get("src") or {}
        thumb = str(src.get("medium") or src.get("large") or "")
        full = str(src.get("large2x") or src.get("large") or thumb)
        if not thumb.startswith("https://"):
            continue
        alt = _clean_text(p.get("alt") or query, limit=100)
        if not _is_safe_candidate(alt, query):
            continue
        results.append(
            {
                "url": full,
                "thumb_url": thumb,
                "title": alt,
                "caption": caption or alt,
                "source_name": "Pexels",
                "source_url": str(p.get("url") or "https://www.pexels.com"),
                "license": "Pexels License",
                "author": _clean_text(p.get("photographer"), limit=60),
                "query": query,
            }
        )
        if len(results) >= limit:
            break
    return results


def _search_unsplash(query: str, caption: str, limit: int = 2) -> list[dict[str, str]]:
    access_key = (os.getenv("UNSPLASH_ACCESS_KEY") or "").strip()
    if not access_key:
        return []
    url = "https://api.unsplash.com/search/photos?" + urllib.parse.urlencode(
        {"query": query, "per_page": str(max(2, limit * 2)), "content_filter": "high"}
    )
    data = _http_get_json(url, headers={"Authorization": f"Client-ID {access_key}"})
    items = (data or {}).get("results") or []
    results: list[dict[str, str]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        if int(item.get("width") or 0) < _MIN_IMAGE_WIDTH or int(item.get("height") or 0) < _MIN_IMAGE_HEIGHT:
            continue
        urls = item.get("urls") or {}
        thumb = str(urls.get("small") or urls.get("regular") or "")
        full = str(urls.get("regular") or urls.get("full") or thumb)
        if not thumb.startswith("https://"):
            continue
        desc = _clean_text(item.get("alt_description") or item.get("description") or query, limit=100)
        if not _is_safe_candidate(desc, query):
            continue
        user_obj = item.get("user") or {}
        links = item.get("links") or {}
        results.append(
            {
                "url": full,
                "thumb_url": thumb,
                "title": desc,
                "caption": caption or desc,
                "source_name": "Unsplash",
                "source_url": str(links.get("html") or "https://unsplash.com"),
                "license": "Unsplash License",
                "author": _clean_text(user_obj.get("name"), limit=60),
                "query": query,
            }
        )
        if len(results) >= limit:
            break
    return results


def _search_google_cse(query: str, caption: str, limit: int = 2) -> list[dict[str, str]]:
    api_key = (os.getenv("GOOGLE_CSE_API_KEY") or "").strip()
    cx = (os.getenv("GOOGLE_CSE_CX") or "").strip()
    if not api_key or not cx:
        return []
    url = "https://www.googleapis.com/customsearch/v1?" + urllib.parse.urlencode(
        {
            "key": api_key,
            "cx": cx,
            "q": query,
            "searchType": "image",
            "safe": "active",
            "num": str(max(2, min(10, limit * 2))),
        }
    )
    data = _http_get_json(url)
    items = (data or {}).get("items") or []
    results: list[dict[str, str]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        link = str(item.get("link") or "")
        img_meta = item.get("image") or {}
        thumb = str(img_meta.get("thumbnailLink") or link)
        w = int(img_meta.get("width") or 0)
        h = int(img_meta.get("height") or 0)
        if (w and w < _MIN_IMAGE_WIDTH) or (h and h < _MIN_IMAGE_HEIGHT):
            continue
        if not link.startswith("https://"):
            continue
        title = _clean_text(item.get("title") or query, limit=100)
        if not _is_safe_candidate(title, query):
            continue
        results.append(
            {
                "url": link,
                "thumb_url": thumb if thumb.startswith("https://") else link,
                "title": title,
                "caption": caption or title,
                "source_name": _clean_text(item.get("displayLink"), limit=40) or "Web Source",
                "source_url": str(img_meta.get("contextLink") or link),
                "license": "See source page",
                "author": "",
                "query": query,
            }
        )
        if len(results) >= limit:
            break
    return results


def _search_bing(query: str, caption: str, limit: int = 2) -> list[dict[str, str]]:
    bing_key = (os.getenv("BING_SEARCH_KEY") or "").strip()
    if not bing_key:
        return []
    url = "https://api.bing.microsoft.com/v7.0/images/search?" + urllib.parse.urlencode(
        {"q": query, "safeSearch": "Strict", "count": str(max(2, limit * 2))}
    )
    data = _http_get_json(url, headers={"Ocp-Apim-Subscription-Key": bing_key})
    items = (data or {}).get("value") or []
    results: list[dict[str, str]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        if int(item.get("width") or 0) < _MIN_IMAGE_WIDTH or int(item.get("height") or 0) < _MIN_IMAGE_HEIGHT:
            continue
        content_url = str(item.get("contentUrl") or "")
        thumb = str(item.get("thumbnailUrl") or content_url)
        if not content_url.startswith("https://"):
            continue
        name = _clean_text(item.get("name") or query, limit=100)
        if not _is_safe_candidate(name, query):
            continue
        results.append(
            {
                "url": content_url,
                "thumb_url": thumb if thumb.startswith("https://") else content_url,
                "title": name,
                "caption": caption or name,
                "source_name": _clean_text(item.get("hostPageDisplayUrl"), limit=40) or "Bing Image",
                "source_url": str(item.get("hostPageUrl") or content_url),
                "license": "See source page",
                "author": "",
                "query": query,
            }
        )
        if len(results) >= limit:
            break
    return results


def search_single_query(query: str, caption: str = "", limit: int = 2) -> list[dict[str, str]]:
    """Search ordered free & env-configured providers until safe images are found."""
    clean_q = _clean_text(query, limit=120)
    if not clean_q or not _is_safe_candidate(clean_q, clean_q):
        return []

    q_lower = clean_q.lower()
    is_photo = any(term in q_lower for term in _PHOTO_FIRST_TERMS)
    if is_photo:
        providers = (
            _search_pexels,
            _search_unsplash,
            _search_openverse,
            _search_wikimedia,
            _search_wikipedia,
            _search_google_cse,
            _search_bing,
        )
    else:
        providers = (
            _search_wikipedia,
            _search_wikimedia,
            _search_openverse,
            _search_pexels,
            _search_unsplash,
            _search_google_cse,
            _search_bing,
        )

    for fn in providers:
        try:
            hits = fn(clean_q, caption, limit=limit)
            if hits:
                return hits
        except Exception:
            continue
    return []


@st.cache_data(ttl=_CACHE_TTL_SEC, show_spinner=False)
def _cached_fetch_images_tuple(queries_tuple: tuple[tuple[str, str], ...], max_images: int) -> list[dict[str, str]]:
    results: list[dict[str, str]] = []
    seen_urls: set[str] = set()
    per_query = 2 if len(queries_tuple) <= 2 else 1

    for q, cap in queries_tuple:
        if len(results) >= max_images:
            break
        hits = search_single_query(q, cap, limit=per_query)
        if not hits and "diagram" not in q.lower():
            hits = search_single_query(f"{q} diagram", cap, limit=1)
        for item in hits:
            u = item.get("thumb_url") or item.get("url") or ""
            if not u or u in seen_urls:
                continue
            seen_urls.add(u)
            thumb_b64 = download_thumbnail_b64(item.get("thumb_url") or u)
            enriched = dict(item)
            if thumb_b64:
                enriched["thumb_b64"] = thumb_b64
            results.append(enriched)
            if len(results) >= max_images:
                break
    return results[:max_images]


def fetch_relevant_images(
    query_items: list[dict[str, str]],
    *,
    max_images: int = MAX_IMAGES_PER_ANSWER,
) -> list[dict[str, str]]:
    """Fetch up to max_images safe, attributed images with 24h cache & silent fallback."""
    capped = min(MAX_IMAGES_PER_ANSWER, max(1, int(max_images)))
    pairs = tuple(
        (str(it.get("query") or "").strip(), str(it.get("caption") or "").strip())
        for it in (query_items or [])
        if str(it.get("query") or "").strip()
    )[:capped]
    if not pairs:
        return []
    try:
        copied = [dict(r) for r in _cached_fetch_images_tuple(pairs, capped)]
        return copied[:capped]
    except Exception:
        return []


_GRID_CSS = """
:host {
  display: block;
  width: 100%;
  font-family: var(--st-font, 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif);
}
.img-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  margin: 8px 0 6px;
}
.img-grid.single {
  grid-template-columns: minmax(0, 560px);
}
@media (max-width: 640px) {
  .img-grid, .img-grid.single {
    grid-template-columns: repeat(auto-fit, minmax(175px, 1fr));
  }
}
.img-card {
  background: rgba(30, 31, 32, 0.78);
  border: 1px solid rgba(255, 255, 255, 0.11);
  border-radius: 16px;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  transition: border-color 150ms ease, transform 150ms ease;
}
.img-card:hover {
  border-color: rgba(138, 180, 248, 0.45);
  transform: translateY(-1px);
}
.img-thumb-wrap {
  position: relative;
  width: 100%;
  aspect-ratio: 16 / 10;
  background: linear-gradient(90deg, #1a1c20 0%, #262933 50%, #1a1c20 100%);
  background-size: 200% 100%;
  animation: imgSkel 1.4s ease-in-out infinite;
  cursor: zoom-in;
  overflow: hidden;
  display: flex;
  align-items: center;
  justify-content: center;
}
.img-grid.single .img-thumb-wrap {
  aspect-ratio: 16 / 9;
  max-height: 360px;
}
.img-thumb-wrap.loaded {
  animation: none;
  background: #16181D;
}
@keyframes imgSkel {
  0% { background-position: 200% 0; }
  100% { background-position: -200% 0; }
}
.img-thumb-wrap img {
  width: 100%;
  height: 100%;
  object-fit: contain;
  display: block;
  opacity: 0;
  transition: opacity 220ms ease;
}
.img-thumb-wrap.loaded img {
  opacity: 1;
}
.img-meta {
  padding: 9px 12px 10px;
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.img-cap {
  font-size: 0.82rem;
  font-weight: 500;
  color: #E3E3E3;
  line-height: 1.38;
}
.img-src {
  font-size: 0.71rem;
  color: #9AA0A6;
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
}
.img-src a {
  color: #8AB4F8;
  text-decoration: none;
}
.img-src a:hover {
  text-decoration: underline;
}
"""

_GRID_HTML = """<div id="stem-img-grid" class="img-grid" role="list"></div>"""

_GRID_JS = """
export default function (component) {
  const { data, parentElement, setTriggerValue } = component;
  const grid = parentElement && parentElement.querySelector("#stem-img-grid");
  if (!grid || !data) return;

  const images = Array.isArray(data.images) ? data.images : [];
  grid.classList.toggle("single", images.length === 1);
  grid.innerHTML = "";

  images.forEach((item, idx) => {
    const card = document.createElement("figure");
    card.className = "img-card";
    card.style.margin = "0";
    card.setAttribute("role", "listitem");

    const wrap = document.createElement("div");
    wrap.className = "img-thumb-wrap";
    wrap.title = "Click to enlarge";

    const img = document.createElement("img");
    img.loading = "lazy";
    img.decoding = "async";
    img.alt = item.caption || item.title || "STEM reference image";
    const remoteSrc = item.thumb_url || item.url || "";
    const offlineFallback = item.thumb_b64 ? `data:image/jpeg;base64,${item.thumb_b64}` : "";
    // Prefer verified cached data URI first for hotlink-restricted CDNs like Wikimedia, else remote
    img.src = (offlineFallback && remoteSrc.includes("wikimedia.org"))
      ? offlineFallback
      : (remoteSrc || offlineFallback);

    img.onload = () => wrap.classList.add("loaded");
    img.onerror = () => {
      if (offlineFallback && img.src !== offlineFallback) {
        img.src = offlineFallback;
      } else {
        card.style.display = "none";
      }
    };
    if (img.complete && img.naturalWidth > 0) {
      wrap.classList.add("loaded");
    }

    wrap.onclick = () => {
      setTriggerValue("enlarge", {
        item,
        nonce: `${Date.now()}_${idx}_${Math.random().toString(36).slice(2, 6)}`,
      });
    };
    wrap.appendChild(img);

    const meta = document.createElement("figcaption");
    meta.className = "img-meta";

    const cap = document.createElement("div");
    cap.className = "img-cap";
    cap.textContent = item.caption || item.title || "Visual reference";

    const srcRow = document.createElement("div");
    srcRow.className = "img-src";
    const srcSpan = document.createElement("span");
    srcSpan.textContent = "Source: ";
    const srcLink = document.createElement("a");
    srcLink.href = item.source_url || item.url || "#";
    srcLink.target = "_blank";
    srcLink.rel = "noopener noreferrer";
    srcLink.textContent = item.source_name || "Web";
    srcRow.appendChild(srcSpan);
    srcRow.appendChild(srcLink);

    if (item.license) {
      const licSpan = document.createElement("span");
      licSpan.textContent = `· ${item.license}`;
      srcRow.appendChild(licSpan);
    }

    meta.appendChild(cap);
    meta.appendChild(srcRow);
    card.appendChild(wrap);
    card.appendChild(meta);
    grid.appendChild(card);
  });
}
"""

_GRID_REG: dict[int, object] = {}


def render_relevant_images_grid(images: list[dict[str, Any]], *, key: str):
    """Render responsive lazy-loaded image cards with skeleton loaders and click-to-enlarge."""
    if not images:
        return None
    from streamlit.runtime import Runtime

    reg_id = id(Runtime.instance().bidi_component_registry) if Runtime.exists() else 0
    if reg_id not in _GRID_REG:
        _GRID_REG[reg_id] = st.components.v2.component(
            "stem_relevant_images_grid",
            html=_GRID_HTML,
            css=_GRID_CSS,
            js=_GRID_JS,
        )
    comp = _GRID_REG[reg_id]
    return comp(
        key=key,
        data={"images": images[:MAX_IMAGES_PER_ANSWER]},
        on_enlarge_change=lambda: None,
    )
