"""Zero-height smooth auto-scroll anchor component for active STEM Tutor chat turns."""

from __future__ import annotations

import streamlit as st

_SCROLL_CSS = """
:host {
  display: block;
  width: 100%;
  height: 1px;
  overflow: hidden;
  opacity: 0;
  pointer-events: none;
  margin: 0;
  padding: 0;
}
#stem-auto-scroll-anchor {
  width: 100%;
  height: 1px;
}
"""

_SCROLL_HTML = """<div id="stem-auto-scroll-anchor" aria-hidden="true"></div>"""

_SCROLL_JS = """
const stateByRoot = new WeakMap();

function findScrollContainer(hostEl) {
  let node = hostEl ? hostEl.parentElement : null;
  while (node && node !== document.body && node !== document.documentElement) {
    try {
      const style = window.getComputedStyle(node);
      const oy = style.overflowY;
      if ((oy === "auto" || oy === "scroll" || oy === "overlay") && node.scrollHeight > node.clientHeight + 8) {
        return node;
      }
    } catch (_) {}
    node = node.parentElement;
  }
  const candidates = [
    document.querySelector('[data-testid="stMain"]'),
    document.querySelector('[data-testid="stAppViewContainer"]'),
    document.scrollingElement,
    document.documentElement,
  ];
  for (const cand of candidates) {
    if (cand && cand.scrollHeight >= cand.clientHeight) {
      return cand;
    }
  }
  return document.scrollingElement || document.documentElement;
}

export default function (component) {
  const { data, parentElement } = component;
  if (!data || !parentElement) return;

  const hostEl = parentElement.host || parentElement.querySelector("#stem-auto-scroll-anchor");
  let state = stateByRoot.get(parentElement);
  if (!state) {
    state = {
      lastNonce: -1,
      autoFollow: false,
      programmaticUntil: 0,
      resizeFollowUntil: 0,
      lastUserUpAt: 0,
      rafPending: false,
      observer: null,
      resizeObserver: null,
      boundContainer: null,
    };
    stateByRoot.set(parentElement, state);
  }

  const scrollTarget = findScrollContainer(hostEl);
  if (!scrollTarget) return;

  const getDistanceFromBottom = (el) => {
    const sh = el.scrollHeight || 0;
    const ch = el.clientHeight || window.innerHeight || 0;
    const stTop = el.scrollTop || 0;
    return Math.max(0, sh - ch - stTop);
  };

  const scrollToBottom = (behavior = "smooth") => {
    const curTarget = findScrollContainer(hostEl) || scrollTarget;
    if (!curTarget) return;
    const maxTop = Math.max(0, (curTarget.scrollHeight || 0) - (curTarget.clientHeight || 0));
    state.programmaticUntil = Date.now() + (behavior === "smooth" ? 750 : 120);
    try {
      curTarget.scrollTo({ top: maxTop, behavior });
    } catch (_) {
      curTarget.scrollTop = maxTop;
    }
  };

  if (state.boundContainer !== scrollTarget) {
    state.boundContainer = scrollTarget;
    scrollTarget.addEventListener(
      "wheel",
      (ev) => {
        if (ev.deltaY < -4) {
          state.lastUserUpAt = Date.now();
          state.autoFollow = false;
        }
      },
      { passive: true }
    );
    scrollTarget.addEventListener(
      "touchmove",
      () => {
        if (Date.now() > state.programmaticUntil && getDistanceFromBottom(scrollTarget) > 130) {
          state.lastUserUpAt = Date.now();
          state.autoFollow = false;
        }
      },
      { passive: true }
    );
    scrollTarget.addEventListener(
      "scroll",
      () => {
        if (Date.now() <= state.programmaticUntil) return;
        const dist = getDistanceFromBottom(scrollTarget);
        if (dist > 140) {
          state.autoFollow = false;
        } else if (dist <= 40 && Date.now() - state.lastUserUpAt > 350) {
          if (state.isGenerating) {
            state.autoFollow = true;
          }
        }
      },
      { passive: true }
    );
  }

  state.isGenerating = Boolean(data.isGenerating);
  const incomingNonce = Number(data.scrollNonce || 0);
  const nonceChanged = incomingNonce !== state.lastNonce;

  if (nonceChanged && incomingNonce > 0) {
    state.lastNonce = incomingNonce;
    state.autoFollow = true;
    state.resizeFollowUntil = Date.now() + 1400;
    requestAnimationFrame(() => {
      scrollToBottom("smooth");
      setTimeout(() => {
        if (state.autoFollow) {
          const dist = getDistanceFromBottom(scrollTarget);
          if (dist > 16) scrollToBottom("smooth");
        }
      }, 110);
    });
  } else if (state.lastNonce === -1) {
    state.lastNonce = incomingNonce;
  }

  const contentRoot =
    document.querySelector('[data-testid="stMainBlockContainer"]') ||
    document.querySelector('[data-testid="stMain"]');

  if (!state.observer && contentRoot && typeof MutationObserver !== "undefined") {
    state.observer = new MutationObserver(() => {
      const activeFollow = state.isGenerating || Date.now() <= state.resizeFollowUntil;
      if (!activeFollow || !state.autoFollow) return;
      if (state.rafPending) return;
      state.rafPending = true;
      requestAnimationFrame(() => {
        state.rafPending = false;
        if (!state.autoFollow) return;
        const curTarget = findScrollContainer(hostEl) || scrollTarget;
        const dist = getDistanceFromBottom(curTarget);
        if (dist <= 6) return;
        // Smooth glide when jumping a long distance, direct follow once pinned near bottom
        scrollToBottom(dist > 140 ? "smooth" : "auto");
      });
    });
    state.observer.observe(contentRoot, {
      childList: true,
      subtree: true,
      characterData: true,
    });
  }

  if (!state.resizeObserver && contentRoot && typeof ResizeObserver !== "undefined") {
    state.resizeObserver = new ResizeObserver(() => {
      const activeFollow = state.isGenerating || Date.now() <= state.resizeFollowUntil;
      if (!activeFollow || !state.autoFollow) return;
      const curTarget = findScrollContainer(hostEl) || scrollTarget;
      const dist = getDistanceFromBottom(curTarget);
      if (dist > 12) {
        scrollToBottom(dist > 140 ? "smooth" : "auto");
      }
    });
    state.resizeObserver.observe(contentRoot);
  }
}
"""

_REGISTERED_BY_REGISTRY: dict[int, object] = {}


def render_auto_scroll(*, scroll_nonce: int, is_generating: bool) -> None:
    """Mount zero-footprint smooth auto-scroll watcher below the active chat transcript."""
    from streamlit.runtime import Runtime

    reg_id = id(Runtime.instance().bidi_component_registry) if Runtime.exists() else 0
    if reg_id not in _REGISTERED_BY_REGISTRY:
        _REGISTERED_BY_REGISTRY[reg_id] = st.components.v2.component(
            "stem_auto_scroll",
            html=_SCROLL_HTML,
            css=_SCROLL_CSS,
            js=_SCROLL_JS,
        )
    comp = _REGISTERED_BY_REGISTRY[reg_id]
    comp(
        key="stem_auto_scroll",
        data={
            "scrollNonce": int(scroll_nonce),
            "isGenerating": bool(is_generating),
        },
        width="stretch",
    )
