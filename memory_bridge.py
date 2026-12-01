"""Zero-footprint CCv2 localStorage bridge for offline cache, hints, and session tokens."""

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
const AUTH_KEY = "stem_tutor_auth_v2";
const LEGACY_AUTH_KEY = "stem_tutor_auth_v1";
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

function sanitizeAccountHint(acc) {
  if (!acc || typeof acc !== "object" || !acc.email) return null;
  return {
    user_key: acc.user_key || `user:${String(acc.email).trim().toLowerCase()}`,
    name: acc.name || "Explorer",
    first_name: acc.first_name || String(acc.name || "Explorer").split(" ")[0],
    email: String(acc.email).trim().toLowerCase(),
    initial: acc.initial || String(acc.name || "S").slice(0, 1).toUpperCase(),
    avatar_color: acc.avatar_color || "#4285F4",
    provider: acc.provider || "account",
  };
}

function safeReadAuth() {
  try {
    const rawV2 = window.localStorage.getItem(AUTH_KEY);
    if (rawV2) {
      const parsed = safeParse(rawV2, {});
      const cleanSaved = (Array.isArray(parsed.savedAccounts) ? parsed.savedAccounts : [])
        .map(sanitizeAccountHint)
        .filter(Boolean);
      const sess = parsed.activeSession && typeof parsed.activeSession === "object"
        ? {
            userKey: parsed.activeSession.userKey || null,
            sessionToken: parsed.activeSession.sessionToken || null,
          }
        : null;
      return { activeSession: sess, savedAccounts: cleanSaved, migratedLegacy: false };
    }

    // One-time safe cleanup migration from v1 (strip any legacy pw_hash, do NOT auto-activate without token)
    const rawV1 = window.localStorage.getItem(LEGACY_AUTH_KEY);
    if (rawV1) {
      const legacy = safeParse(rawV1, {});
      const cleanSaved = (Array.isArray(legacy.savedAccounts) ? legacy.savedAccounts : [])
        .map(sanitizeAccountHint)
        .filter(Boolean);
      if (legacy.activeUser && legacy.activeUser.email) {
        const hint = sanitizeAccountHint(legacy.activeUser);
        if (hint && !cleanSaved.some((a) => a.user_key === hint.user_key)) {
          cleanSaved.unshift(hint);
        }
      }
      const nextAuth = { activeSession: null, savedAccounts: cleanSaved.slice(0, 6) };
      window.localStorage.setItem(AUTH_KEY, JSON.stringify(nextAuth));
      window.localStorage.removeItem(LEGACY_AUTH_KEY);
      return { ...nextAuth, migratedLegacy: true };
    }
  } catch (_) {}
  return { activeSession: null, savedAccounts: [], migratedLegacy: false };
}

function safeWrite(key, obj) {
  try {
    window.localStorage.setItem(key, JSON.stringify(obj));
    return true;
  } catch (_) {
    if (obj && Array.isArray(obj.conversations) && obj.conversations.length > 0) {
      try {
        const trimmed = {
          ...obj,
          conversations: obj.conversations.slice(0, 40).map((conv) => ({
            ...conv,
            messages: (conv.messages || []).map((m, idx) => ({
              ...m,
              images: idx >= (conv.messages.length - 4) ? m.images : undefined,
              image_b64: idx >= (conv.messages.length - 4) ? m.image_b64 : undefined,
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
  try {
    return safeParse(window.localStorage.getItem(STORE_PREFIX + (userKey || "guest")), null);
  } catch (_) {
    return null;
  }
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
    const auth = safeReadAuth();
    const activeKey = (auth.activeSession && auth.activeSession.userKey) || "guest";
    const store = readWorkspace(activeKey);
    const guestStore = activeKey === "guest" ? null : readWorkspace("guest");
    emitEvent("hydrate", { auth, store, guestStore });
    return;
  }

  // 2. When user switches/signs into an account, pull offline-cached chats BEFORE writing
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
    const guestStore = data.switchTargetKey === "guest" ? null : readWorkspace("guest");
    emitEvent("account_store", {
      userKey: data.switchTargetKey,
      store: targetStore,
      guestStore,
    });
    return;
  }

  // 3. Write offline cache only AFTER hydration (and when not mid-account-switch)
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
