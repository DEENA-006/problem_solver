"""Study note exporters (Markdown, print-ready KaTeX HTML, PDF with images) & Copy Solution button."""

from __future__ import annotations

import base64
import html
import io
import json
import re
import time
from typing import Any

from fpdf import FPDF
from PIL import Image
import streamlit as st

from image_search import download_thumbnail_b64, strip_image_query_blocks
from llm_helpers import close_open_markdown_fences, extract_message_images

_PLOT_SPEC_RE = re.compile(r"```plot_spec\s*[\s\S]*?```", re.IGNORECASE)


def _clean_export_text(raw: str) -> str:
    txt = strip_image_query_blocks(str(raw or ""))
    txt = _PLOT_SPEC_RE.sub("", txt)
    txt = close_open_markdown_fences(txt)
    return re.sub(r"\n{3,}", "\n\n", txt).strip()

_LATIN_SAFE_SUBS = {
    "→": "->",
    "←": "<-",
    "↔": "<->",
    "×": "*",
    "·": "*",
    "÷": "/",
    "−": "-",
    "–": "-",
    "—": "--",
    "≤": "<=",
    "≥": ">=",
    "≠": "!=",
    "≈": "~=",
    "±": "+/-",
    "∞": "infinity",
    "π": "pi",
    "θ": "theta",
    "Δ": "Delta",
    "λ": "lambda",
    "μ": "mu",
    "σ": "sigma",
    "α": "alpha",
    "β": "beta",
    "γ": "gamma",
    "²": "^2",
    "³": "^3",
    "√": "sqrt",
    "∫": "integral",
    "∑": "sum",
    "°": " deg",
    "’": "'",
    "‘": "'",
    "“": '"',
    "”": '"',
    "…": "...",
    "•": "-",
}


def _to_pdf_safe_text(text: str) -> str:
    res = str(text or "")
    for src, dst in _LATIN_SAFE_SUBS.items():
        res = res.replace(src, dst)
    return res.encode("latin-1", errors="replace").decode("latin-1")


def build_markdown_export(
    messages: list[dict[str, Any]],
    *,
    title: str = "STEM Tutor Study Notes",
    level: str = "Undergraduate",
    style: str = "Step-by-step",
) -> str:
    lines = [
        f"# {title}\n",
        f"- **Date**: {time.strftime('%Y-%m-%d %H:%M')}",
        f"- **Level**: {level}",
        f"- **Style**: {style}\n",
        "---\n",
    ]
    for msg in messages or []:
        who = "Student" if msg.get("role") == "user" else "STEM Tutor"
        imgs = extract_message_images(msg)
        img_note = f"\n*(Attached {len(imgs)} image(s))*\n" if imgs else ""
        cleaned_body = _clean_export_text(str(msg.get("content") or ""))
        lines.append(f"## {who}\n{img_note}\n{cleaned_body}\n\n---\n")
    return "\n".join(lines)


def _format_html_body_with_code(raw: str) -> str:
    parts = re.split(r"(```[\s\S]*?```)", str(raw or ""))
    chunks: list[str] = []
    for part in parts:
        if part.startswith("```") and part.endswith("```"):
            inner = re.sub(r"^```[^\n]*\n?", "", part).removesuffix("```")
            chunks.append(f"<pre><code>{html.escape(inner)}</code></pre>")
        else:
            chunks.append(html.escape(part).replace("\n", "<br>"))
    return "".join(chunks)


def build_html_export(
    messages: list[dict[str, Any]],
    *,
    title: str = "STEM Tutor Study Notes",
    level: str = "Undergraduate",
    style: str = "Step-by-step",
) -> str:
    """Generate a self-contained formatted HTML export with KaTeX math and embedded images."""
    msg_blocks: list[str] = []
    for msg in messages or []:
        role = msg.get("role", "user")
        who = "Student" if role == "user" else "STEM Tutor"
        cls = "msg user" if role == "user" else "msg assistant"

        img_html_parts: list[str] = []
        for img_item in extract_message_images(msg):
            b64 = base64.b64encode(img_item["bytes"]).decode("ascii")
            mime = img_item.get("mime_type") or "image/jpeg"
            img_html_parts.append(
                f'<img src="data:{mime};base64,{b64}" alt="{html.escape(img_item.get("name", "image"))}" />'
            )

        body_html = _format_html_body_with_code(_clean_export_text(str(msg.get("content") or "")))
        rel_html_parts: list[str] = []
        for rim in (msg.get("relevant_images") or [])[:4]:
            cap = html.escape(str(rim.get("caption") or rim.get("title") or "Reference diagram"))
            src_name = html.escape(str(rim.get("source_name") or "Web"))
            src_url = html.escape(str(rim.get("source_url") or rim.get("url") or "#"))
            lic = html.escape(str(rim.get("license") or ""))
            author = html.escape(str(rim.get("author") or ""))
            thumb_b64 = rim.get("thumb_b64")
            src_attr = (
                f"data:image/jpeg;base64,{thumb_b64}"
                if thumb_b64
                else html.escape(str(rim.get("thumb_url") or rim.get("url") or ""))
            )
            if not src_attr:
                continue
            credit_bits = [f'Source: <a href="{src_url}" target="_blank" rel="noopener noreferrer">{src_name}</a>']
            if lic:
                credit_bits.append(lic)
            if author:
                credit_bits.append(author)
            rel_html_parts.append(
                '<figure class="ref-fig">'
                f'<img src="{src_attr}" alt="{cap}" loading="lazy" />'
                f'<figcaption>{cap} &mdash; {" &middot; ".join(credit_bits)}</figcaption>'
                "</figure>"
            )
        rel_block = f'<div class="ref-grid">{"".join(rel_html_parts)}</div>' if rel_html_parts else ""
        msg_blocks.append(
            f'<section class="{cls}">'
            f'<div class="role">{who}</div>'
            f'{"".join(img_html_parts)}'
            f'<div class="content">{body_html}</div>'
            f'{rel_block}'
            f"</section>"
        )

    title_esc = html.escape(title)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>{title_esc}</title>
  <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/katex@0.16.21/dist/katex.min.css" />
  <style>
    body {{
      margin: 0;
      padding: 28px 20px;
      background: #F8FAFC;
      color: #0F172A;
      font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
    }}
    .sheet {{
      max-width: 820px;
      margin: 0 auto;
      background: #FFFFFF;
      border: 1px solid #E2E8F0;
      border-radius: 14px;
      padding: 28px 30px;
    }}
    header {{
      display: flex;
      justify-content: space-between;
      align-items: flex-start;
      border-bottom: 1px solid #E2E8F0;
      padding-bottom: 14px;
      margin-bottom: 20px;
    }}
    h1 {{ margin: 0 0 6px; font-size: 1.45rem; }}
    .meta {{ color: #475569; font-size: 0.85rem; }}
    .print-btn {{
      padding: 8px 16px;
      border-radius: 9999px;
      border: 1px solid #CBD5E1;
      background: #EFF6FF;
      color: #1D4ED8;
      font-weight: 600;
      cursor: pointer;
    }}
    .msg {{ margin-bottom: 18px; padding: 14px 16px; border-radius: 12px; page-break-inside: avoid; }}
    .msg.user {{ background: #F1F5F9; border: 1px solid #E2E8F0; }}
    .msg.assistant {{ background: #FFFFFF; border: 1px solid #CBD5E1; }}
    .role {{ font-size: 0.75rem; font-weight: 700; text-transform: uppercase; color: #2563EB; margin-bottom: 6px; }}
    .msg img {{ max-width: 320px; border-radius: 8px; margin: 6px 0 10px; display: block; }}
    .ref-grid {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; margin-top: 12px; }}
    .ref-fig {{ margin: 0; border: 1px solid #E2E8F0; border-radius: 10px; padding: 8px; background: #F8FAFC; page-break-inside: avoid; }}
    .ref-fig img {{ max-width: 100%; width: 100%; max-height: 210px; object-fit: cover; margin: 0 0 6px; border-radius: 6px; }}
    .ref-fig figcaption {{ font-size: 0.78rem; color: #475569; line-height: 1.4; }}
    .content {{ line-height: 1.68; font-size: 0.96rem; }}
    pre {{ background: #0F172A; color: #F8FAFC; padding: 12px; border-radius: 8px; overflow-x: auto; font-size: 0.85rem; }}
    @media print {{
      body {{ background: #FFFFFF; padding: 0; }}
      .sheet {{ border: 0; padding: 0; }}
      .print-btn {{ display: none; }}
    }}
  </style>
</head>
<body>
  <main class="sheet">
    <header>
      <div>
        <h1>{title_esc}</h1>
        <div class="meta">{time.strftime('%Y-%m-%d %H:%M')} &middot; {html.escape(level)} &middot; {html.escape(style)}</div>
      </div>
      <button class="print-btn" onclick="window.print()">Print / Save PDF</button>
    </header>
    {''.join(msg_blocks)}
  </main>
  <script defer src="https://cdn.jsdelivr.net/npm/katex@0.16.21/dist/katex.min.js"></script>
  <script defer src="https://cdn.jsdelivr.net/npm/katex@0.16.21/dist/contrib/auto-render.min.js"
    onload="renderMathInElement(document.body, {{delimiters:[{{left:'$$',right:'$$',display:true}},{{left:'$',right:'$',display:false}}],throwOnError:false}});"></script>
</body>
</html>"""


def build_pdf_export(
    messages: list[dict[str, Any]],
    *,
    title: str = "STEM Tutor Study Notes",
    level: str = "Undergraduate",
    style: str = "Step-by-step",
) -> bytes:
    """Build a clean print-ready PDF (embedding user-uploaded images) using fpdf2."""
    from fpdf import XPos, YPos

    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 10, _to_pdf_safe_text(title), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(100, 116, 139)
    pdf.cell(
        0,
        6,
        _to_pdf_safe_text(f"{time.strftime('%Y-%m-%d %H:%M')} | {level} | {style}"),
        new_x=XPos.LMARGIN,
        new_y=YPos.NEXT,
    )
    pdf.ln(4)

    for msg in messages or []:
        role = "Student" if msg.get("role") == "user" else "STEM Tutor"
        pdf.set_text_color(37, 99, 235)
        pdf.set_font("Helvetica", "B", 11)
        pdf.cell(0, 7, role, new_x=XPos.LMARGIN, new_y=YPos.NEXT)

        for img_item in extract_message_images(msg):
            try:
                with Image.open(io.BytesIO(img_item["bytes"])) as im:
                    rgb = im.convert("RGB")
                    buf = io.BytesIO()
                    rgb.save(buf, format="JPEG", quality=85)
                    buf.seek(0)
                    pdf.image(buf, w=min(90, pdf.w - 30))
                    pdf.ln(3)
            except Exception:
                pass

        pdf.set_text_color(15, 23, 42)
        pdf.set_font("Helvetica", "", 10)
        safe_body = _to_pdf_safe_text(_clean_export_text(str(msg.get("content") or "")))
        pdf.multi_cell(0, 5.5, safe_body)

        for rim in (msg.get("relevant_images") or [])[:4]:
            cap = str(rim.get("caption") or rim.get("title") or "Visual reference")
            src_name = str(rim.get("source_name") or "Web")
            lic = str(rim.get("license") or "")
            author = str(rim.get("author") or "")
            thumb_b64 = rim.get("thumb_b64") or download_thumbnail_b64(
                str(rim.get("thumb_url") or rim.get("url") or "")
            )
            if thumb_b64:
                try:
                    raw_img = base64.b64decode(thumb_b64)
                    with Image.open(io.BytesIO(raw_img)) as im:
                        rgb = im.convert("RGB")
                        buf = io.BytesIO()
                        rgb.save(buf, format="JPEG", quality=82)
                        buf.seek(0)
                        pdf.ln(2)
                        pdf.image(buf, w=min(85, pdf.w - 30))
                        pdf.ln(2)
                except Exception:
                    pass
            credit_line = f"{cap} — Source: {src_name}"
            if lic:
                credit_line += f" ({lic})"
            if author:
                credit_line += f" · {author}"
            pdf.set_font("Helvetica", "I", 8.5)
            pdf.set_text_color(100, 116, 139)
            pdf.multi_cell(0, 4.5, _to_pdf_safe_text(credit_line))
        pdf.ln(4)

    return bytes(pdf.output())


_COPY_CSS = """
:host {
  display: inline-flex;
  align-items: center;
  font-family: var(--st-font, 'Inter', -apple-system, sans-serif);
}
.copy-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  background: transparent;
  border: 1px solid rgba(255, 255, 255, 0.11);
  border-radius: 9999px;
  color: #9AA0A6;
  font: inherit;
  font-size: 0.76rem;
  font-weight: 500;
  padding: 4px 11px;
  cursor: pointer;
  white-space: nowrap;
  transition: background-color 140ms ease, color 140ms ease, border-color 140ms ease;
}
.copy-btn:hover {
  background: #1E1F20;
  color: #8AB4F8;
  border-color: rgba(138, 180, 248, 0.45);
}
.copy-btn.copied {
  color: #6EE7B7;
  border-color: rgba(16, 185, 129, 0.45);
}
"""

_COPY_HTML = """<button id="copy-sol-btn" type="button" class="copy-btn">Copy solution</button>"""

_COPY_JS = """
export default function (component) {
  const { data, parentElement } = component;
  const btn = parentElement && parentElement.querySelector("#copy-sol-btn");
  if (!btn || !data) return;

  btn.onclick = async () => {
    const text = String(data.text || "");
    try {
      await navigator.clipboard.writeText(text);
    } catch (_) {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      try { document.execCommand("copy"); } catch (_2) {}
      ta.remove();
    }
    btn.classList.add("copied");
    btn.textContent = "Copied ✓";
    setTimeout(() => {
      btn.classList.remove("copied");
      btn.textContent = "Copy solution";
    }, 1800);
  };
}
"""

_COPY_REG: dict[int, object] = {}


def render_copy_solution_button(text: str, *, key: str) -> None:
    """Render a 1-tap clipboard copy pill on an assistant solution."""
    from streamlit.runtime import Runtime

    reg_id = id(Runtime.instance().bidi_component_registry) if Runtime.exists() else 0
    if reg_id not in _COPY_REG:
        _COPY_REG[reg_id] = st.components.v2.component(
            "stem_copy_solution_btn",
            html=_COPY_HTML,
            css=_COPY_CSS,
            js=_COPY_JS,
        )
    comp = _COPY_REG[reg_id]
    comp(key=key, data={"text": text}, width="content")
