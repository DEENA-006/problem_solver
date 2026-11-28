"""Non-intrusive PWA Install App pill built with Streamlit Custom Components v2."""

from __future__ import annotations

import streamlit as st

_INSTALL_CSS = """
:host {
  display: inline-flex;
  align-items: center;
  font-family: var(--st-font, 'Inter', -apple-system, BlinkMacSystemFont, sans-serif);
}

.pwa-install-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 28px;
  padding: 0 11px;
  border-radius: 9999px;
  background: linear-gradient(135deg, rgba(66, 133, 244, 0.16), rgba(155, 114, 203, 0.14));
  border: 1px solid rgba(138, 180, 248, 0.34);
  color: #E8F0FE;
  font: inherit;
  font-size: 12px;
  font-weight: 550;
  cursor: pointer;
  white-space: nowrap;
  transition: transform 140ms ease, border-color 140ms ease, background 140ms ease;
}

.pwa-install-btn:hover {
  transform: translateY(-1px);
  border-color: rgba(138, 180, 248, 0.62);
  background: linear-gradient(135deg, rgba(66, 133, 244, 0.26), rgba(155, 114, 203, 0.22));
}

.pwa-install-btn[hidden] {
  display: none;
}

.pwa-install-btn:focus-visible {
  outline: 2px solid #8AB4F8;
  outline-offset: 2px;
}

@media (prefers-reduced-motion: reduce) {
  .pwa-install-btn {
    transition: none;
  }
}
"""

_INSTALL_HTML = """
<button id="pwa-install-btn" type="button" class="pwa-install-btn" hidden>
  <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
    <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>
    <polyline points="7 10 12 15 17 10"/>
    <line x1="12" y1="15" x2="12" y2="3"/>
  </svg>
  <span>Install App</span>
</button>
"""

_INSTALL_JS = """
const boundButtons = new WeakSet();

export default function (component) {
  const { parentElement } = component;
  const btn = parentElement && parentElement.querySelector("#pwa-install-btn");
  if (!btn) return;

  const updateVisibility = () => {
    const canInstall = Boolean(window.__pwaDeferredPrompt) && !window.__pwaInstalled;
    btn.hidden = !canInstall;
  };

  if (!boundButtons.has(btn)) {
    boundButtons.add(btn);
    window.addEventListener("pwa-prompt-available", updateVisibility);
    window.addEventListener("pwa-installed", updateVisibility);
  }

  btn.onclick = async () => {
    const promptEvent = window.__pwaDeferredPrompt;
    if (!promptEvent) {
      updateVisibility();
      return;
    }
    btn.disabled = true;
    try {
      await promptEvent.prompt();
      const choice = await promptEvent.userChoice;
      if (choice && choice.outcome === "accepted") {
        window.__pwaDeferredPrompt = null;
        window.__pwaInstalled = true;
      }
    } catch (_) {
    } finally {
      btn.disabled = false;
      updateVisibility();
    }
  };

  updateVisibility();
}
"""

_REGISTERED_INSTALL_BY_REGISTRY: dict[int, object] = {}


def _get_install_component():
    from streamlit.runtime import Runtime

    reg_id = id(Runtime.instance().bidi_component_registry) if Runtime.exists() else 0
    if reg_id not in _REGISTERED_INSTALL_BY_REGISTRY:
        _REGISTERED_INSTALL_BY_REGISTRY[reg_id] = st.components.v2.component(
            "stem_pwa_install_pill",
            html=_INSTALL_HTML,
            css=_INSTALL_CSS,
            js=_INSTALL_JS,
        )
    return _REGISTERED_INSTALL_BY_REGISTRY[reg_id]


def render_install_pill():
    """Render the subtle Install App button when browser install prompt is available."""
    comp = _get_install_component()
    return comp(key="stem_pwa_install_pill", width="content")
