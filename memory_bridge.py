"""Zero-footprint CCv2 localStorage bridge for persistent chat memory and sign-in state."""

from __future__ import annotations

import streamlit as st

_BRIDGE_CSS = """
:host {
  display: none !important;
  width: 0 !important;
  height: 0 !important;
  overflow: hidden !important;
}
"""

_BRIDGE_HTML = """<div id="stem-memory-bridge" aria-hidden="true"></div>"""

_BRIDGE_JS = """
const AUTH_KEY = "stem_tutor_auth_v1";
const STORE_PREFIX = "stem_tutor_store_v1::";

function safeParse(raw, fallback) {
  if (!raw) return fallback;
  try {
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === "object" ? parsed : fallback;
  } catch (_) {
    return fallback;
  }
}

function safeWrite(key, obj) {
  try {
    window.localStorage.setItem(key, JSON.stringify(obj));
    return true;
  } catch (_) {
    // Trim oldest conversation image thumbnails if browser storage approaches quota
    if (obj && Array.isArray(obj.conversations) && obj.conversations.length > 0) {
      try {
        const trimmed = {
          ...obj,
          conversations: obj.conversations.slice(0, 15).map((conv) => ({
            ...conv,
            messages: (conv.messages || []).map((m) => ({
              role: m.role,
              content: m.content,
            })),
          })),
        };
        window.localStorage.setItem(key, JSON.stringify(trimmed));
        return true;
      } catch (_2) {
        return false;
      }
    }
    return false;
  }
}

function readWorkspace(userKey) {
  return safeParse(window.localStorage.getItem(STORE_PREFIX + (userKey || "guest")), null);
}

export default function (component) {
  const { data, setTriggerValue } = component;
  if (!data) return;

  const emitEvent = (type, payload) => {
    setTriggerValue("event", {
      type,
      ...payload,
      nonce: `${Date.now()}_${Math.random().toString(36).slice(2, 8)}`,
    });
  };

  // 1. Hydrate once per Streamlit session boot from browser localStorage
  if (!data.hydrated && window.__stemHydratedBootId !== data.bootId) {
    window.__stemHydratedBootId = data.bootId;
    const auth = safeParse(window.localStorage.getItem(AUTH_KEY), {
      activeUser: null,
      savedAccounts: [],
    });
    const activeKey = (auth.activeUser && auth.activeUser.user_key) || "guest";
    const store = readWorkspace(activeKey);
    const guestStore = activeKey === "guest" ? null : readWorkspace("guest");
    emitEvent("hydrate", { auth, store, guestStore });
    return;
  }

  // 2. When user switches/signs into an account, pull device-cached chats BEFORE writing
  if (
    data.hydrated &&
    data.switchNonce &&
    window.__stemLastSwitchNonce !== data.switchNonce &&
    data.switchTargetKey
  ) {
    window.__stemLastSwitchNonce = data.switchNonce;
    if (data.authPayload) {
      safeWrite(AUTH_KEY, data.authPayload);
    }
    const targetStore = readWorkspace(data.switchTargetKey);
    emitEvent("account_store", {
      userKey: data.switchTargetKey,
      store: targetStore,
    });
    return;
  }

  // 3. Write updates only AFTER hydration (and when not mid-account-switch)
  if (data.hydrated && data.syncVersion > 0 && window.__stemLastSyncVer !== data.syncVersion) {
    window.__stemLastSyncVer = data.syncVersion;
    if (data.authPayload) {
      safeWrite(AUTH_KEY, data.authPayload);
    }
    if (!data.skipWorkspaceWrite && data.workspacePayload && data.userKey) {
      safeWrite(STORE_PREFIX + data.userKey, data.workspacePayload);
    }
  }
}
"""

_REGISTERED_BY_REGISTRY: dict[int, object] = {}


def _get_bridge_component():
    from streamlit.runtime import Runtime

    reg_id = id(Runtime.instance().bidi_component_registry) if Runtime.exists() else 0
    if reg_id not in _REGISTERED_BY_REGISTRY:
        _REGISTERED_BY_REGISTRY[reg_id] = st.components.v2.component(
            "stem_memory_bridge",
            html=_BRIDGE_HTML,
            css=_BRIDGE_CSS,
            js=_BRIDGE_JS,
        )
    return _REGISTERED_BY_REGISTRY[reg_id]


def render_memory_bridge(bridge_data: dict):
    """Mount the invisible localStorage memory bridge and return trigger events."""
    comp = _get_bridge_component()
    return comp(
        key="stem_memory_bridge",
        data=bridge_data,
        on_event_change=lambda: None,
    )
