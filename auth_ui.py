"""Authentication, password recovery, profile editing, strength meter, and Google OAuth."""

from __future__ import annotations

import html
import json
import os
import secrets
import urllib.parse
import urllib.request
from typing import Any

import streamlit as st

import chat_memory


def is_google_oauth_configured() -> bool:
    return bool(
        (os.getenv("GOOGLE_CLIENT_ID") or "").strip()
        and (os.getenv("GOOGLE_CLIENT_SECRET") or "").strip()
    )


def _get_oauth_redirect_uri() -> str:
    return (os.getenv("OAUTH_REDIRECT_URI") or "http://localhost:8506/").strip()


def build_google_oauth_url() -> str:
    client_id = (os.getenv("GOOGLE_CLIENT_ID") or "").strip()
    state = secrets.token_urlsafe(16)
    st.session_state["oauth_expected_state"] = state
    params = {
        "client_id": client_id,
        "redirect_uri": _get_oauth_redirect_uri(),
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "prompt": "select_account",
    }
    return "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode(params)


def handle_google_oauth_callback() -> tuple[dict[str, str], str] | None:
    """Exchange ?code=... from Google OAuth callback when GOOGLE_CLIENT_ID/SECRET are configured."""
    if not is_google_oauth_configured():
        return None
    params = st.query_params
    code = params.get("code")
    if not code:
        return None

    client_id = (os.getenv("GOOGLE_CLIENT_ID") or "").strip()
    client_secret = (os.getenv("GOOGLE_CLIENT_SECRET") or "").strip()
    redirect_uri = _get_oauth_redirect_uri()

    try:
        token_data = urllib.parse.urlencode(
            {
                "code": code,
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            "https://oauth2.googleapis.com/token",
            data=token_data,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            tok_json = json.loads(resp.read().decode("utf-8"))
        access_token = tok_json.get("access_token")
        if not access_token:
            return None

        u_req = urllib.request.Request(
            "https://www.googleapis.com/oauth2/v2/userinfo",
            headers={"Authorization": f"Bearer {access_token}"},
        )
        with urllib.request.urlopen(u_req, timeout=10) as u_resp:
            uinfo = json.loads(u_resp.read().decode("utf-8"))
        email = uinfo.get("email")
        if not email or not uinfo.get("verified_email", True):
            return None
        name = uinfo.get("name") or email.split("@")[0].title()
        st.query_params.clear()
        return chat_memory.upsert_oauth_user(email, name, provider="google")
    except Exception:
        st.query_params.clear()
        return None


def render_password_strength_meter(password: str) -> None:
    """Render visual password strength progress bar and hints."""
    score, label, missing = chat_memory.evaluate_password_strength(password)
    colors = ["#EF4444", "#F97316", "#F59E0B", "#3B82F6", "#10B981"]
    pct = max(10, score * 25)
    bar_color = colors[score]
    hint_txt = f"Add {', '.join(missing[:2])}" if missing and score < 3 else "Meets security policy"
    st.html(
        f"""
        <div style="margin:2px 0 8px;">
          <div style="display:flex;justify-content:space-between;font-size:0.75rem;color:#9AA0A6;margin-bottom:4px;">
            <span>Password strength: <strong style="color:{bar_color};">{label}</strong></span>
            <span>{html.escape(hint_txt)}</span>
          </div>
          <div style="height:5px;border-radius:9999px;background:rgba(255,255,255,0.08);overflow:hidden;">
            <div style="width:{pct}%;height:100%;background:{bar_color};transition:width 150ms ease;"></div>
          </div>
        </div>
        """
    )


def render_auth_dialog_body(
    *,
    hero_icon_uri: str,
    saved_accounts: list[dict[str, Any]],
    chooser_email: str,
    has_guest_chats: bool,
    on_select_account,
    on_remove_account,
    on_signed_in,
) -> None:
    """Render full Sign in / Create account / Forgot Password / Optional Google OAuth body."""
    icon_tag = (
        f'<img class="gem-auth-hero-ico" src="{hero_icon_uri}" alt="STEM Tutor" />'
        if hero_icon_uri
        else ""
    )
    st.html(
        f"""
        <div class="gem-auth-hero">
          {icon_tag}
          <p class="gem-auth-title">Sign in to sync your chats</p>
          <p class="gem-auth-sub">Save conversations, quizzes, progress, and preferences across sessions.</p>
        </div>
        """
    )

    if is_google_oauth_configured():
        oauth_url = build_google_oauth_url()
        st.link_button("Continue with Google", oauth_url, width="stretch", type="secondary")
        st.divider()

    keep_guest = False
    if has_guest_chats:
        keep_guest = st.checkbox(
            "Import current guest conversation into my account",
            value=True,
            key="auth_keep_guest_chats",
        )

    if saved_accounts:
        st.caption("Saved accounts on this device (password required)")
        for idx, acc in enumerate(saved_accounts):
            col_pick, col_del = st.columns([5, 1], gap="small")
            with col_pick:
                label = f"{acc.get('initial', 'S')}  ·  {acc.get('name', 'Explorer')} ({acc.get('email', '')})"
                st.button(
                    label,
                    key=f"acc_choose_{idx}",
                    width="stretch",
                    on_click=on_select_account,
                    args=(acc.get("email", ""),),
                )
            with col_del:
                if st.button(
                    "✕",
                    key=f"acc_remove_{idx}",
                    help="Remove account from this device",
                    width="stretch",
                    on_click=on_remove_account,
                    args=(acc["user_key"],),
                ):
                    st.session_state.open_auth_requested = True
                    st.rerun()

    if chooser_email:
        st.info(f"Enter password for **{chooser_email}** below to sign in.")

    tab_in, tab_new, tab_reset = st.tabs(["Sign in", "Create account", "Forgot password"])

    with tab_in:
        with st.form("stem_signin_form", clear_on_submit=False):
            email_in = st.text_input(
                "Email",
                value=chooser_email,
                placeholder="student@gmail.com",
                key="stem_signin_email_input",
            )
            pw_in = st.text_input("Password", type="password", placeholder="Enter password")
            submit_in = st.form_submit_button("Sign in", width="stretch", type="primary")
        if submit_in:
            ok, msg, usr, token = chat_memory.authenticate_user(email_in, pw_in)
            if ok and usr and token:
                on_signed_in(usr, token, keep_guest_chats=keep_guest)
            else:
                st.error(msg)

    with tab_new:
        name_new = st.text_input("Full name", placeholder="Deena", key="reg_name_in")
        email_new = st.text_input("Email", placeholder="student@gmail.com", key="reg_email_in")
        pw_new = st.text_input(
            "Create password",
            type="password",
            placeholder="Minimum 8 characters",
            key="reg_pw_in",
        )
        if pw_new:
            render_password_strength_meter(pw_new)
        if st.button("Create account & sign in", width="stretch", type="primary", key="reg_submit_btn"):
            ok, msg, usr, token = chat_memory.register_user(
                name_new, email_new, pw_new, min_pw_length=8
            )
            if ok and usr and token:
                on_signed_in(usr, token, keep_guest_chats=keep_guest)
            else:
                st.error(msg)

    with tab_reset:
        st.caption("Request a time-limited 6-digit recovery code (expires in 15 minutes).")
        reset_email = st.text_input("Account email", value=chooser_email, key="reset_email_in")
        if st.button("Generate recovery code", key="req_reset_btn", width="stretch"):
            ok_r, msg_r, code_r = chat_memory.request_password_reset_code(reset_email)
            if ok_r and code_r:
                st.session_state["last_reset_code_notice"] = (reset_email, code_r)
                st.success(f"{msg_r} Your recovery code is `{code_r}`.")
            else:
                st.error(msg_r)

        notice = st.session_state.get("last_reset_code_notice")
        if notice and notice[0] == reset_email.strip().lower():
            st.info(f"Active recovery code for {notice[0]}: `{notice[1]}`")

        with st.form("stem_reset_confirm_form"):
            code_in = st.text_input("Recovery code", placeholder="6-digit code")
            new_pw_in = st.text_input("New password (min 8 chars)", type="password")
            confirm_reset = st.form_submit_button("Reset password", width="stretch", type="primary")
        if confirm_reset:
            ok_c, msg_c = chat_memory.reset_password_with_code(
                reset_email, code_in, new_pw_in, min_pw_length=8
            )
            if ok_c:
                st.session_state.pop("last_reset_code_notice", None)
                st.success(msg_c)
            else:
                st.error(msg_c)


def render_account_dialog_body(
    *,
    usr: dict[str, str],
    saved_accounts: list[dict[str, Any]],
    saved_chats_count: int,
    on_profile_updated,
    on_password_changed,
    on_switch_account_prompt,
    on_add_account,
    on_sign_out,
) -> None:
    """Render signed-in account overview, profile editor, password changer, and switcher."""
    email_esc = html.escape(usr.get("email", ""))
    first_esc = html.escape(usr.get("first_name", "Explorer"))
    initial_esc = html.escape(usr.get("initial", "S"))
    color = usr.get("avatar_color", "#4285F4")
    sync_label = "Cloud + Device Sync" if chat_memory.is_cloud_sync_enabled() else "Device Sync Active"

    st.html(
        f"""
        <div class="gem-acc-card">
          <div class="gem-acc-email">{email_esc}</div>
          <div class="gem-acc-circle" style="background:{color};">{initial_esc}</div>
          <div class="gem-acc-greet">Hi, {first_esc}!</div>
          <span class="gem-acc-sync-badge">{saved_chats_count} saved chats &middot; {sync_label}</span>
        </div>
        """
    )

    tab_overview, tab_edit, tab_pw = st.tabs(["Workspace", "Edit profile", "Password"])

    with tab_overview:
        other_accounts = [
            a for a in saved_accounts if a.get("user_key") != usr.get("user_key")
        ]
        if other_accounts:
            st.caption("Switch account (password required)")
            for idx, acc in enumerate(other_accounts):
                label = f"{acc.get('initial', 'S')}  ·  {acc.get('name', '')} ({acc.get('email', '')})"
                st.button(
                    label,
                    key=f"acc_switch_{idx}",
                    width="stretch",
                    on_click=on_switch_account_prompt,
                    args=(acc.get("email", ""),),
                )

        col_add, col_out = st.columns(2, gap="small")
        with col_add:
            st.button(
                "Add account",
                icon=":material/person_add:",
                key="acc_add_btn",
                width="stretch",
                on_click=on_add_account,
            )
        with col_out:
            st.button(
                "Sign out",
                icon=":material/logout:",
                key="acc_signout_btn",
                width="stretch",
                on_click=on_sign_out,
            )

    with tab_edit:
        palette_choices = ["#4285F4", "#8B5CF6", "#0EA5E9", "#10B981", "#EC4899", "#F59E0B"]
        new_name = st.text_input("Display name", value=usr.get("name", ""), key="edit_prof_name")
        cur_col = usr.get("avatar_color", "#4285F4")
        col_idx = palette_choices.index(cur_col) if cur_col in palette_choices else 0
        chosen_col = st.selectbox(
            "Avatar accent color",
            options=palette_choices,
            index=col_idx,
            format_func=lambda c: {"#4285F4": "Cobalt Blue", "#8B5CF6": "Violet", "#0EA5E9": "Sky Cyan", "#10B981": "Emerald", "#EC4899": "Rose", "#F59E0B": "Amber"}[c],
        )
        if st.button("Save profile", type="primary", width="stretch", key="save_prof_btn"):
            ok_p, msg_p, upd = chat_memory.update_profile(
                usr["user_key"], name=new_name, avatar_color=chosen_col
            )
            if ok_p and upd:
                on_profile_updated(upd)
            else:
                st.error(msg_p)

    with tab_pw:
        cur_pw = st.text_input("Current password", type="password", key="chg_cur_pw")
        new_pw = st.text_input("New password (min 8 chars)", type="password", key="chg_new_pw")
        if new_pw:
            render_password_strength_meter(new_pw)
        if st.button("Update password", type="primary", width="stretch", key="save_pw_btn"):
            ok_pw, msg_pw = chat_memory.change_password(
                usr["user_key"], cur_pw, new_pw, min_pw_length=8
            )
            if ok_pw:
                on_password_changed(msg_pw)
            else:
                st.error(msg_pw)
