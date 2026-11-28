import base64
import html
import io
import os
import random
import re
import time
import uuid
from pathlib import Path
from dotenv import load_dotenv
from google import genai
from google.genai import types
from PIL import Image
import streamlit as st

import chat_memory
from memory_bridge import render_memory_bridge
from pwa_install import render_install_pill
from sidebar_ui import render_sidebar


def _get_hero_icon_data_uri() -> str:
    """Load the custom app icon as a data URI (st.html DOMPurify allows <img>, strips <svg>)."""
    base_dir = Path(__file__).resolve().parent
    for rel in ("static/icons/icon-192.png", "static/icons/favicon.png"):
        target = base_dir / rel
        if target.is_file():
            b64 = base64.b64encode(target.read_bytes()).decode("ascii")
            return f"data:image/png;base64,{b64}"
    return ""


_HERO_ICON_DATA_URI = _get_hero_icon_data_uri()

load_dotenv()

# Read API key from environment variable (local .env) or Streamlit Secrets (Cloud)
api_key = os.getenv("GEMINI_API_KEY")
if not api_key:
    try:
        api_key = st.secrets.get("GEMINI_API_KEY")
    except Exception:
        api_key = None


@st.cache_resource
def get_genai_client(key: str | None) -> genai.Client:
    """Create and cache the Google GenAI client."""
    return genai.Client(api_key=key)


client = get_genai_client(api_key)

# ── Custom Gemini & User SVG Avatars (Replaces Streamlit's default robot icon) ─
GEMINI_AVATAR_SVG = """
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40" width="40" height="40">
  <defs>
    <linearGradient id="gemBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#1E293B"/>
      <stop offset="100%" stop-color="#131314"/>
    </linearGradient>
    <linearGradient id="gemRing" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#4285F4"/>
      <stop offset="50%" stop-color="#9B72CB"/>
      <stop offset="100%" stop-color="#38BDF8"/>
    </linearGradient>
    <linearGradient id="gemStar" x1="10%" y1="10%" x2="90%" y2="90%">
      <stop offset="0%" stop-color="#4E82EE"/>
      <stop offset="45%" stop-color="#9B72CB"/>
      <stop offset="80%" stop-color="#D96570"/>
      <stop offset="100%" stop-color="#38BDF8"/>
    </linearGradient>
  </defs>
  <rect x="1.5" y="1.5" width="37" height="37" rx="12" fill="url(#gemBg)" stroke="url(#gemRing)" stroke-width="1.5"/>
  <path d="M20 7.5C20.45 14.3 25.7 19.55 32.5 20C25.7 20.45 20.45 25.7 20 32.5C19.55 25.7 14.3 20.45 7.5 20C14.3 19.55 19.55 14.3 20 7.5Z" fill="url(#gemStar)"/>
</svg>
""".strip()

USER_AVATAR_SVG = """
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40" width="40" height="40">
  <rect x="1.5" y="1.5" width="37" height="37" rx="12" fill="#282A2C" stroke="#3C4043" stroke-width="1.2"/>
  <circle cx="20" cy="15.5" r="5" fill="#A8C7FA"/>
  <path d="M10.5 31C11.4 25.8 15.2 23 20 23C24.8 23 28.6 25.8 29.5 31" fill="none" stroke="#A8C7FA" stroke-width="2.4" stroke-linecap="round"/>
</svg>
""".strip()

_APP_ICON_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "static",
    "icons",
    "icon-192.png",
)
_ASSISTANT_AVATAR = _APP_ICON_PATH if os.path.isfile(_APP_ICON_PATH) else GEMINI_AVATAR_SVG

st.set_page_config(
    page_title="STEM Tutor — AI Learning Studio",
    page_icon=_APP_ICON_PATH if os.path.isfile(_APP_ICON_PATH) else "✨",
    layout="centered",
    initial_sidebar_state="expanded",
)

# ── Gemini UI Stylesheet (via st.html so Markdown never corrupts HTML) ────────
st.html("""
<style>
:root {
  --gem-bg: #131314;
  --gem-surface: #1E1F20;
  --gem-surface-hover: #282A2C;
  --gem-border: #333537;
  --gem-border-hover: rgba(138, 180, 248, 0.45);
  --gem-text: #E3E3E3;
  --gem-text-muted: #9AA0A6;
  --gem-text-dim: #747775;
  --gem-blue: #8AB4F8;
  --gem-pill-active: rgba(138, 180, 248, 0.16);
  --gem-gradient: linear-gradient(120deg, #4285F4 0%, #9B72CB 45%, #D96570 78%, #38BDF8 100%);
}

html, body, [data-testid="stApp"], [data-testid="stAppViewContainer"] {
  background-color: var(--gem-bg) !important;
  color: var(--gem-text) !important;
}

/* Keep header transparent & preserve sidebar toggle button; hide only Streamlit chrome */
[data-testid="stHeader"] {
  background: transparent !important;
  height: 3.25rem !important;
}
#MainMenu,
[data-testid="stToolbarActions"],
[data-testid="stAppDeployButton"],
[data-testid="stDecoration"],
[data-testid="stStatusWidget"],
footer {
  display: none !important;
}

/* Top-left attractive Sidebar Toggle (when collapsed) & Sidebar Collapse button */
[data-testid="stExpandSidebarButton"] {
  position: fixed !important;
  top: 10px !important;
  left: 12px !important;
  z-index: 100001 !important;
  width: 38px !important;
  height: 38px !important;
  min-width: 38px !important;
  min-height: 38px !important;
  padding: 0 !important;
  border-radius: 11px !important;
  background: linear-gradient(135deg, rgba(30, 31, 34, 0.94), rgba(22, 23, 27, 0.94)) !important;
  border: 1px solid rgba(138, 180, 248, 0.28) !important;
  box-shadow: 0 4px 16px rgba(0, 0, 0, 0.35), inset 0 1px 0 rgba(255, 255, 255, 0.08) !important;
  display: inline-flex !important;
  align-items: center !important;
  justify-content: center !important;
  transition: transform 150ms ease, border-color 150ms ease, box-shadow 150ms ease, background 150ms ease !important;
}
[data-testid="stExpandSidebarButton"] > * {
  display: none !important;
}
[data-testid="stExpandSidebarButton"]::after {
  content: "";
  width: 18px;
  height: 18px;
  background-color: #E3E3E3;
  -webkit-mask: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Crect width='18' height='18' x='3' y='3' rx='3'/%3E%3Cpath d='M9 3v18'/%3E%3Cpath d='m14 9 3 3-3 3'/%3E%3C/svg%3E") center / contain no-repeat;
  mask: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Crect width='18' height='18' x='3' y='3' rx='3'/%3E%3Cpath d='M9 3v18'/%3E%3Cpath d='m14 9 3 3-3 3'/%3E%3C/svg%3E") center / contain no-repeat;
}
[data-testid="stExpandSidebarButton"]:hover {
  transform: translateY(-1px) !important;
  border-color: rgba(138, 180, 248, 0.62) !important;
  background: linear-gradient(135deg, rgba(66, 133, 244, 0.22), rgba(155, 114, 203, 0.16)) !important;
  box-shadow: 0 6px 20px rgba(66, 133, 244, 0.22) !important;
}

[data-testid="stSidebarCollapseButton"] button {
  width: 32px !important;
  height: 32px !important;
  min-width: 32px !important;
  min-height: 32px !important;
  padding: 0 !important;
  color: var(--gem-text) !important;
  border-radius: 9px !important;
  background-color: rgba(255, 255, 255, 0.04) !important;
  border: 1px solid rgba(255, 255, 255, 0.08) !important;
  display: inline-flex !important;
  align-items: center !important;
  justify-content: center !important;
  transition: border-color 150ms ease, background-color 150ms ease !important;
}
[data-testid="stSidebarCollapseButton"] button > * {
  display: none !important;
}
[data-testid="stSidebarCollapseButton"] button::after {
  content: "";
  width: 16px;
  height: 16px;
  background-color: #CBD5E1;
  -webkit-mask: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Crect width='18' height='18' x='3' y='3' rx='3'/%3E%3Cpath d='M9 3v18'/%3E%3Cpath d='m16 15-3-3 3-3'/%3E%3C/svg%3E") center / contain no-repeat;
  mask: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Crect width='18' height='18' x='3' y='3' rx='3'/%3E%3Cpath d='M9 3v18'/%3E%3Cpath d='m16 15-3-3 3-3'/%3E%3C/svg%3E") center / contain no-repeat;
}
[data-testid="stSidebarCollapseButton"] button:hover {
  background-color: rgba(66, 133, 244, 0.16) !important;
  border-color: rgba(138, 180, 248, 0.45) !important;
}

/* ── SIDEBAR SHELL OVERRIDES (Only enforce min-width when expanded!) ── */
[data-testid="stSidebar"][aria-expanded="true"] {
  background: linear-gradient(180deg, #191A1E 0%, #141518 100%) !important;
  border-right: 1px solid rgba(255, 255, 255, 0.07) !important;
  min-width: 288px !important;
}
[data-testid="stSidebar"][aria-expanded="false"] {
  min-width: 0 !important;
  width: 0 !important;
  border-right: none !important;
  overflow: hidden !important;
}
[data-testid="stSidebarHeader"] {
  padding: 0.55rem 0.75rem 0.1rem !important;
  min-height: 2.3rem !important;
  margin-bottom: 0 !important;
}
[data-testid="stSidebarContent"] {
  padding: 0 0.7rem 0.5rem !important;
  overflow: hidden !important;
}
[data-testid="stSidebarUserContent"] {
  padding-top: 0.1rem !important;
}

/* ── ZERO-SCROLL VIEWPORT-LOCKED INITIAL LANDING (Desktop) ── */
[data-testid="stMainBlockContainer"] {
  max-width: 780px !important;
  padding-top: 2.85rem !important;
  padding-bottom: 1.5rem !important;
  padding-left: 1.5rem !important;
  padding-right: 1.5rem !important;
}

@media (min-width: 641px) and (min-height: 600px) {
  [data-testid="stMain"]:has(.gemini-landing-anchor) {
    height: 100dvh !important;
    max-height: 100dvh !important;
    overflow: hidden !important;
  }
  [data-testid="stMain"]:has(.gemini-landing-anchor) [data-testid="stMainBlockContainer"] {
    flex: 1 1 auto !important;
    min-height: 0 !important;
    display: flex !important;
    flex-direction: column !important;
    padding-top: 2.65rem !important;
    padding-bottom: 0.5rem !important;
    max-width: 780px !important;
  }
  [data-testid="stMain"]:has(.gemini-landing-anchor) [data-testid="stMainBlockContainer"] > [data-testid="stVerticalBlock"] {
    flex: 1 1 auto !important;
    display: flex !important;
    flex-direction: column !important;
  }
  [data-testid="stMain"]:has(.gemini-landing-anchor) [data-testid="stVerticalBlock"] > div:has(.gem-topbar) {
    margin-bottom: auto !important;
  }
  [data-testid="stMain"]:has(.gemini-landing-anchor) [data-testid="stVerticalBlock"] > div:has(.gem-landing-tail) {
    margin-top: auto !important;
  }
}

/* ── TOP MODEL BAR ── */
[data-testid="stVerticalBlock"] > div:has(.gem-topbar) {
  border-bottom: 1px solid rgba(255, 255, 255, 0.05);
  padding-bottom: 8px;
  margin-bottom: 8px;
}
.gem-topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
  padding: 4px 0;
}
.gem-topbar-left {
  display: flex;
  align-items: center;
  gap: 8px;
}
.gem-topbar-title {
  font-size: 0.98rem;
  font-weight: 600;
  color: var(--gem-text);
  letter-spacing: -0.02em;
}
.gem-model-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 0.75rem;
  font-weight: 500;
  color: var(--gem-text-muted);
  background: var(--gem-surface);
  border: 1px solid var(--gem-border);
  padding: 3px 10px;
  border-radius: 9999px;
}
.gem-live-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #34D399;
}
.gem-topbar-meta {
  font-size: 0.76rem;
  color: var(--gem-text-dim);
}
@media (max-width: 640px) {
  .gem-topbar-meta {
    display: none !important;
  }
}

/* ── GEMINI SIGN IN & ACCOUNT AVATAR PILLS ── */
.st-key-gem_signin_btn > button {
  background: linear-gradient(135deg, #C2E7FF 0%, #A8C7FA 100%) !important;
  color: #062E6F !important;
  border: none !important;
  border-radius: 9999px !important;
  height: 32px !important;
  min-height: 32px !important;
  padding: 0 15px !important;
  font-size: 0.8rem !important;
  font-weight: 600 !important;
  white-space: nowrap !important;
  box-shadow: 0 2px 10px rgba(66, 133, 244, 0.25) !important;
  transition: transform 140ms ease, filter 140ms ease, box-shadow 140ms ease !important;
}
.st-key-gem_signin_btn > button:hover {
  filter: brightness(1.06) !important;
  transform: translateY(-1px) !important;
  box-shadow: 0 4px 16px rgba(138, 180, 248, 0.4) !important;
}
.st-key-gem_profile_btn > button {
  background: linear-gradient(135deg, rgba(66, 133, 244, 0.2), rgba(155, 114, 203, 0.16)) !important;
  color: #E8F0FE !important;
  border: 1.5px solid rgba(138, 180, 248, 0.5) !important;
  border-radius: 9999px !important;
  height: 32px !important;
  min-height: 32px !important;
  padding: 0 12px !important;
  font-size: 0.8rem !important;
  font-weight: 600 !important;
  white-space: nowrap !important;
  transition: border-color 140ms ease, transform 140ms ease, background 140ms ease !important;
}
.st-key-gem_profile_btn > button:hover {
  border-color: #8AB4F8 !important;
  background: linear-gradient(135deg, rgba(66, 133, 244, 0.3), rgba(155, 114, 203, 0.24)) !important;
  transform: translateY(-1px) !important;
}
[data-testid="stElementContainer"]:has(.st-key-stem_memory_bridge),
.st-key-stem_memory_bridge {
  position: fixed !important;
  width: 0 !important;
  height: 0 !important;
  margin: 0 !important;
  padding: 0 !important;
  overflow: hidden !important;
  pointer-events: none !important;
}

/* Sign-in / Account Chooser Dialog Cards */
.gem-auth-hero {
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  gap: 8px;
  padding: 4px 8px 12px;
}
.gem-auth-hero-ico {
  width: 48px;
  height: 48px;
  border-radius: 14px;
  object-fit: cover;
  border: 1px solid rgba(138, 180, 248, 0.35);
  box-shadow: 0 6px 20px rgba(66, 133, 244, 0.25);
}
.gem-auth-title {
  font-size: 1.15rem;
  font-weight: 600;
  color: #F1F5F9;
  margin: 0;
}
.gem-auth-sub {
  font-size: 0.84rem;
  color: #9AA0A6;
  margin: 0;
  line-height: 1.45;
}
.gem-acc-card {
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  gap: 6px;
  padding: 8px 10px 14px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.08);
  margin-bottom: 10px;
}
.gem-acc-circle {
  width: 60px;
  height: 60px;
  border-radius: 50%;
  display: grid;
  place-items: center;
  font-size: 1.45rem;
  font-weight: 700;
  color: #FFFFFF;
  border: 2px solid rgba(255, 255, 255, 0.18);
  box-shadow: 0 6px 20px rgba(0, 0, 0, 0.35);
  margin: 4px 0;
}
.gem-acc-email {
  font-size: 0.84rem;
  color: #CBD5E1;
  font-weight: 500;
}
.gem-acc-greet {
  font-size: 1.12rem;
  font-weight: 600;
  color: #F8FAFC;
}
.gem-acc-sync-badge {
  font-size: 0.75rem;
  color: #A7F3D0;
  background: rgba(16, 185, 129, 0.14);
  border: 1px solid rgba(52, 211, 153, 0.3);
  border-radius: 9999px;
  padding: 3px 10px;
}

/* ── GEMINI LANDING GREETING ── */
.gem-hero-wrap {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  text-align: left;
  padding: 0 4px 18px;
}
.gem-hello-row {
  display: inline-flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 6px;
}
.gem-sparkle-badge {
  width: 40px;
  height: 40px;
  padding: 3px;
  border-radius: 12px;
  background: rgba(66, 133, 244, 0.12);
  border: 1px solid rgba(138, 180, 248, 0.28);
  box-shadow: 0 4px 14px rgba(66, 133, 244, 0.18);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  overflow: hidden;
}
.gem-hero-icon-img {
  width: 100%;
  height: 100%;
  border-radius: 9px;
  object-fit: cover;
  display: block;
}
.gem-hello-kicker {
  font-size: 1.05rem;
  font-weight: 500;
  background: var(--gem-gradient);
  -webkit-background-clip: text;
  -webkit-text-fill-color: transparent;
  background-clip: text;
  letter-spacing: -0.01em;
}
.gem-headline {
  font-size: clamp(1.75rem, 3.6vw, 2.55rem);
  font-weight: 600;
  color: #E3E3E3;
  letter-spacing: -0.03em;
  line-height: 1.18;
  margin: 4px 0 8px;
}
.gem-headline-accent {
  background: var(--gem-gradient);
  -webkit-background-clip: text;
  -webkit-text-fill-color: transparent;
  background-clip: text;
}
.gem-subcopy {
  font-size: 0.94rem;
  color: var(--gem-text-muted);
  margin: 0;
  line-height: 1.5;
}

/* ── SUGGESTION CARDS (Native buttons styled like Gemini starter cards) ── */
[class*="st-key-sug_card_"] > button {
  background-color: var(--gem-surface) !important;
  border: 1px solid rgba(255, 255, 255, 0.08) !important;
  border-radius: 16px !important;
  padding: 0.9rem 1rem !important;
  min-height: 70px !important;
  justify-content: flex-start !important;
  text-align: left !important;
  color: var(--gem-text) !important;
  font-size: 0.87rem !important;
  font-weight: 450 !important;
  line-height: 1.4 !important;
  transition: transform 160ms ease, background-color 160ms ease, border-color 160ms ease !important;
}
[class*="st-key-sug_card_"] > button:hover {
  background-color: var(--gem-surface-hover) !important;
  border-color: var(--gem-border-hover) !important;
  transform: translateY(-2px) !important;
}
.st-key-shuffle_suggestions > button {
  background: transparent !important;
  border: 1px solid rgba(255, 255, 255, 0.08) !important;
  border-radius: 9999px !important;
  color: var(--gem-text-muted) !important;
  font-size: 0.78rem !important;
  padding: 0.3rem 0.85rem !important;
}
.st-key-shuffle_suggestions > button:hover {
  background: var(--gem-surface) !important;
  color: var(--gem-text) !important;
  border-color: var(--gem-border-hover) !important;
}

/* ── CHAT MESSAGES (Clean Gemini Conversation Layout) ── */
[data-testid="stChatMessage"] {
  background: transparent !important;
  border: none !important;
  padding: 0.9rem 0.5rem !important;
  gap: 0.9rem !important;
}
[data-testid="stChatMessage"]:has([aria-label="Chat message from user"]) {
  background: var(--gem-surface) !important;
  border: 1px solid rgba(255, 255, 255, 0.07) !important;
  border-radius: 18px !important;
  padding: 0.95rem 1.2rem !important;
  margin: 0.4rem 0 0.85rem !important;
}
[data-testid="stChatMessage"] p,
[data-testid="stChatMessage"] li,
[data-testid="stChatMessage"] td {
  font-size: 0.95rem !important;
  line-height: 1.75 !important;
  color: var(--gem-text) !important;
}
[data-testid="stChatMessage"] pre {
  background: #1A1B1E !important;
  border: 1px solid #2E3033 !important;
  border-radius: 12px !important;
}

/* Keep KaTeX parse errors subtle if an unsupported macro ever occurs */
[data-testid="stChatMessage"] .katex-error {
  color: #FCA5A5 !important;
  font-family: 'JetBrains Mono', monospace !important;
  font-size: 0.88em !important;
}
/* Action pills under assistant message */
[class*="st-key-act_"] > button {
  background: transparent !important;
  border: 1px solid rgba(255, 255, 255, 0.09) !important;
  border-radius: 9999px !important;
  color: var(--gem-text-muted) !important;
  font-size: 0.76rem !important;
  padding: 0.25rem 0.75rem !important;
}
[class*="st-key-act_"] > button:hover {
  background: var(--gem-surface) !important;
  color: var(--gem-blue) !important;
  border-color: var(--gem-border-hover) !important;
}

/* ── COMPOSER / CHAT INPUT (Gemini Rounded Pill Box) ── */
[data-testid="stBottom"],
[data-testid="stBottom"] > div,
[data-testid="stBottomBlockContainer"] {
  background: linear-gradient(to top, var(--gem-bg) 75%, transparent) !important;
}
[data-testid="stChatInput"] {
  background-color: var(--gem-surface) !important;
  border: 1px solid var(--gem-border) !important;
  border-radius: 24px !important;
  box-shadow: 0 8px 30px rgba(0, 0, 0, 0.35) !important;
  transition: border-color 200ms ease, box-shadow 200ms ease !important;
}
[data-testid="stChatInput"]:focus-within {
  border-color: rgba(138, 180, 248, 0.6) !important;
  box-shadow: 0 0 0 2px rgba(66, 133, 244, 0.2), 0 8px 30px rgba(0, 0, 0, 0.45) !important;
}
[data-testid="stChatInput"] textarea {
  color: var(--gem-text) !important;
  font-size: 0.94rem !important;
}
[data-testid="stChatInput"] textarea::placeholder {
  color: var(--gem-text-dim) !important;
}
.gem-disclaimer {
  text-align: center;
  font-size: 0.71rem;
  color: var(--gem-text-dim);
  margin-top: 6px;
}

/* ── GEMINI THINKING ARTWORK (Replaces Robot & Generic Spinner) ── */
.gem-thinking-card {
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 14px 18px;
  background: rgba(30, 31, 32, 0.65);
  border: 1px solid rgba(138, 180, 248, 0.16);
  border-radius: 18px;
  box-shadow: 0 8px 28px rgba(0, 0, 0, 0.25);
}
.gem-thinking-header {
  display: flex;
  align-items: center;
  gap: 12px;
}
.gem-orbital {
  position: relative;
  width: 38px;
  height: 38px;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.gem-orbital-halo {
  position: absolute;
  inset: 0;
  border-radius: 50%;
  background: conic-gradient(from 0deg, #4285F4, #9B72CB, #D96570, #38BDF8, #4285F4);
  opacity: 0.34;
  filter: blur(6px);
  animation: gemSpin 2.6s linear infinite;
}
.gem-orbital-star {
  position: relative;
  width: 30px;
  height: 30px;
  border-radius: 8px;
  object-fit: cover;
  display: block;
  animation: gemPulseSpin 2.2s ease-in-out infinite;
}
.gem-thinking-label {
  font-size: 0.88rem;
  font-weight: 500;
  background: linear-gradient(90deg, #9AA0A6 0%, #E3E3E3 40%, #8AB4F8 55%, #C58AF9 70%, #9AA0A6 100%);
  background-size: 220% auto;
  -webkit-background-clip: text;
  -webkit-text-fill-color: transparent;
  background-clip: text;
  animation: gemTextShimmer 1.8s linear infinite;
}
.gem-shimmer-lines {
  display: flex;
  flex-direction: column;
  gap: 9px;
}
.gem-shimmer-bar {
  height: 11px;
  border-radius: 9999px;
  background: linear-gradient(
    90deg,
    #1E1F20 0%,
    #2A2F3D 30%,
    rgba(66, 133, 244, 0.28) 48%,
    rgba(155, 114, 203, 0.26) 56%,
    #2A2F3D 70%,
    #1E1F20 100%
  );
  background-size: 240% 100%;
  animation: gemBarWave 1.6s ease-in-out infinite;
}
.gem-shimmer-bar.w1 { width: 92%; }
.gem-shimmer-bar.w2 { width: 76%; animation-delay: 0.14s; }
.gem-shimmer-bar.w3 { width: 52%; animation-delay: 0.28s; }

@keyframes gemSpin {
  from { transform: rotate(0deg); }
  to   { transform: rotate(360deg); }
}
@keyframes gemPulseSpin {
  0%, 100% { transform: scale(0.92) rotate(0deg); opacity: 0.88; }
  50%      { transform: scale(1.12) rotate(45deg); opacity: 1; }
}
@keyframes gemTextShimmer {
  0%   { background-position: 200% center; }
  100% { background-position: -20% center; }
}
@keyframes gemBarWave {
  0%   { background-position: 200% 0; }
  100% { background-position: -40% 0; }
}

@media (prefers-reduced-motion: reduce) {
  .gem-orbital-halo, .gem-orbital-star, .gem-thinking-label, .gem-shimmer-bar {
    animation: none !important;
  }
}
</style>
""")


# ══════════════════════════════════════════════════════════════════════════════
# SYSTEM INSTRUCTION & SUGGESTIONS
# ══════════════════════════════════════════════════════════════════════════════
def build_system_instruction(
    level: str = "Undergraduate",
    style: str = "Step-by-step",
    subject_focus: str = "All STEM",
) -> str:
    level_prompt = {
        "High School": (
            "Target explanations for a high school student. Use intuitive analogies, "
            "clear step-by-step algebra, and easy-to-follow explanations."
        ),
        "Undergraduate": (
            "Target explanations for a university undergraduate. Maintain mathematical rigor, "
            "formal derivations, standard scientific notation, and college-level depth."
        ),
        "Research": (
            "Target explanations for an advanced / research level. Provide rigorous mathematical proofs, "
            "theoretical depth, and literature-grade scientific precision."
        ),
    }.get(level, "Target explanations for university undergraduate level.")

    style_prompt = {
        "Step-by-step": "Break down every problem step-by-step with complete formulas and logical progression.",
        "Socratic Hints": (
            "Act as a Socratic tutor: do NOT give the entire answer immediately. Provide the first crucial "
            "step or hint, point out key principles, and ask a guiding question to help the student solve it."
        ),
        "Concise": "Provide a direct, high-density solution or conceptual summary without unnecessary fluff.",
    }.get(style, "Break down every problem step-by-step.")

    focus_line = "" if subject_focus == "All STEM" else f"\nSubject Specialty Gem: {subject_focus}. Emphasize domain-accurate conventions and intuition."

    return f"""You are an expert AI STEM tutor.
Academic Level: {level}. {level_prompt}
Teaching Style: {style}. {style_prompt}{focus_line}
Guidelines:
- Always format mathematical, physics, and chemical equations with LaTeX ($inline$ or $$display$$).
- For multi-line or standalone display equations, ALWAYS put $$ on its own empty line before and after the equation (never write text on the same line as the opening or closing $$ fence).
- Escape literal currency dollar signs as \\$ so they are never treated as math delimiters.
- Always use syntax-highlighted code blocks for programming problems and include complexity analysis when relevant.
- Structure solutions clearly with headings or numbered steps so learners can study effortlessly.
- Patiently clarify underlying concepts on follow-up questions."""


_CODE_SPLIT_RE = re.compile(r"(```[\s\S]*?```|`[^`\n]+`)")


def _normalize_math_segment(segment: str, *, is_streaming: bool = False) -> str:
    """Fix remark-math / KaTeX block-math fence pitfalls in non-code markdown."""
    # Convert LaTeX \[...\] and \(...\) delimiters to $$...$$ and $...$
    segment = re.sub(
        r"\\\[([\s\S]*?)\\\]",
        lambda m: f"\n\n$$\n{m.group(1).strip()}\n$$\n\n",
        segment,
    )
    segment = re.sub(
        r"\\\((.+?)\\\)",
        lambda m: f"${m.group(1).strip()}$",
        segment,
    )

    # Scan sequentially for unescaped $$ pairs
    out: list[str] = []
    pos = 0
    n = len(segment)

    def _find_dd(start: int) -> int:
        idx = start
        while idx < n - 1:
            idx = segment.find("$$", idx)
            if idx == -1:
                return -1
            # Count preceding backslashes to ensure $$ is not escaped
            bs = 0
            k = idx - 1
            while k >= 0 and segment[k] == "\\":
                bs += 1
                k -= 1
            if bs % 2 == 0:
                return idx
            idx += 2
        return -1

    while pos < n:
        open_idx = _find_dd(pos)
        if open_idx == -1:
            out.append(segment[pos:])
            break

        close_idx = _find_dd(open_idx + 2)
        if close_idx == -1:
            # Unclosed $$: during streaming render pending equation cleanly without red error;
            # on completed text, escape stray unmatched $$ so it never swallows trailing prose.
            out.append(segment[pos:open_idx])
            tail = segment[open_idx + 2 :].strip()
            if is_streaming:
                if tail:
                    out.append(f"\n\n$$\n{tail}\n$$\n\n")
            else:
                out.append(segment[open_idx:].replace("$$", r"\$\$", 1))
            break

        before = segment[pos:open_idx]
        inner = segment[open_idx + 2 : close_idx]
        # Collapse blank lines inside $$...$$ (blank lines break KaTeX flow blocks)
        cleaned_inner = re.sub(r"\n\s*\n+", "\n", inner).strip()

        # Check whether this $$...$$ should be a standalone display block
        line_start = segment.rfind("\n", pos, open_idx) + 1
        prefix_on_line = segment[line_start:open_idx].strip()
        is_multiline = "\n" in cleaned_inner or len(cleaned_inner) > 70

        if is_multiline or not prefix_on_line:
            out.append(before.rstrip())
            out.append(f"\n\n$$\n{cleaned_inner}\n$$\n\n")
            pos = close_idx + 2
            while pos < n and segment[pos] == " ":
                pos += 1
        else:
            # Short inline $$...$$ in prose: convert to single $...$ inline math so it stays inline safely
            out.append(before)
            out.append(f"${cleaned_inner}$")
            pos = close_idx + 2

    res = "".join(out)
    res = re.sub(r"\n{3,}", "\n\n", res)
    return res


def normalize_stem_markdown(text: str, *, is_streaming: bool = False) -> str:
    """Normalize LLM Markdown/LaTeX outside code blocks so Streamlit KaTeX never breaks."""
    if not text:
        return ""
    parts = _CODE_SPLIT_RE.split(text)
    normalized: list[str] = []
    for idx, part in enumerate(parts):
        if idx % 2 == 1:
            normalized.append(part)
        else:
            normalized.append(_normalize_math_segment(part, is_streaming=is_streaming))
    return "".join(normalized)


SUBJECT_GEMS = {
    "math": ("Math", ":material/functions:"),
    "physics": ("Physics", ":material/rocket_launch:"),
    "cs": ("Code", ":material/code:"),
    "chem_bio": ("Chem & Bio", ":material/science:"),
}

STEM_SUGGESTIONS = {
    "math": [
        (":material/functions: Solve x² − 5x + 6 = 0 step-by-step", "Solve step by step: x² - 5x + 6 = 0 and verify the roots"),
        (":material/functions: Integral of x · eˣ using parts", "Evaluate the integral ∫ x * e^x dx using integration by parts step by step"),
        (":material/functions: Find 2×2 matrix eigenvalues", "Explain how to find the eigenvalues and eigenvectors of a 2x2 matrix with a worked example"),
        (":material/functions: Derive Taylor series for eˣ", "Derive the Taylor series expansion for e^x centered at x = 0 step by step"),
    ],
    "physics": [
        (":material/rocket_launch: Projectile range at 45° launch", "Calculate the maximum range and time of flight for a projectile launched at 45 degrees step by step"),
        (":material/rocket_launch: Time dilation at 0.8c", "Explain Einstein's special relativity time dilation formula with a calculation at 0.8c"),
        (":material/rocket_launch: Carnot heat engine efficiency", "Derive and calculate the maximum theoretical efficiency of a Carnot heat engine"),
        (":material/rocket_launch: Schrödinger equation intuition", "Explain the physical meaning of the time-independent Schrödinger equation clearly"),
    ],
    "cs": [
        (":material/code: Binary search with Big-O proof", "Write a clean binary search in Python and explain its O(log n) time complexity"),
        (":material/code: Dijkstra's shortest path guide", "Explain Dijkstra's shortest path algorithm step by step with Python code and complexity"),
        (":material/code: Design an LRU Cache in Python", "Explain how to design an O(1) LRU Cache using a hash map and doubly linked list in Python"),
        (":material/code: DP memoization vs tabulation", "Compare dynamic programming memoization vs tabulation using a concrete Python example"),
    ],
    "chem": [
        (":material/science: Balance MnO₄⁻ + Fe²⁺ redox", "Balance this redox reaction in acidic solution step by step: MnO4- + Fe2+ -> Mn2+ + Fe3+"),
        (":material/science: Buffer pH via Henderson-Hasselbalch", "Calculate the pH of an acetate buffer solution using the Henderson-Hasselbalch equation step by step"),
        (":material/science: Compare SN1 vs SN2 mechanisms", "Compare SN1 and SN2 organic chemistry mechanisms with energy diagrams and stereochemistry"),
        (":material/science: Gibbs free energy spontaneity", "Explain how ΔG = ΔH - TΔS determines chemical reaction spontaneity with worked examples"),
    ],
    "bio": [
        (":material/biotech: How CRISPR-Cas9 edits DNA", "Explain how CRISPR-Cas9 gene editing works including guide RNA, Cas9 cleavage, and repair"),
        (":material/biotech: Michaelis-Menten enzyme kinetics", "Explain the Michaelis-Menten equation and what Km and Vmax represent in biochemistry"),
        (":material/biotech: Neuron action potential steps", "Describe how an action potential propagates along an axon with ion channel states"),
        (":material/biotech: Krebs cycle ATP breakdown", "Break down cellular respiration from glycolysis to the Krebs cycle and oxidative phosphorylation"),
    ],
}

MODEL_OPTIONS = {
    "gemini-3.5-flash": "Flash 3.5",
    "gemini-3.5-flash-lite": "Flash 3.5 Lite",
    "gemini-3.8-flash": "Flash 3.8",
    "gemini-2.5-pro": "Pro 2.5",
}


def pick_random_suggestions(focus_key: str = "all") -> list[tuple[str, str]]:
    """Pick 4 STEM starter prompts tailored to the active sidebar Gem or across all STEM."""
    if focus_key == "math":
        return random.sample(STEM_SUGGESTIONS["math"], 4)
    if focus_key == "physics":
        return random.sample(STEM_SUGGESTIONS["physics"], 4)
    if focus_key == "cs":
        return random.sample(STEM_SUGGESTIONS["cs"], 4)
    if focus_key == "chem_bio":
        return random.sample(STEM_SUGGESTIONS["chem"], 2) + random.sample(STEM_SUGGESTIONS["bio"], 2)
    cats = random.sample(list(STEM_SUGGESTIONS.keys()), 4)
    return [random.choice(STEM_SUGGESTIONS[cat]) for cat in cats]


def render_gemini_thinking_artwork(phase_text: str = "Reasoning through your STEM problem…") -> str:
    """Return HTML for the animated orbital icon + shimmer thinking card."""
    icon_markup = (
        f'<img class="gem-orbital-star" src="{_HERO_ICON_DATA_URI}" alt="" />'
        if _HERO_ICON_DATA_URI
        else '<span class="gem-orbital-star">✦</span>'
    )
    return f"""
    <div class="gem-thinking-card" role="status" aria-live="polite">
      <div class="gem-thinking-header">
        <div class="gem-orbital">
          <div class="gem-orbital-halo"></div>
          {icon_markup}
        </div>
        <span class="gem-thinking-label">{html.escape(phase_text)}</span>
      </div>
      <div class="gem-shimmer-lines">
        <div class="gem-shimmer-bar w1"></div>
        <div class="gem-shimmer-bar w2"></div>
        <div class="gem-shimmer-bar w3"></div>
      </div>
    </div>
    """


@st.dialog("STEM Formulas & Constants", width="medium")
def open_formula_dialog():
    tabs = st.tabs(["Physics", "Mathematics", "Chemistry", "Biology"])
    with tabs[0]:
        st.markdown("""
        **Fundamental Constants**
        - Speed of light: $c = 2.998 \\times 10^8\\text{ m/s}$
        - Planck's constant: $h = 6.626 \\times 10^{-34}\\text{ J}\\cdot\\text{s}$
        - Gravitational constant: $G = 6.674 \\times 10^{-11}\\text{ N}\\cdot\\text{m}^2/\\text{kg}^2$
        - Boltzmann constant: $k_B = 1.381 \\times 10^{-23}\\text{ J/K}$

        **Core Equations**
        - Newton's 2nd Law: $\\mathbf{F} = \\frac{d\\mathbf{p}}{dt} = m\\mathbf{a}$
        - Lorentz Force: $\\mathbf{F} = q(\\mathbf{E} + \\mathbf{v} \\times \\mathbf{B})$
        - Time Dilation: $\\Delta t' = \\frac{\\Delta t}{\\sqrt{1 - v^2/c^2}}$
        """)
    with tabs[1]:
        st.markdown("""
        **Calculus & Series**
        - Quadratic Formula: $x = \\frac{-b \\pm \\sqrt{b^2 - 4ac}}{2a}$
        - Product Rule: $(uv)' = u'v + uv'$
        - Integration by Parts: $\\int u\\,dv = uv - \\int v\\,du$
        - Euler's Formula: $e^{i\\theta} = \\cos\\theta + i\\sin\\theta$
        - Taylor Series: $f(x) = \\sum_{n=0}^{\\infty} \\frac{f^{(n)}(a)}{n!}(x - a)^n$
        """)
    with tabs[2]:
        st.markdown("""
        **Thermodynamics & Equilibrium**
        - Ideal Gas Law: $PV = nRT$ ($R = 8.314\\text{ J/(mol}\\cdot\\text{K)}$)
        - Gibbs Free Energy: $\\Delta G = \\Delta H - T\\Delta S = -RT \\ln K$
        - Henderson-Hasselbalch: $\\text{pH} = \\text{p}K_a + \\log\\left(\\frac{[\\text{A}^-]}{[\\text{HA}]}\\right)$
        - Nernst Equation: $E = E^\\circ - \\frac{RT}{nF}\\ln Q$
        """)
    with tabs[3]:
        st.markdown("""
        **Molecular Biology & Kinetics**
        - Central Dogma: $\\text{DNA} \\xrightarrow{\\text{Transcription}} \\text{mRNA} \\xrightarrow{\\text{Translation}} \\text{Protein}$
        - Michaelis-Menten: $v_0 = \\frac{V_{\\max}[S]}{K_m + [S]}$
        - Hardy-Weinberg: $p^2 + 2pq + q^2 = 1$
        """)


# ══════════════════════════════════════════════════════════════════════════════
# SESSION STATE & PERSISTENT MEMORY / SIGN-IN HELPERS
# ══════════════════════════════════════════════════════════════════════════════
if "session_boot_id" not in st.session_state:
    st.session_state.session_boot_id = str(uuid.uuid4())[:12]
if "memory_hydrated" not in st.session_state:
    st.session_state.memory_hydrated = False
if "storage_sync_version" not in st.session_state:
    st.session_state.storage_sync_version = 0
if "active_user" not in st.session_state:
    st.session_state.active_user = None
if "saved_accounts" not in st.session_state:
    st.session_state.saved_accounts = []
if "pending_switch_key" not in st.session_state:
    st.session_state.pending_switch_key = None
if "pending_switch_nonce" not in st.session_state:
    st.session_state.pending_switch_nonce = None
if "skip_workspace_write" not in st.session_state:
    st.session_state.skip_workspace_write = False
if "pending_guest_import" not in st.session_state:
    st.session_state.pending_guest_import = None
if "last_bridge_nonce" not in st.session_state:
    st.session_state.last_bridge_nonce = None
if "messages" not in st.session_state:
    st.session_state.messages = []
if "active_model" not in st.session_state:
    st.session_state.active_model = "gemini-3.5-flash"
if "tutor_level" not in st.session_state:
    st.session_state.tutor_level = "Undergraduate"
if "tutor_style" not in st.session_state:
    st.session_state.tutor_style = "Step-by-step"
if "subject_focus" not in st.session_state:
    st.session_state.subject_focus = "all"
if "suggestions" not in st.session_state or not st.session_state.suggestions:
    st.session_state.suggestions = pick_random_suggestions(st.session_state.subject_focus)
if "conversations" not in st.session_state:
    st.session_state.conversations = []
if "current_conv_id" not in st.session_state:
    st.session_state.current_conv_id = None
if "pending_prompt" not in st.session_state:
    st.session_state.pending_prompt = None
if "pending_image_bytes" not in st.session_state:
    st.session_state.pending_image_bytes = None
if "last_sb_nonce" not in st.session_state:
    st.session_state.last_sb_nonce = None


def _current_user_key() -> str:
    usr = st.session_state.get("active_user")
    return (usr or {}).get("user_key") or "guest"


def _build_workspace_payload() -> dict:
    return {
        "conversations": chat_memory.serialize_conversations(st.session_state.conversations),
        "currentConvId": st.session_state.current_conv_id,
        "tutorLevel": st.session_state.tutor_level,
        "tutorStyle": st.session_state.tutor_style,
        "subjectFocus": st.session_state.subject_focus,
        "activeModel": st.session_state.active_model,
        "updatedAt": time.time(),
    }


def _persist_memory(bump_sync: bool = True, *, mark_hydrated: bool = False) -> None:
    """Persist conversations & preferences to SQLite and schedule browser localStorage sync."""
    payload = _build_workspace_payload()
    chat_memory.save_workspace(_current_user_key(), payload)
    if mark_hydrated:
        st.session_state.memory_hydrated = True
    if bump_sync and st.session_state.memory_hydrated and not st.session_state.skip_workspace_write:
        st.session_state.storage_sync_version += 1


def _apply_workspace_to_session(ws: dict) -> None:
    convs = chat_memory.deserialize_conversations(ws.get("conversations") or [])
    st.session_state.conversations = convs

    lvl = ws.get("tutorLevel")
    if lvl in ("High School", "Undergraduate", "Research"):
        st.session_state.tutor_level = lvl
    sty = ws.get("tutorStyle")
    if sty in ("Step-by-step", "Socratic Hints", "Concise"):
        st.session_state.tutor_style = sty
    focus = ws.get("subjectFocus")
    if focus in ("all", *SUBJECT_GEMS.keys()):
        st.session_state.subject_focus = focus
    mdl = ws.get("activeModel")
    if mdl in MODEL_OPTIONS:
        st.session_state.active_model = mdl

    cur_id = ws.get("currentConvId")
    loaded_msgs: list[dict] = []
    matched_id = None
    if cur_id:
        for c in convs:
            if c["id"] == cur_id:
                loaded_msgs = list(c["messages"])
                matched_id = cur_id
                break
    st.session_state.current_conv_id = matched_id
    st.session_state.messages = loaded_msgs
    st.session_state.suggestions = pick_random_suggestions(st.session_state.subject_focus)


def _upsert_saved_account(user_obj: dict) -> None:
    if not user_obj or not user_obj.get("user_key"):
        return
    chat_memory.upsert_account_record(user_obj)
    ukey = user_obj["user_key"]
    filtered = [a for a in st.session_state.saved_accounts if a.get("user_key") != ukey]
    st.session_state.saved_accounts = [dict(user_obj), *filtered][:6]


def _activate_signed_in_user(user_obj: dict, *, keep_guest_chats: bool = False) -> None:
    """Switch active workspace into user_obj and pull any device-cached chats for it."""
    if _current_user_key() == "guest":
        save_current_conversation(persist=False)
        chat_memory.save_workspace("guest", _build_workspace_payload())

    guest_snapshot = None
    if keep_guest_chats and st.session_state.conversations:
        guest_snapshot = (
            chat_memory.serialize_conversations(st.session_state.conversations),
            st.session_state.current_conv_id,
        )

    _upsert_saved_account(user_obj)
    st.session_state.active_user = dict(user_obj)
    st.session_state.memory_hydrated = True
    st.session_state.pending_guest_import = guest_snapshot
    st.session_state.pending_switch_key = user_obj["user_key"]
    st.session_state.pending_switch_nonce = str(uuid.uuid4())[:10]
    st.session_state.skip_workspace_write = True
    st.rerun()


def _sign_out_to_guest() -> None:
    save_current_conversation(persist=False)
    chat_memory.save_workspace(_current_user_key(), _build_workspace_payload())
    st.session_state.active_user = None
    st.session_state.memory_hydrated = True
    st.session_state.pending_guest_import = None
    st.session_state.pending_switch_key = "guest"
    st.session_state.pending_switch_nonce = str(uuid.uuid4())[:10]
    st.session_state.skip_workspace_write = True
    st.rerun()


def _handle_memory_event(evt: dict) -> None:
    etype = evt.get("type")
    if etype == "hydrate" and not st.session_state.memory_hydrated:
        auth = evt.get("auth") or {}
        for acc in auth.get("savedAccounts") or []:
            if isinstance(acc, dict) and acc.get("email"):
                _upsert_saved_account(acc)

        active_usr = auth.get("activeUser")
        if isinstance(active_usr, dict) and active_usr.get("user_key") and active_usr.get("email"):
            _upsert_saved_account(active_usr)
            st.session_state.active_user = active_usr
        else:
            st.session_state.active_user = None

        ukey = _current_user_key()
        server_ws = chat_memory.load_workspace(ukey)
        client_ws = evt.get("store")
        merged = chat_memory.merge_workspaces(server_ws, client_ws)

        # Preserve any messages added before hydration finished (e.g. fast clicks)
        if st.session_state.conversations:
            local_convs = chat_memory.serialize_conversations(st.session_state.conversations)
            merged["conversations"] = chat_memory.merge_conversation_lists(
                local_convs,
                merged.get("conversations") or [],
            )

        _apply_workspace_to_session(merged)
        st.session_state.memory_hydrated = True
        st.session_state.skip_workspace_write = False
        _persist_memory(bump_sync=True)
        st.rerun()

    elif etype == "account_store" and st.session_state.pending_switch_nonce:
        ukey = _current_user_key()
        if evt.get("userKey") != ukey:
            return
        server_ws = chat_memory.load_workspace(ukey)
        client_ws = evt.get("store")
        merged = chat_memory.merge_workspaces(server_ws, client_ws)

        pending_import = st.session_state.pending_guest_import
        if pending_import:
            guest_convs, guest_active_id = pending_import
            merged["conversations"] = chat_memory.merge_conversation_lists(
                guest_convs,
                merged.get("conversations") or [],
            )
            if guest_active_id:
                merged["currentConvId"] = guest_active_id
            st.session_state.pending_guest_import = None

        _apply_workspace_to_session(merged)
        st.session_state.pending_switch_key = None
        st.session_state.pending_switch_nonce = None
        st.session_state.skip_workspace_write = False
        _persist_memory(bump_sync=True)
        st.rerun()


def save_current_conversation(*, persist: bool = True):
    """Persist current message thread in session and long-term conversation memory."""
    if not st.session_state.messages:
        if persist:
            _persist_memory(bump_sync=True)
        return
    title = "New STEM chat"
    for m in st.session_state.messages:
        if m["role"] == "user" and m.get("content"):
            txt = m["content"].strip().replace("\n", " ")
            title = txt[:36] + ("…" if len(txt) > 36 else "")
            break

    conv_id = st.session_state.current_conv_id
    updated_existing = False
    if conv_id:
        for c in st.session_state.conversations:
            if c["id"] == conv_id:
                c["messages"] = list(st.session_state.messages)
                c["title"] = title
                c["updated"] = time.time()
                updated_existing = True
                break

    if not updated_existing:
        new_id = str(uuid.uuid4())[:8]
        st.session_state.conversations.insert(
            0,
            {
                "id": new_id,
                "title": title,
                "messages": list(st.session_state.messages),
                "pinned": False,
                "updated": time.time(),
            },
        )
        st.session_state.current_conv_id = new_id

    if persist:
        _persist_memory(bump_sync=True, mark_hydrated=True)


def toggle_pin_conversation(conv_id: str):
    for c in st.session_state.conversations:
        if c["id"] == conv_id:
            c["pinned"] = not bool(c.get("pinned", False))
            c["updated"] = time.time()
            _persist_memory(bump_sync=True, mark_hydrated=True)
            return


def load_conversation(conv_id: str):
    for c in st.session_state.conversations:
        if c["id"] == conv_id:
            st.session_state.messages = list(c["messages"])
            st.session_state.current_conv_id = conv_id
            _persist_memory(bump_sync=True, mark_hydrated=True)
            return


def delete_conversation(conv_id: str):
    st.session_state.conversations = [
        c for c in st.session_state.conversations if c["id"] != conv_id
    ]
    if st.session_state.current_conv_id == conv_id:
        st.session_state.messages = []
        st.session_state.current_conv_id = None
        st.session_state.suggestions = pick_random_suggestions(st.session_state.subject_focus)
    _persist_memory(bump_sync=True, mark_hydrated=True)


def export_markdown_notes() -> str:
    lines = [
        "# STEM Tutor AI — Study Notes\n",
        f"- **Date**: {time.strftime('%Y-%m-%d %H:%M')}",
        f"- **Level**: {st.session_state.tutor_level}",
        f"- **Style**: {st.session_state.tutor_style}\n",
        "---\n",
    ]
    for msg in st.session_state.messages:
        who = "Student" if msg["role"] == "user" else "STEM Tutor"
        lines.append(f"## {who}\n\n{msg['content']}\n\n---\n")
    return "\n".join(lines)


@st.dialog("Sign in to STEM Tutor", width="small")
def open_auth_dialog():
    icon_tag = (
        f'<img class="gem-auth-hero-ico" src="{_HERO_ICON_DATA_URI}" alt="STEM Tutor" />'
        if _HERO_ICON_DATA_URI
        else ""
    )
    st.html(f"""
    <div class="gem-auth-hero">
      {icon_tag}
      <p class="gem-auth-title">Sign in to sync your chats</p>
      <p class="gem-auth-sub">Save your STEM conversations, pins, and study settings across PWA restarts.</p>
    </div>
    """)

    keep_guest = False
    if st.session_state.conversations or st.session_state.messages:
        keep_guest = st.checkbox(
            "Save current guest conversation into my signed-in account",
            value=True,
            key="auth_keep_guest_chats",
        )

    saved_list = st.session_state.saved_accounts
    if saved_list:
        st.caption("Choose an account on this device")
        for idx, acc in enumerate(saved_list):
            label = f"{acc.get('initial', 'S')}  ·  {acc.get('name', 'Explorer')} ({acc.get('email', '')})"
            if st.button(label, key=f"acc_choose_{idx}", width="stretch"):
                _activate_signed_in_user(acc, keep_guest_chats=keep_guest)

    tab_in, tab_new = st.tabs(["Sign in", "Create account"])
    with tab_in:
        with st.form("stem_signin_form", clear_on_submit=False):
            email_in = st.text_input("Email", placeholder="student@gmail.com")
            pw_in = st.text_input("Password", type="password", placeholder="Enter password")
            submit_in = st.form_submit_button("Sign in", width="stretch", type="primary")
        if submit_in:
            ok, msg, usr = chat_memory.authenticate_user(
                email_in, pw_in, st.session_state.saved_accounts
            )
            if ok and usr:
                _activate_signed_in_user(usr, keep_guest_chats=keep_guest)
            else:
                st.error(msg)

    with tab_new:
        with st.form("stem_register_form", clear_on_submit=False):
            name_new = st.text_input("Full name", placeholder="Deena")
            email_new = st.text_input("Email", placeholder="student@gmail.com")
            pw_new = st.text_input("Create password", type="password", placeholder="Minimum 4 characters")
            submit_new = st.form_submit_button("Create account & sign in", width="stretch", type="primary")
        if submit_new:
            ok, msg, usr = chat_memory.register_user(name_new, email_new, pw_new)
            if ok and usr:
                _activate_signed_in_user(usr, keep_guest_chats=keep_guest)
            else:
                st.error(msg)


@st.dialog("Account & Workspace", width="small")
def open_account_dialog():
    usr = st.session_state.get("active_user")
    if not usr:
        st.info("Sign in to save your chat history across sessions.")
        if st.button("Open Sign in", width="stretch", type="primary"):
            st.session_state.open_auth_requested = True
            st.rerun()
        return

    email_esc = html.escape(usr.get("email", ""))
    first_esc = html.escape(usr.get("first_name", "Explorer"))
    initial_esc = html.escape(usr.get("initial", "S"))
    color = usr.get("avatar_color", "#4285F4")
    saved_cnt = len(st.session_state.conversations)

    st.html(f"""
    <div class="gem-acc-card">
      <div class="gem-acc-email">{email_esc}</div>
      <div class="gem-acc-circle" style="background:{color};">{initial_esc}</div>
      <div class="gem-acc-greet">Hi, {first_esc}!</div>
      <span class="gem-acc-sync-badge">{saved_cnt} saved chats &middot; Memory active</span>
    </div>
    """)

    other_accounts = [
        a for a in st.session_state.saved_accounts if a.get("user_key") != usr.get("user_key")
    ]
    if other_accounts:
        st.caption("Switch account")
        for idx, acc in enumerate(other_accounts):
            label = f"{acc.get('initial', 'S')}  ·  {acc.get('name', '')} ({acc.get('email', '')})"
            if st.button(label, key=f"acc_switch_{idx}", width="stretch"):
                _activate_signed_in_user(acc, keep_guest_chats=False)

    col_add, col_out = st.columns(2, gap="small")
    with col_add:
        if st.button("Add account", icon=":material/person_add:", width="stretch"):
            st.session_state.open_auth_requested = True
            st.rerun()
    with col_out:
        if st.button("Sign out", icon=":material/logout:", width="stretch"):
            _sign_out_to_guest()


# Mount persistent localStorage memory bridge (zero-footprint CCv2 component)
_auth_bridge_payload = {
    "activeUser": st.session_state.active_user,
    "savedAccounts": st.session_state.saved_accounts,
}
_bridge_res = render_memory_bridge(
    {
        "bootId": st.session_state.session_boot_id,
        "hydrated": st.session_state.memory_hydrated,
        "syncVersion": st.session_state.storage_sync_version,
        "userKey": _current_user_key(),
        "authPayload": _auth_bridge_payload,
        "workspacePayload": _build_workspace_payload(),
        "switchTargetKey": st.session_state.pending_switch_key,
        "switchNonce": st.session_state.pending_switch_nonce,
        "skipWorkspaceWrite": st.session_state.skip_workspace_write,
    }
)
if _bridge_res and getattr(_bridge_res, "event", None):
    _evt = _bridge_res.event
    _evt_nonce = _evt.get("nonce")
    if _evt_nonce and _evt_nonce != st.session_state.last_bridge_nonce:
        st.session_state.last_bridge_nonce = _evt_nonce
        _handle_memory_event(_evt)

if st.session_state.pop("open_auth_requested", False):
    open_auth_dialog()


# ══════════════════════════════════════════════════════════════════════════════
# SIDEBAR — Glassmorphic 21st.dev + UI/UX Pro Max CCv2 Component
# ══════════════════════════════════════════════════════════════════════════════
def handle_sidebar_action(act: dict) -> None:
    """Apply a validated sidebar trigger event to session state."""
    atype = act.get("type")
    payload = act.get("payload")
    if atype == "new_chat":
        save_current_conversation(persist=False)
        st.session_state.messages = []
        st.session_state.current_conv_id = None
        st.session_state.suggestions = pick_random_suggestions(st.session_state.subject_focus)
        _persist_memory(bump_sync=True, mark_hydrated=True)
        st.rerun()
    elif atype == "toggle_gem" and payload in SUBJECT_GEMS:
        st.session_state.subject_focus = "all" if st.session_state.subject_focus == payload else payload
        st.session_state.suggestions = pick_random_suggestions(st.session_state.subject_focus)
        _persist_memory(bump_sync=True, mark_hydrated=True)
        st.rerun()
    elif atype == "select_conv" and isinstance(payload, str):
        save_current_conversation(persist=False)
        load_conversation(payload)
        st.rerun()
    elif atype == "delete_conv" and isinstance(payload, str):
        delete_conversation(payload)
        st.rerun()
    elif atype == "pin_conv" and isinstance(payload, str):
        toggle_pin_conversation(payload)
        st.rerun()
    elif atype == "set_level" and payload in ("High School", "Undergraduate", "Research"):
        st.session_state.tutor_level = payload
        _persist_memory(bump_sync=True, mark_hydrated=True)
        st.rerun()
    elif atype == "set_style" and payload in ("Step-by-step", "Socratic Hints", "Concise"):
        st.session_state.tutor_style = payload
        _persist_memory(bump_sync=True, mark_hydrated=True)
        st.rerun()
    elif atype == "set_model" and payload in MODEL_OPTIONS:
        st.session_state.active_model = payload
        _persist_memory(bump_sync=True, mark_hydrated=True)
        st.rerun()
    elif atype == "open_formulas":
        open_formula_dialog()
    elif atype == "open_account":
        if st.session_state.get("active_user"):
            open_account_dialog()
        else:
            open_auth_dialog()


_active_usr = st.session_state.get("active_user")
_sb_account = (
    {
        "signedIn": True,
        "name": _active_usr.get("name", "Explorer"),
        "email": _active_usr.get("email", ""),
        "initial": _active_usr.get("initial", "S"),
        "avatarColor": _active_usr.get("avatar_color", "#4285F4"),
        "savedCount": len(st.session_state.conversations),
    }
    if _active_usr
    else {
        "signedIn": False,
        "name": "Student Workspace",
        "email": "Sign in to sync memory",
        "initial": "S",
        "avatarColor": "",
        "savedCount": len(st.session_state.conversations),
    }
)

sidebar_payload = {
    "subjectFocus": st.session_state.subject_focus,
    "currentConvId": st.session_state.current_conv_id,
    "tutorLevel": st.session_state.tutor_level,
    "tutorStyle": st.session_state.tutor_style,
    "activeModel": st.session_state.active_model,
    "hasMessages": bool(st.session_state.messages),
    "exportMarkdown": export_markdown_notes() if st.session_state.messages else "",
    "exportFilename": f"STEM_Notes_{time.strftime('%Y%m%d_%H%M')}.md",
    "brandIconUrl": _HERO_ICON_DATA_URI,
    "account": _sb_account,
    "gems": [{"key": k, "label": lbl} for k, (lbl, _) in SUBJECT_GEMS.items()],
    "conversations": [
        {"id": c["id"], "title": c["title"], "pinned": bool(c.get("pinned", False))}
        for c in st.session_state.conversations[:30]
    ],
    "levels": [
        {"value": "High School", "short": "High Sch."},
        {"value": "Undergraduate", "short": "Undergrad"},
        {"value": "Research", "short": "Research"},
    ],
    "styles": [
        {"value": "Step-by-step", "short": "Steps"},
        {"value": "Socratic Hints", "short": "Socratic"},
        {"value": "Concise", "short": "Concise"},
    ],
    "models": [
        {"id": "gemini-3.5-flash", "label": "Flash 3.5", "short": "3.5 Flash", "workspace": "Gemini 3.5 Flash"},
        {"id": "gemini-3.5-flash-lite", "label": "Flash 3.5 Lite", "short": "3.5 Lite", "workspace": "Gemini 3.5 Lite"},
        {"id": "gemini-3.8-flash", "label": "Flash 3.8", "short": "3.8 Flash", "workspace": "Gemini 3.8 Flash"},
        {"id": "gemini-2.5-pro", "label": "Pro 2.5", "short": "2.5 Pro", "workspace": "Gemini 2.5 Pro"},
    ],
}

with st.sidebar:
    sb_res = render_sidebar(sidebar_payload)

if sb_res and getattr(sb_res, "action", None):
    act = sb_res.action
    nonce = act.get("nonce")
    if nonce and nonce != st.session_state.last_sb_nonce:
        st.session_state.last_sb_nonce = nonce
        handle_sidebar_action(act)


# ══════════════════════════════════════════════════════════════════════════════
# TOP STATUS HEADER + INSTALL APP PILL + GEMINI SIGN IN / PROFILE AVATAR
# ══════════════════════════════════════════════════════════════════════════════
active_model_label = MODEL_OPTIONS.get(st.session_state.active_model, st.session_state.active_model)
with st.container(horizontal=True, vertical_alignment="center", gap="small"):
    st.html(f"""
    <div class="gem-topbar">
      <div class="gem-topbar-left">
        <span class="gem-topbar-title">STEM Tutor</span>
        <span class="gem-model-pill"><span class="gem-live-dot"></span>{active_model_label}</span>
      </div>
      <span class="gem-topbar-meta">{st.session_state.tutor_level} &middot; {st.session_state.tutor_style}</span>
    </div>
    """)
    render_install_pill()
    if _active_usr:
        profile_lbl = f"{_active_usr.get('initial', 'S')} · {_active_usr.get('first_name', 'Account')}"
        if st.button(profile_lbl, key="gem_profile_btn", help=_active_usr.get("email", "Manage account")):
            open_account_dialog()
    else:
        if st.button("Sign in", key="gem_signin_btn", help="Sign in to sync your STEM chat memory"):
            open_auth_dialog()


# ══════════════════════════════════════════════════════════════════════════════
# LANDING VIEW (Zero-scroll centered canvas) OR ACTIVE CHAT
# ══════════════════════════════════════════════════════════════════════════════
if not st.session_state.messages and not st.session_state.pending_prompt:
    hello_name = html.escape(_active_usr.get("first_name", "Explorer")) if _active_usr else "Explorer"
    hero_icon_html = (
        f'<img class="gem-hero-icon-img" src="{_HERO_ICON_DATA_URI}" alt="STEM Tutor icon" />'
        if _HERO_ICON_DATA_URI
        else '<span style="font-size:1.15rem;">✦</span>'
    )
    st.html(f"""
    <div class="gemini-landing-anchor"></div>
    <div class="gem-hero-wrap">
      <div class="gem-hello-row">
        <div class="gem-sparkle-badge">
          {hero_icon_html}
        </div>
        <span class="gem-hello-kicker">Hello, {hello_name}</span>
      </div>
      <h1 class="gem-headline">
        What STEM problem shall we <span class="gem-headline-accent">solve together?</span>
      </h1>
      <p class="gem-subcopy">
        Mathematics, Physics, Computer Science, Chemistry &amp; Biology — attach a photo or ask below.
      </p>
    </div>
    """)

    # 2x2 interactive starter cards (immediately trigger chat on click)
    suggestions = st.session_state.suggestions
    row1 = st.columns(2, gap="small")
    for idx in range(2):
        label, full_prompt = suggestions[idx]
        with row1[idx]:
            if st.button(label, key=f"sug_card_{idx}", width="stretch"):
                st.session_state.pending_prompt = full_prompt
                st.rerun()

    row2 = st.columns(2, gap="small")
    for idx in range(2, 4):
        label, full_prompt = suggestions[idx]
        with row2[idx - 2]:
            if st.button(label, key=f"sug_card_{idx}", width="stretch"):
                st.session_state.pending_prompt = full_prompt
                st.rerun()

    with st.container(horizontal=True, horizontal_alignment="left"):
        if st.button("Shuffle ideas", icon=":material/refresh:", key="shuffle_suggestions"):
            st.session_state.suggestions = pick_random_suggestions(st.session_state.subject_focus)
            st.rerun()

    st.html('<div class="gem-landing-tail"></div>')

else:
    # ── Render Chat Transcript ──
    for i, msg in enumerate(st.session_state.messages):
        avatar_svg = USER_AVATAR_SVG if msg["role"] == "user" else _ASSISTANT_AVATAR
        with st.chat_message(msg["role"], avatar=avatar_svg):
            if msg.get("image_bytes"):
                st.image(msg["image_bytes"], width=260, alt="Attached STEM problem image")
            content = msg["content"]
            if msg["role"] == "assistant":
                content = normalize_stem_markdown(content)
            st.markdown(content)

        # Action shortcuts on the most recent assistant message (only when not mid-prompt)
        if (
            msg["role"] == "assistant"
            and i == len(st.session_state.messages) - 1
            and not st.session_state.pending_prompt
        ):
            with st.container(horizontal=True):
                if st.button("Explain simpler", icon=":material/school:", key=f"act_simple_{i}"):
                    st.session_state.pending_prompt = "Can you explain the intuition behind that more simply with an everyday analogy?"
                    st.rerun()
                if st.button("Practice question", icon=":material/quiz:", key=f"act_quiz_{i}"):
                    st.session_state.pending_prompt = "Give me one similar practice problem to test my understanding (don't show the answer yet)."
                    st.rerun()
                if st.button("Regenerate", icon=":material/refresh:", key=f"act_regen_{i}"):
                    # Pop last assistant reply and re-ask the preceding user prompt
                    st.session_state.messages.pop()
                    if st.session_state.messages and st.session_state.messages[-1]["role"] == "user":
                        last_user = st.session_state.messages.pop()
                        st.session_state.pending_prompt = last_user["content"]
                        st.session_state.pending_image_bytes = last_user.get("image_bytes")
                        st.rerun()


# ══════════════════════════════════════════════════════════════════════════════
# CHAT INPUT (Native Streamlit 1.65 attachment + stop mode + rounded pill bar)
# ══════════════════════════════════════════════════════════════════════════════
submission = st.chat_input(
    "Ask STEM Tutor anything, or attach a problem image…",
    accept_file=True,
    file_type=["jpg", "jpeg", "png", "webp"],
    submit_mode="stop",
    key="stem_chat_input",
)
st.html('<div class="gem-disclaimer">STEM Tutor AI can make mistakes. Double-check derivations and code.</div>')

prompt_text = None
uploaded_img_bytes = None

if submission:
    if isinstance(submission, str):
        prompt_text = submission.strip()
    else:
        prompt_text = (submission.text or "").strip()
        if submission.files:
            uploaded_img_bytes = submission.files[0].getvalue()
            if not prompt_text:
                prompt_text = "Please analyze this image and solve the STEM problem step-by-step."
elif st.session_state.pending_prompt:
    prompt_text = st.session_state.pending_prompt
    uploaded_img_bytes = st.session_state.pending_image_bytes
    st.session_state.pending_prompt = None
    st.session_state.pending_image_bytes = None


# ══════════════════════════════════════════════════════════════════════════════
# STREAMING AI RESPONSE WITH ORBITAL THINKING ARTWORK
# ══════════════════════════════════════════════════════════════════════════════
if prompt_text:
    user_msg = {"role": "user", "content": prompt_text}
    if uploaded_img_bytes:
        user_msg["image_bytes"] = uploaded_img_bytes

    with st.chat_message("user", avatar=USER_AVATAR_SVG):
        if uploaded_img_bytes:
            st.image(uploaded_img_bytes, width=260, alt="Attached STEM problem image")
        st.markdown(prompt_text)

    st.session_state.messages.append(user_msg)
    save_current_conversation()

    # Build sliding-window conversation context
    recent_messages = st.session_state.messages[-6:]
    context_lines = ["Recent conversation context:\n"]
    for msg in recent_messages[:-1]:
        speaker = "Student" if msg["role"] == "user" else "Tutor"
        context_lines.append(f"{speaker}: {msg['content']}\n")
    context_lines.append(f"Student's New Question: {prompt_text}")
    context_prompt = "\n".join(context_lines)

    contents: list = []
    if uploaded_img_bytes:
        contents.append(Image.open(io.BytesIO(uploaded_img_bytes)))
    contents.append(context_prompt)

    with st.chat_message("assistant", avatar=_ASSISTANT_AVATAR):
        thinking_slot = st.empty()
        thinking_slot.html(render_gemini_thinking_artwork("Analyzing your STEM problem…"))

        response_text = ""
        last_err = None
        active_gem_name = (
            SUBJECT_GEMS[st.session_state.subject_focus][0]
            if st.session_state.subject_focus in SUBJECT_GEMS
            else "All STEM"
        )
        active_sys_instruct = build_system_instruction(
            st.session_state.get("tutor_level", "Undergraduate"),
            st.session_state.get("tutor_style", "Step-by-step"),
            active_gem_name,
        )

        priority_models = [
            st.session_state.get("active_model", "gemini-3.5-flash"),
            "gemini-3.5-flash",
            "gemini-3.5-flash-lite",
            "gemini-3-flash-preview",
            "gemini-2.5-flash",
        ]
        seen = set()
        candidate_models = [m for m in priority_models if not (m in seen or seen.add(m))]

        stream_succeeded = False
        for m in candidate_models:
            try:
                stream_resp = client.models.generate_content_stream(
                    model=m,
                    contents=contents,
                    config=types.GenerateContentConfig(
                        system_instruction=active_sys_instruct,
                        temperature=0.2,
                    ),
                )

                iterator = iter(stream_resp)
                first_text = ""
                for first_chunk in iterator:
                    if getattr(first_chunk, "text", None):
                        first_text = first_chunk.text
                        break

                if not first_text:
                    continue

                # Replace thinking artwork with normalized live token stream
                thinking_slot.empty()
                stream_slot = st.empty()
                raw_chunks = [first_text]
                last_render = time.monotonic()
                stream_slot.markdown(normalize_stem_markdown(first_text, is_streaming=True) + " ▍")

                for chunk in iterator:
                    txt = getattr(chunk, "text", None)
                    if txt:
                        raw_chunks.append(txt)
                        now = time.monotonic()
                        if now - last_render >= 0.06:
                            stream_slot.markdown(
                                normalize_stem_markdown("".join(raw_chunks), is_streaming=True) + " ▍"
                            )
                            last_render = now

                response_text = normalize_stem_markdown("".join(raw_chunks), is_streaming=False)
                stream_slot.markdown(response_text)
                st.session_state.active_model = m
                stream_succeeded = True
                break
            except Exception as exc:
                last_err = exc
                err_str = str(exc)
                if any(term in err_str for term in ["503", "UNAVAILABLE", "429", "RESOURCE_EXHAUSTED", "demand", "overload"]):
                    time.sleep(0.25)
                continue

        if stream_succeeded and response_text:
            st.session_state.messages.append({"role": "assistant", "content": str(response_text)})
            save_current_conversation()
            st.rerun()
        else:
            thinking_slot.empty()
            if st.session_state.messages and st.session_state.messages[-1]["role"] == "user":
                st.session_state.messages.pop()
                save_current_conversation()
            st.error(
                f"The AI service is temporarily busy or could not reach the model ({last_err}). "
                "Please try sending your question again."
            )
