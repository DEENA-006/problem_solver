"""Polished glassmorphic AI sidebar built with Streamlit Custom Components v2."""

from __future__ import annotations

import streamlit as st

_SIDEBAR_CSS = """
:host {
  display: block;
  width: 100%;
  font-family: var(--st-font, 'Inter', -apple-system, BlinkMacSystemFont, sans-serif);
  color: #E3E3E3;
}

*, *::before, *::after {
  box-sizing: border-box;
}

.sb-shell {
  height: calc(100dvh - 3.6rem);
  min-height: 450px;
  max-height: calc(100dvh - 3.6rem);
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 2px 1px 4px;
  color: #E3E3E3;
  user-select: none;
}

.sb-top {
  display: flex;
  flex-direction: column;
  gap: 9px;
  flex-shrink: 0;
}

/* ── Brand Card ── */
.sb-brand {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 11px;
  border-radius: 14px;
  background: linear-gradient(135deg, rgba(66, 133, 244, 0.12) 0%, rgba(155, 114, 203, 0.08) 60%, rgba(56, 189, 248, 0.06) 100%);
  border: 1px solid rgba(255, 255, 255, 0.1);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.08), 0 6px 18px rgba(0, 0, 0, 0.22);
}

.sb-brand-mark {
  width: 34px;
  height: 34px;
  border-radius: 10px;
  background: rgba(19, 19, 20, 0.88);
  border: 1px solid rgba(138, 180, 248, 0.3);
  display: grid;
  place-items: center;
  flex-shrink: 0;
  overflow: hidden;
  padding: 0;
  box-shadow: 0 2px 10px rgba(66, 133, 244, 0.18);
}

.sb-brand-img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}

.sb-brand-copy {
  display: flex;
  flex-direction: column;
  min-width: 0;
  flex: 1;
}

.sb-brand-title {
  font-size: 13.5px;
  font-weight: 600;
  color: #F1F5F9;
  letter-spacing: -0.02em;
  line-height: 1.2;
}

.sb-brand-sub {
  font-size: 11px;
  color: #9AA0A6;
  margin-top: 2px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.sb-brand-pill {
  font-size: 10px;
  font-weight: 600;
  color: #C2E7FF;
  background: rgba(66, 133, 244, 0.18);
  border: 1px solid rgba(138, 180, 248, 0.3);
  padding: 2px 8px;
  border-radius: 9999px;
  letter-spacing: 0.02em;
  flex-shrink: 0;
}

/* ── Primary New Chat Button ── */
.sb-new-btn {
  width: 100%;
  height: 38px;
  padding: 0 11px;
  border-radius: 12px;
  background: linear-gradient(135deg, rgba(66, 133, 244, 0.18), rgba(155, 114, 203, 0.14));
  border: 1px solid rgba(138, 180, 248, 0.3);
  color: #E8F0FE;
  font: inherit;
  font-size: 13px;
  font-weight: 550;
  display: flex;
  align-items: center;
  justify-content: space-between;
  cursor: pointer;
  transition: transform 150ms ease, border-color 150ms ease, background 150ms ease, box-shadow 150ms ease;
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.08);
}

.sb-new-btn:hover {
  background: linear-gradient(135deg, rgba(66, 133, 244, 0.28), rgba(155, 114, 203, 0.22));
  border-color: rgba(138, 180, 248, 0.58);
  transform: translateY(-1px);
  box-shadow: 0 6px 16px rgba(66, 133, 244, 0.18);
}

.sb-new-btn:active {
  transform: scale(0.985);
}

.sb-new-left {
  display: flex;
  align-items: center;
  gap: 8px;
}

.sb-kbd {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 20px;
  min-width: 20px;
  padding: 0 6px;
  border-radius: 6px;
  background: rgba(255, 255, 255, 0.08);
  border: 1px solid rgba(255, 255, 255, 0.1);
  font-size: 11px;
  font-weight: 600;
  color: #C2E7FF;
}

/* ── Search Box ── */
.sb-search-wrap {
  height: 34px;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 0 10px;
  border-radius: 10px;
  background: rgba(255, 255, 255, 0.035);
  border: 1px solid rgba(255, 255, 255, 0.08);
  transition: border-color 150ms ease, background-color 150ms ease, box-shadow 150ms ease;
}

.sb-search-wrap:focus-within {
  background: rgba(255, 255, 255, 0.055);
  border-color: rgba(138, 180, 248, 0.48);
  box-shadow: 0 0 0 2px rgba(66, 133, 244, 0.16);
}

.sb-search-icon {
  color: #747775;
  flex-shrink: 0;
  display: flex;
}

.sb-search-input {
  width: 100%;
  min-width: 0;
  border: 0;
  outline: 0;
  background: transparent;
  color: #E3E3E3;
  font: inherit;
  font-size: 12.5px;
}

.sb-search-input::placeholder {
  color: #747775;
}

.sb-search-clear {
  width: 20px;
  height: 20px;
  border: 0;
  border-radius: 6px;
  background: rgba(255, 255, 255, 0.08);
  color: #9AA0A6;
  display: grid;
  place-items: center;
  cursor: pointer;
  flex-shrink: 0;
  padding: 0;
}

.sb-search-clear:hover {
  background: rgba(255, 255, 255, 0.14);
  color: #E3E3E3;
}

.sb-search-clear[hidden] {
  display: none;
}

/* ── Section Header ── */
.sb-sec-hdr {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 2px 3px 0;
}

.sb-sec-title {
  font-size: 10.5px;
  font-weight: 600;
  color: #747775;
  letter-spacing: 0.07em;
  text-transform: uppercase;
}

.sb-sec-badge {
  font-size: 10.5px;
  font-weight: 600;
  color: #9AA0A6;
  background: rgba(255, 255, 255, 0.06);
  border: 1px solid rgba(255, 255, 255, 0.06);
  padding: 1px 7px;
  border-radius: 9999px;
}

.sb-sec-badge.accent {
  color: #C2E7FF;
  background: rgba(66, 133, 244, 0.16);
  border-color: rgba(138, 180, 248, 0.25);
}

/* ── STEM Gems 2x2 Equal Grid ── */
.sb-gems-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 7px;
}

.sb-gem-btn {
  height: 36px;
  padding: 0 8px;
  border-radius: 10px;
  background: rgba(255, 255, 255, 0.03);
  border: 1px solid rgba(255, 255, 255, 0.07);
  color: #CBD5E1;
  font: inherit;
  font-size: 12px;
  font-weight: 500;
  display: flex;
  align-items: center;
  gap: 7px;
  cursor: pointer;
  min-width: 0;
  transition: background-color 140ms ease, border-color 140ms ease, transform 140ms ease, color 140ms ease;
}

.sb-gem-btn:hover {
  background: rgba(255, 255, 255, 0.07);
  border-color: rgba(138, 180, 248, 0.35);
  color: #F8FAFC;
  transform: translateY(-1px);
}

.sb-gem-btn.active {
  background: rgba(66, 133, 244, 0.16);
  border-color: rgba(138, 180, 248, 0.5);
  color: #E8F0FE;
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.08);
}

.sb-gem-ico {
  width: 22px;
  height: 22px;
  border-radius: 7px;
  display: grid;
  place-items: center;
  flex-shrink: 0;
}

.sb-gem-ico.math { background: rgba(99, 102, 241, 0.16); color: #A5B4FC; }
.sb-gem-ico.physics { background: rgba(34, 211, 238, 0.15); color: #67E8F9; }
.sb-gem-ico.cs { background: rgba(16, 185, 129, 0.15); color: #6EE7B7; }
.sb-gem-ico.chem_bio { background: rgba(245, 158, 11, 0.15); color: #FCD34D; }

.sb-gem-lbl {
  flex: 1;
  min-width: 0;
  text-align: left;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.sb-gem-dot {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: #8AB4F8;
  box-shadow: 0 0 6px #8AB4F8;
  flex-shrink: 0;
}

/* ── Scrollable Thread History ── */
.sb-scroll {
  flex: 1 1 auto;
  min-height: 0;
  overflow-y: auto;
  overflow-x: hidden;
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding-right: 2px;
  scrollbar-width: thin;
  scrollbar-color: rgba(255, 255, 255, 0.14) transparent;
}

.sb-scroll::-webkit-scrollbar {
  width: 4px;
}
.sb-scroll::-webkit-scrollbar-thumb {
  background: rgba(255, 255, 255, 0.15);
  border-radius: 9999px;
}

.sb-group {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.sb-thread-row {
  position: relative;
  height: 34px;
  padding: 0 6px 0 9px;
  border-radius: 10px;
  display: flex;
  align-items: center;
  gap: 8px;
  color: #B4B8BE;
  border: 1px solid transparent;
  cursor: pointer;
  transition: background-color 140ms ease, color 140ms ease, border-color 140ms ease;
}

.sb-thread-row:hover {
  background: rgba(255, 255, 255, 0.055);
  color: #F1F5F9;
}

.sb-thread-row.active {
  background: rgba(138, 180, 248, 0.14);
  border-color: rgba(138, 180, 248, 0.24);
  color: #E8F0FE;
  font-weight: 500;
}

.sb-thread-row.active::before {
  content: "";
  position: absolute;
  left: 3px;
  top: 8px;
  bottom: 8px;
  width: 3px;
  border-radius: 9999px;
  background: linear-gradient(180deg, #4285F4, #38BDF8);
}

.sb-thread-ico {
  flex-shrink: 0;
  color: inherit;
  opacity: 0.72;
  display: flex;
}

.sb-thread-title {
  flex: 1;
  min-width: 0;
  font-size: 12.5px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  text-align: left;
}

.sb-row-actions {
  display: flex;
  align-items: center;
  gap: 2px;
  opacity: 0;
  transition: opacity 120ms ease;
  flex-shrink: 0;
}

.sb-thread-row:hover .sb-row-actions,
.sb-thread-row:focus-within .sb-row-actions,
.sb-thread-row.active .sb-row-actions {
  opacity: 1;
}

.sb-icon-act {
  width: 22px;
  height: 22px;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: #8E918F;
  display: grid;
  place-items: center;
  padding: 0;
  cursor: pointer;
  transition: background-color 120ms ease, color 120ms ease;
}

.sb-icon-act:hover {
  background: rgba(255, 255, 255, 0.1);
  color: #E3E3E3;
}

.sb-icon-act.pinned {
  color: #8AB4F8;
  opacity: 1;
}

.sb-icon-act.del:hover {
  background: rgba(242, 139, 130, 0.16);
  color: #F28B82;
}

.sb-filter-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  padding: 0 2px 4px;
}

.sb-filter-pill {
  height: 22px;
  padding: 0 7px;
  border-radius: 9999px;
  border: 1px solid rgba(255, 255, 255, 0.08);
  background: rgba(255, 255, 255, 0.03);
  color: #9AA0A6;
  font: inherit;
  font-size: 10px;
  font-weight: 500;
  cursor: pointer;
  transition: background-color 120ms ease, color 120ms ease, border-color 120ms ease;
}

.sb-filter-pill:hover {
  background: rgba(255, 255, 255, 0.07);
  color: #E2E8F0;
}

.sb-filter-pill.active {
  background: rgba(66, 133, 244, 0.22);
  border-color: rgba(138, 180, 248, 0.5);
  color: #C2E7FF;
  font-weight: 600;
}

.sb-clear-btn {
  border: 0;
  background: transparent;
  color: #9AA0A6;
  font: inherit;
  font-size: 10.5px;
  font-weight: 500;
  cursor: pointer;
  padding: 2px 6px;
  border-radius: 6px;
  transition: background-color 120ms ease, color 120ms ease;
}

.sb-clear-btn:hover {
  background: rgba(242, 139, 130, 0.14);
  color: #F28B82;
}

.sb-subj-tag {
  font-size: 9.5px;
  padding: 1px 5px;
  border-radius: 6px;
  background: rgba(255, 255, 255, 0.06);
  color: #9AA0A6;
  flex-shrink: 0;
  text-transform: capitalize;
}

.sb-rename-input {
  flex: 1;
  min-width: 0;
  height: 24px;
  padding: 0 7px;
  border-radius: 6px;
  border: 1px solid rgba(138, 180, 248, 0.55);
  background: rgba(12, 16, 28, 0.9);
  color: #F8FAFC;
  font: inherit;
  font-size: 12px;
  outline: none;
}

/* ── Empty Card ── */
.sb-empty-card {
  margin-top: 2px;
  padding: 18px 12px;
  border-radius: 13px;
  border: 1px dashed rgba(255, 255, 255, 0.11);
  background: rgba(255, 255, 255, 0.02);
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  gap: 6px;
}

.sb-empty-ico {
  width: 30px;
  height: 30px;
  border-radius: 9px;
  background: rgba(66, 133, 244, 0.12);
  color: #8AB4F8;
  display: grid;
  place-items: center;
}

.sb-empty-t {
  font-size: 12.5px;
  font-weight: 550;
  color: #CBD5E1;
}

.sb-empty-s {
  font-size: 11.5px;
  color: #747775;
  line-height: 1.45;
}

/* ── Bottom Docked Footer ── */
.sb-bottom {
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding-top: 8px;
  border-top: 1px solid rgba(255, 255, 255, 0.07);
}

/* Settings Panel */
.sb-settings-panel {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 10px;
  border-radius: 13px;
  background: rgba(255, 255, 255, 0.035);
  border: 1px solid rgba(255, 255, 255, 0.09);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.05);
}

.sb-settings-panel[hidden] {
  display: none;
}

.sb-ctrl-group {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.sb-ctrl-label {
  font-size: 10px;
  font-weight: 600;
  color: #8E918F;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  padding-left: 2px;
}

.sb-seg-3 {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 3px;
  padding: 3px;
  border-radius: 9px;
  background: rgba(0, 0, 0, 0.28);
  border: 1px solid rgba(255, 255, 255, 0.06);
}

.sb-seg-2x2 {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 4px;
}

.sb-seg-btn {
  height: 26px;
  padding: 0 4px;
  border: 0;
  border-radius: 7px;
  background: transparent;
  color: #9AA0A6;
  font: inherit;
  font-size: 11px;
  font-weight: 500;
  cursor: pointer;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  transition: background-color 130ms ease, color 130ms ease;
}

.sb-seg-btn:hover {
  color: #E3E3E3;
  background: rgba(255, 255, 255, 0.05);
}

.sb-seg-btn.active {
  background: rgba(138, 180, 248, 0.2);
  color: #E8F0FE;
  font-weight: 600;
  box-shadow: inset 0 0 0 1px rgba(138, 180, 248, 0.3);
}

.sb-model-btn {
  height: 27px;
  padding: 0 7px;
  border-radius: 8px;
  background: rgba(0, 0, 0, 0.24);
  border: 1px solid rgba(255, 255, 255, 0.07);
  color: #9AA0A6;
  font: inherit;
  font-size: 11px;
  font-weight: 500;
  cursor: pointer;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  transition: all 130ms ease;
}

.sb-model-btn:hover {
  color: #E3E3E3;
  border-color: rgba(138, 180, 248, 0.3);
}

.sb-model-btn.active {
  background: rgba(66, 133, 244, 0.18);
  border-color: rgba(138, 180, 248, 0.45);
  color: #C2E7FF;
  font-weight: 600;
}

.sb-toggle-row {
  width: 100%;
  height: 29px;
  padding: 0 8px;
  border-radius: 8px;
  border: 1px solid rgba(255, 255, 255, 0.08);
  background: rgba(0, 0, 0, 0.24);
  color: #CBD5E1;
  font: inherit;
  font-size: 11px;
  font-weight: 500;
  display: flex;
  align-items: center;
  justify-content: space-between;
  cursor: pointer;
  transition: background-color 130ms ease, border-color 130ms ease, color 130ms ease;
}
.sb-toggle-row:hover {
  border-color: rgba(138, 180, 248, 0.35);
  color: #F8FAFC;
}
.sb-toggle-pill {
  font-size: 10px;
  font-weight: 600;
  padding: 1px 7px;
  border-radius: 9999px;
  background: rgba(255, 255, 255, 0.08);
  color: #9AA0A6;
}
.sb-toggle-row.active .sb-toggle-pill {
  background: rgba(66, 133, 244, 0.26);
  color: #C2E7FF;
}

/* Toolkit 3-Button Row */
.sb-tools-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 5px;
}

.sb-tool-btn {
  height: 34px;
  padding: 0 6px;
  border-radius: 10px;
  background: rgba(255, 255, 255, 0.035);
  border: 1px solid rgba(255, 255, 255, 0.08);
  color: #CBD5E1;
  font: inherit;
  font-size: 11px;
  font-weight: 500;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  cursor: pointer;
  white-space: nowrap;
  transition: background-color 140ms ease, border-color 140ms ease, color 140ms ease;
}

.sb-tool-btn:hover:not(:disabled) {
  background: rgba(255, 255, 255, 0.08);
  border-color: rgba(138, 180, 248, 0.38);
  color: #F8FAFC;
}

.sb-tool-btn:disabled {
  opacity: 0.42;
  cursor: not-allowed;
}

/* Account Trigger Row inside Settings Panel */
.sb-auth-row {
  width: 100%;
  padding: 7px 9px;
  border-radius: 10px;
  background: linear-gradient(135deg, rgba(66, 133, 244, 0.14), rgba(155, 114, 203, 0.1));
  border: 1px solid rgba(138, 180, 248, 0.28);
  color: #E8F0FE;
  font: inherit;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  cursor: pointer;
  transition: background-color 140ms ease, border-color 140ms ease;
}
.sb-auth-row:hover {
  background: linear-gradient(135deg, rgba(66, 133, 244, 0.22), rgba(155, 114, 203, 0.16));
  border-color: rgba(138, 180, 248, 0.5);
}
.sb-auth-copy {
  min-width: 0;
  text-align: left;
  display: flex;
  flex-direction: column;
}
.sb-auth-title {
  font-size: 11.5px;
  font-weight: 600;
  color: #F1F5F9;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.sb-auth-sub {
  font-size: 10px;
  color: #9AA0A6;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.sb-auth-pill {
  font-size: 10px;
  font-weight: 600;
  color: #C2E7FF;
  background: rgba(66, 133, 244, 0.24);
  border: 1px solid rgba(138, 180, 248, 0.35);
  border-radius: 9999px;
  padding: 2px 8px;
  flex-shrink: 0;
}

/* Workspace Account / Settings Footer */
.sb-account {
  width: 100%;
  padding: 8px 9px;
  border-radius: 12px;
  background: rgba(255, 255, 255, 0.035);
  border: 1px solid rgba(255, 255, 255, 0.08);
  color: #E3E3E3;
  font: inherit;
  display: flex;
  align-items: center;
  gap: 9px;
  cursor: pointer;
  text-align: left;
  transition: background-color 140ms ease, border-color 140ms ease;
}

.sb-account:hover,
.sb-account.open {
  background: rgba(255, 255, 255, 0.07);
  border-color: rgba(138, 180, 248, 0.32);
}

.sb-acc-avatar {
  width: 28px;
  height: 28px;
  border-radius: 50%;
  background: linear-gradient(135deg, #4285F4, #9B72CB, #38BDF8);
  display: grid;
  place-items: center;
  font-size: 12px;
  font-weight: 700;
  color: #FFFFFF;
  flex-shrink: 0;
}

.sb-acc-copy {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
}

.sb-acc-name {
  font-size: 12px;
  font-weight: 600;
  color: #F1F5F9;
  line-height: 1.2;
}

.sb-acc-detail {
  display: flex;
  align-items: center;
  gap: 5px;
  font-size: 10.5px;
  color: #9AA0A6;
  margin-top: 2px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.sb-live-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #34D399;
  box-shadow: 0 0 6px rgba(52, 211, 153, 0.7);
  flex-shrink: 0;
}

.sb-acc-chev {
  color: #9AA0A6;
  flex-shrink: 0;
  display: flex;
  transition: transform 180ms ease;
}

.sb-account.open .sb-acc-chev {
  transform: rotate(180deg);
  color: #8AB4F8;
}

button:focus-visible, input:focus-visible {
  outline: 2px solid #8AB4F8;
  outline-offset: 2px;
}

@media (prefers-reduced-motion: reduce) {
  * {
    transition-duration: 0.01ms !important;
  }
}
"""

_SIDEBAR_HTML = """
<div id="sb-root" class="sb-shell">
  <div class="sb-top">
    <div class="sb-brand">
      <div class="sb-brand-mark" aria-hidden="true">
        <img id="sb-brand-img" class="sb-brand-img" alt="STEM Tutor" />
      </div>
      <div class="sb-brand-copy">
        <span class="sb-brand-title">STEM Tutor</span>
        <span class="sb-brand-sub">AI Learning Studio</span>
      </div>
      <span class="sb-brand-pill">Studio</span>
    </div>

    <button id="sb-new-chat" type="button" class="sb-new-btn">
      <span class="sb-new-left">
        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
          <path d="M12 3H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/>
          <path d="M18.375 2.625a1 1 0 0 1 3 3l-9.013 9.014a2 2 0 0 1-.853.505l-2.873.84a.5.5 0 0 1-.62-.62l.84-2.873a2 2 0 0 1 .506-.852z"/>
        </svg>
        <span>New chat</span>
      </span>
      <span class="sb-kbd" aria-hidden="true">+</span>
    </button>

    <div class="sb-search-wrap">
      <span class="sb-search-icon" aria-hidden="true">
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>
        </svg>
      </span>
      <input id="sb-search-input" class="sb-search-input" type="search" placeholder="Search chats…" aria-label="Search conversations" />
      <button id="sb-search-clear" class="sb-search-clear" type="button" aria-label="Clear search" hidden>
        <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
          <path d="M18 6 6 18"/><path d="m6 6 12 12"/>
        </svg>
      </button>
    </div>

    <div class="sb-sec-hdr">
      <span class="sb-sec-title">STEM Gems</span>
      <span id="sb-gem-badge" class="sb-sec-badge accent">All STEM</span>
    </div>
    <div id="sb-gems-grid" class="sb-gems-grid"></div>
  </div>

  <div id="sb-scroll" class="sb-scroll" role="region" aria-label="Conversations"></div>

  <div class="sb-bottom">
    <div id="sb-settings-panel" class="sb-settings-panel" hidden>
      <button id="sb-auth-row" type="button" class="sb-auth-row">
        <div class="sb-auth-copy">
          <span id="sb-auth-title" class="sb-auth-title">Sign in</span>
          <span id="sb-auth-sub" class="sb-auth-sub">Sync chat memory across devices</span>
        </div>
        <span id="sb-auth-pill" class="sb-auth-pill">Sign in</span>
      </button>
      <div class="sb-ctrl-group">
        <span class="sb-ctrl-label">Academic level</span>
        <div id="sb-level-seg" class="sb-seg-3"></div>
      </div>
      <div class="sb-ctrl-group">
        <span class="sb-ctrl-label">Teaching style</span>
        <div id="sb-style-seg" class="sb-seg-3"></div>
      </div>
      <div class="sb-ctrl-group">
        <span class="sb-ctrl-label">AI Model</span>
        <div id="sb-model-seg" class="sb-seg-2x2"></div>
      </div>
      <div class="sb-ctrl-group">
        <button id="sb-hide-imgs-btn" type="button" class="sb-toggle-row">
          <span>Hide answer images</span>
          <span id="sb-hide-imgs-pill" class="sb-toggle-pill">Off</span>
        </button>
      </div>
    </div>

    <div class="sb-tools-grid">
      <button id="sb-formulas-btn" type="button" class="sb-tool-btn">
        <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
          <path d="M18 4H6l7 8-7 8h12"/>
        </svg>
        <span>Formulas</span>
      </button>
      <button id="sb-progress-btn" type="button" class="sb-tool-btn">
        <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
          <path d="M3 3v18h18"/><path d="m19 9-5 5-4-4-3 3"/>
        </svg>
        <span>Progress</span>
      </button>
      <button id="sb-export-btn" type="button" class="sb-tool-btn">
        <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
          <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/>
        </svg>
        <span>Export</span>
      </button>
    </div>

    <button id="sb-account-btn" type="button" class="sb-account" aria-expanded="false">
      <div id="sb-acc-avatar" class="sb-acc-avatar" aria-hidden="true">S</div>
      <div class="sb-acc-copy">
        <span id="sb-acc-name" class="sb-acc-name">Student Workspace</span>
        <span class="sb-acc-detail">
          <span class="sb-live-dot" aria-hidden="true"></span>
          <span id="sb-acc-summary">Gemini 3.5 Flash · Undergraduate</span>
        </span>
      </div>
      <span class="sb-acc-chev" aria-hidden="true">
        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <path d="m18 15-6-6-6 6"/>
        </svg>
      </span>
    </button>
  </div>
</div>
"""

_SIDEBAR_JS = """
const uiStateByRoot = new WeakMap();

const GEM_ICONS = {
  math: '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><path d="M18 4H6l7 8-7 8h12"/></svg>',
  physics: '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="2"/><ellipse cx="12" cy="12" rx="10" ry="4.5" transform="rotate(35 12 12)"/><ellipse cx="12" cy="12" rx="10" ry="4.5" transform="rotate(-35 12 12)"/></svg>',
  cs: '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><polyline points="16 18 22 12 16 6"/><polyline points="8 6 2 12 8 18"/></svg>',
  chem_bio: '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 3h6"/><path d="M10 3v6l-5.5 9.5A2 2 0 0 0 6.2 21h11.6a2 2 0 0 0 1.7-2.5L14 9V3"/></svg>',
};

const ICON_CHAT = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>';
const ICON_PIN = '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 17v5"/><path d="M9 10.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24V16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V7a1 1 0 0 1 1-1 2 2 0 0 0 0-4H8a2 2 0 0 0 0 4 1 1 0 0 1 1 1z"/></svg>';
const ICON_EDIT = '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 20h9"/><path d="M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4Z"/></svg>';
const ICON_CHECK = '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 6 9 17l-5-5"/></svg>';
const ICON_TRASH = '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M18 6 6 18"/><path d="m6 6 12 12"/></svg>';

const SUBJECT_FILTERS = [
  ["all", "All"],
  ["math", "Math"],
  ["physics", "Physics"],
  ["cs", "CS"],
  ["chemistry", "Chem"],
  ["biology", "Bio"],
];

function makeSvg(svgMarkup) {
  const wrap = document.createElement("span");
  wrap.innerHTML = svgMarkup;
  return wrap.firstElementChild;
}

export default function (component) {
  const { data, parentElement, setTriggerValue } = component;
  if (!data || !parentElement) return;

  let ui = uiStateByRoot.get(parentElement);
  if (!ui) {
    ui = { search: "", subjectFilter: "all", editingConvId: null, settingsOpen: false };
    uiStateByRoot.set(parentElement, ui);
  }
  ui.data = data;

  const emit = (type, payload = null) => {
    setTriggerValue("action", {
      type,
      payload,
      nonce: `${Date.now()}_${Math.random().toString(36).slice(2, 8)}`,
    });
  };

  const root = parentElement.querySelector("#sb-root");
  if (!root) return;

  const brandImg = root.querySelector("#sb-brand-img");
  if (brandImg && data.brandIconUrl) {
    brandImg.src = data.brandIconUrl;
  }

  const newBtn = root.querySelector("#sb-new-chat");
  const searchInput = root.querySelector("#sb-search-input");
  const searchClear = root.querySelector("#sb-search-clear");
  const gemBadge = root.querySelector("#sb-gem-badge");
  const gemsGrid = root.querySelector("#sb-gems-grid");
  const scrollBox = root.querySelector("#sb-scroll");
  const settingsPanel = root.querySelector("#sb-settings-panel");
  const levelSeg = root.querySelector("#sb-level-seg");
  const styleSeg = root.querySelector("#sb-style-seg");
  const modelSeg = root.querySelector("#sb-model-seg");
  const formulasBtn = root.querySelector("#sb-formulas-btn");
  const progressBtn = root.querySelector("#sb-progress-btn");
  const exportBtn = root.querySelector("#sb-export-btn");
  const accountBtn = root.querySelector("#sb-account-btn");
  const accAvatar = root.querySelector("#sb-acc-avatar");
  const accName = root.querySelector("#sb-acc-name");
  const accSummary = root.querySelector("#sb-acc-summary");
  const authRowBtn = root.querySelector("#sb-auth-row");
  const authTitleEl = root.querySelector("#sb-auth-title");
  const authSubEl = root.querySelector("#sb-auth-sub");
  const authPillEl = root.querySelector("#sb-auth-pill");

  newBtn.onclick = () => emit("new_chat");
  formulasBtn.onclick = () => emit("open_formulas");
  if (progressBtn) progressBtn.onclick = () => emit("open_progress");
  if (authRowBtn) authRowBtn.onclick = () => emit("open_account");

  exportBtn.disabled = !data.hasMessages;
  exportBtn.title = data.hasMessages ? "Export study notes (Markdown, HTML, PDF)" : "Send a message first to export notes";
  exportBtn.onclick = () => {
    emit("open_export");
  };

  const syncSettingsVisibility = () => {
    settingsPanel.hidden = !ui.settingsOpen;
    accountBtn.classList.toggle("open", ui.settingsOpen);
    accountBtn.setAttribute("aria-expanded", ui.settingsOpen ? "true" : "false");
  };
  accountBtn.onclick = () => {
    ui.settingsOpen = !ui.settingsOpen;
    syncSettingsVisibility();
  };
  syncSettingsVisibility();

  // Render STEM Gems
  const gems = data.gems || [];
  const activeGem = gems.find((g) => g.key === data.subjectFocus);
  gemBadge.textContent = activeGem ? activeGem.label : "All STEM";
  gemsGrid.innerHTML = "";
  for (const gem of gems) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "sb-gem-btn" + (gem.key === data.subjectFocus ? " active" : "");

    const ico = document.createElement("span");
    ico.className = `sb-gem-ico ${gem.key}`;
    ico.setAttribute("aria-hidden", "true");
    ico.appendChild(makeSvg(GEM_ICONS[gem.key] || ICON_CHAT));

    const lbl = document.createElement("span");
    lbl.className = "sb-gem-lbl";
    lbl.textContent = gem.label;

    btn.appendChild(ico);
    btn.appendChild(lbl);

    if (gem.key === data.subjectFocus) {
      const dot = document.createElement("span");
      dot.className = "sb-gem-dot";
      dot.setAttribute("aria-hidden", "true");
      btn.appendChild(dot);
    }

    btn.onclick = () => emit("toggle_gem", gem.key);
    gemsGrid.appendChild(btn);
  }

  // Render Thread List
  const renderThreads = () => {
    const q = (ui.search || "").trim().toLowerCase();
    const subjFilter = ui.subjectFilter || "all";
    const allThreads = ui.data?.conversations || [];
    const filtered = allThreads.filter((t) => {
      const subj = (t.subject || "general").toLowerCase();
      if (subjFilter !== "all") {
        if ((subjFilter === "chemistry" || subjFilter === "biology") && subj === "chem_bio") {
          // legacy combined tag matches Chem/Bio pills
        } else if (subj !== subjFilter) {
          return false;
        }
      }
      if (q && !(t.title || "").toLowerCase().includes(q)) return false;
      return true;
    });

    scrollBox.innerHTML = "";
    searchClear.hidden = !ui.search;

    const hdr = document.createElement("div");
    hdr.className = "sb-sec-hdr";
    const hdrTitle = document.createElement("span");
    hdrTitle.className = "sb-sec-title";
    hdrTitle.textContent = q ? "Search results" : "Recent chats";
    const hdrRight = document.createElement("span");
    hdrRight.style.display = "inline-flex";
    hdrRight.style.alignItems = "center";
    hdrRight.style.gap = "6px";
    const hdrCount = document.createElement("span");
    hdrCount.className = "sb-sec-badge";
    hdrCount.textContent = String(filtered.length);
    hdrRight.appendChild(hdrCount);
    if (allThreads.length > 0) {
      const clearBtn = document.createElement("button");
      clearBtn.type = "button";
      clearBtn.className = "sb-clear-btn";
      clearBtn.title = "Clear all conversation history";
      clearBtn.textContent = "Clear";
      clearBtn.onclick = () => emit("clear_all_request");
      hdrRight.appendChild(clearBtn);
    }
    hdr.appendChild(hdrTitle);
    hdr.appendChild(hdrRight);
    scrollBox.appendChild(hdr);

    if (allThreads.length > 0) {
      const filterBar = document.createElement("div");
      filterBar.className = "sb-filter-pills";
      for (const [fKey, fLabel] of SUBJECT_FILTERS) {
        const fp = document.createElement("button");
        fp.type = "button";
        fp.className = "sb-filter-pill" + (subjFilter === fKey ? " active" : "");
        fp.textContent = fLabel;
        fp.onclick = () => {
          ui.subjectFilter = fKey;
          renderThreads();
        };
        filterBar.appendChild(fp);
      }
      scrollBox.appendChild(filterBar);
    }

    if (filtered.length === 0) {
      const empty = document.createElement("div");
      empty.className = "sb-empty-card";

      const eIco = document.createElement("div");
      eIco.className = "sb-empty-ico";
      eIco.setAttribute("aria-hidden", "true");
      eIco.appendChild(makeSvg(ICON_CHAT));

      const eTitle = document.createElement("div");
      eTitle.className = "sb-empty-t";
      eTitle.textContent = q || subjFilter !== "all" ? "No matching chats" : "No conversations yet";

      const eSub = document.createElement("div");
      eSub.className = "sb-empty-s";
      eSub.textContent = q || subjFilter !== "all"
        ? "Try another keyword or subject filter."
        : "Ask any STEM question or pick a Gem above.";

      empty.appendChild(eIco);
      empty.appendChild(eTitle);
      empty.appendChild(eSub);
      scrollBox.appendChild(empty);
      return;
    }

    const pinned = filtered.filter((t) => t.pinned);
    const recent = filtered.filter((t) => !t.pinned);

    const appendGroup = (groupLabel, list) => {
      if (!list.length) return;
      const grp = document.createElement("div");
      grp.className = "sb-group";

      if (groupLabel) {
        const gHdr = document.createElement("div");
        gHdr.className = "sb-sec-hdr";
        const gTitle = document.createElement("span");
        gTitle.className = "sb-sec-title";
        gTitle.textContent = groupLabel;
        gHdr.appendChild(gTitle);
        grp.appendChild(gHdr);
      }

      for (const conv of list) {
        const isActive = conv.id === ui.data.currentConvId;
        const isEditing = ui.editingConvId === conv.id;
        const row = document.createElement("div");
        row.className = "sb-thread-row" + (isActive ? " active" : "");
        row.setAttribute("role", "button");
        row.tabIndex = 0;

        const rIco = document.createElement("span");
        rIco.className = "sb-thread-ico";
        rIco.setAttribute("aria-hidden", "true");
        rIco.appendChild(makeSvg(conv.pinned ? ICON_PIN : ICON_CHAT));

        row.appendChild(rIco);

        if (isEditing) {
          const inp = document.createElement("input");
          inp.type = "text";
          inp.className = "sb-rename-input";
          inp.value = conv.title || "";
          inp.setAttribute("aria-label", "Rename conversation");
          inp.onclick = (e) => e.stopPropagation();

          const commitRename = () => {
            const nextTitle = (inp.value || "").trim();
            ui.editingConvId = null;
            if (nextTitle && nextTitle !== conv.title) {
              emit("rename_conv", { id: conv.id, title: nextTitle });
            } else {
              renderThreads();
            }
          };

          inp.onkeydown = (e) => {
            e.stopPropagation();
            if (e.key === "Enter") {
              e.preventDefault();
              commitRename();
            } else if (e.key === "Escape") {
              e.preventDefault();
              ui.editingConvId = null;
              renderThreads();
            }
          };

          const saveBtn = document.createElement("button");
          saveBtn.type = "button";
          saveBtn.className = "sb-icon-act pinned";
          saveBtn.title = "Save title";
          saveBtn.appendChild(makeSvg(ICON_CHECK));
          saveBtn.onclick = (e) => {
            e.stopPropagation();
            commitRename();
          };

          row.appendChild(inp);
          row.appendChild(saveBtn);
          setTimeout(() => inp.focus(), 10);
        } else {
          const rTitle = document.createElement("span");
          rTitle.className = "sb-thread-title";
          rTitle.textContent = conv.title || "Untitled STEM chat";
          rTitle.title = conv.title || "Untitled STEM chat";

          const acts = document.createElement("div");
          acts.className = "sb-row-actions";

          const editBtn = document.createElement("button");
          editBtn.type = "button";
          editBtn.className = "sb-icon-act";
          editBtn.title = "Rename chat";
          editBtn.setAttribute("aria-label", "Rename chat");
          editBtn.appendChild(makeSvg(ICON_EDIT));
          editBtn.onclick = (e) => {
            e.stopPropagation();
            ui.editingConvId = conv.id;
            renderThreads();
          };

          const pinBtn = document.createElement("button");
          pinBtn.type = "button";
          pinBtn.className = "sb-icon-act" + (conv.pinned ? " pinned" : "");
          pinBtn.title = conv.pinned ? "Unpin chat" : "Pin chat";
          pinBtn.setAttribute("aria-label", conv.pinned ? "Unpin chat" : "Pin chat");
          pinBtn.appendChild(makeSvg(ICON_PIN));
          pinBtn.onclick = (e) => {
            e.stopPropagation();
            emit("pin_conv", conv.id);
          };

          const delBtn = document.createElement("button");
          delBtn.type = "button";
          delBtn.className = "sb-icon-act del";
          delBtn.title = "Delete chat";
          delBtn.setAttribute("aria-label", "Delete chat");
          delBtn.appendChild(makeSvg(ICON_TRASH));
          delBtn.onclick = (e) => {
            e.stopPropagation();
            emit("delete_conv", conv.id);
          };

          acts.appendChild(editBtn);
          acts.appendChild(pinBtn);
          acts.appendChild(delBtn);

          row.appendChild(rTitle);
          if (conv.subject && conv.subject !== "general" && subjFilter === "all") {
            const sTag = document.createElement("span");
            sTag.className = "sb-subj-tag";
            sTag.textContent = conv.subject === "chemistry" ? "chem" : conv.subject === "biology" ? "bio" : conv.subject;
            row.appendChild(sTag);
          }
          row.appendChild(acts);

          row.onclick = () => emit("select_conv", conv.id);
          row.onkeydown = (e) => {
            if (e.key === "Enter" || e.key === " ") {
              e.preventDefault();
              emit("select_conv", conv.id);
            }
          };
        }

        grp.appendChild(row);
      }
      scrollBox.appendChild(grp);
    };

    if (pinned.length) {
      appendGroup("Pinned", pinned);
      appendGroup(recent.length ? "History" : null, recent);
    } else {
      appendGroup(null, recent);
    }
  };

  if (searchInput.value !== ui.search) {
    searchInput.value = ui.search;
  }
  searchInput.oninput = (e) => {
    ui.search = e.target.value;
    renderThreads();
  };
  searchClear.onclick = () => {
    ui.search = "";
    searchInput.value = "";
    searchInput.focus();
    renderThreads();
  };
  renderThreads();

  // Render Level, Style & Model Controls inside Bottom Drawer
  levelSeg.innerHTML = "";
  for (const lvl of data.levels || []) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "sb-seg-btn" + (lvl.value === data.tutorLevel ? " active" : "");
    b.textContent = lvl.short;
    b.title = lvl.value;
    b.onclick = () => emit("set_level", lvl.value);
    levelSeg.appendChild(b);
  }

  styleSeg.innerHTML = "";
  for (const stItem of data.styles || []) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "sb-seg-btn" + (stItem.value === data.tutorStyle ? " active" : "");
    b.textContent = stItem.short;
    b.title = stItem.value;
    b.onclick = () => emit("set_style", stItem.value);
    styleSeg.appendChild(b);
  }

  const selectedMdl = data.selectedModel || data.activeModel;
  modelSeg.innerHTML = "";
  for (const mdl of data.models || []) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "sb-model-btn" + (mdl.id === selectedMdl ? " active" : "");
    b.textContent = mdl.short;
    b.title = mdl.label;
    b.onclick = () => emit("set_model", mdl.id);
    modelSeg.appendChild(b);
  }

  const activeModelObj = (data.models || []).find((m) => m.id === selectedMdl);
  const modelText = activeModelObj ? (activeModelObj.workspace || activeModelObj.label) : (data.selectedModelLabel || selectedMdl);
  accSummary.textContent = `${modelText} · ${data.tutorLevel}`;

  const hideImgsBtn = root.querySelector("#sb-hide-imgs-btn");
  const hideImgsPill = root.querySelector("#sb-hide-imgs-pill");
  if (hideImgsBtn && hideImgsPill) {
    const isHidden = Boolean(data.hideImages);
    hideImgsBtn.classList.toggle("active", isHidden);
    hideImgsPill.textContent = isHidden ? "On" : "Off";
    hideImgsBtn.onclick = () => emit("set_hide_images", !isHidden);
  }

  const acc = data.account || {};
  if (accAvatar) {
    accAvatar.textContent = acc.initial || "S";
    accAvatar.style.background = acc.signedIn && acc.avatarColor
      ? acc.avatarColor
      : "linear-gradient(135deg, #4285F4, #9B72CB, #38BDF8)";
  }
  if (accName) {
    accName.textContent = acc.signedIn ? (acc.name || "Explorer") : "Student Workspace";
  }
  if (authTitleEl && authSubEl && authPillEl) {
    if (acc.signedIn) {
      authTitleEl.textContent = acc.name || "Signed in";
      authSubEl.textContent = acc.email || "Chat memory synced";
      authPillEl.textContent = "Account";
    } else {
      authTitleEl.textContent = "Sign in to sync memory";
      authSubEl.textContent = "Save chats across devices & sessions";
      authPillEl.textContent = "Sign in";
    }
  }
}
"""


_REGISTERED_BY_REGISTRY: dict[int, object] = {}


def _get_sidebar_component():
    """Register the CCv2 sidebar component once per active Streamlit runtime registry."""
    from streamlit.runtime import Runtime

    reg_id = id(Runtime.instance().bidi_component_registry) if Runtime.exists() else 0
    if reg_id not in _REGISTERED_BY_REGISTRY:
        _REGISTERED_BY_REGISTRY[reg_id] = st.components.v2.component(
            "stem_gemini_sidebar",
            html=_SIDEBAR_HTML,
            css=_SIDEBAR_CSS,
            js=_SIDEBAR_JS,
        )
    return _REGISTERED_BY_REGISTRY[reg_id]


def render_sidebar(sidebar_data: dict):
    """Mount the glassmorphic sidebar component and return its event result."""
    comp = _get_sidebar_component()
    return comp(
        key="stem_gemini_sidebar",
        data=sidebar_data,
        on_action_change=lambda: None,
    )
