"""Appearance: light/dark theme, desktop/mobile layout, and workspace persistence.

* Light and dark themes are defined in .streamlit/config.toml ([theme.light] / [theme.dark]),
  so every native element (inputs, data grids, menus) switches with them. The in-app
  switch stores the choice where Streamlit keeps it and reloads the page.
* The workspace (companies loaded in this browser tab, current page) is kept in a
  server-side store keyed by a token in the URL (?ws=...), so a theme switch or a page
  refresh never loses unsaved work.
* Layout is "mobile" on phones (detected from the browser's User-Agent) and "desktop"
  otherwise; users can override it in Appearance settings.
"""
from __future__ import annotations

import time
import uuid

import streamlit as st

MOBILE_HINTS = ("iphone", "android", "mobile", "ipod", "windows phone")

PALETTES = {
    "light": {
        "bg": "#FFFFFF", "surface": "#FFFFFF", "surface2": "#F4F6F9", "border": "#E1E6EE", "text": "#1E2A38",
        "muted": "#66758A", "accent": "#1F3A5F", "accent2": "#3C6E9F", "accent_soft": "#EAF0F7",
        "good": "#0A7D2C", "bad": "#C0392B", "warn": "#B7791F",
        "good_bg": "#E8F5EC", "bad_bg": "#FBE9E7", "warn_bg": "#FFF4DE", "info_bg": "#EEF2F7",
        "grid": "#EEF1F5", "axis": "#C9D1DC",
        "hero_a": "#1F3A5F", "hero_b": "#3C6E9F",
        "src_user": "#FFF4DE", "src_calc": "#EAF2FB", "src_ocr": "#F3E8F8",
        "series": ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17"],
        "shadow": "0 1px 2px rgba(16,24,40,.06), 0 4px 14px rgba(16,24,40,.06)",
        "shadow_hover": "0 6px 22px rgba(16,24,40,.12)",
    },
    "dark": {
        "bg": "#0F1621", "surface": "#151E2B", "surface2": "#1B2636", "border": "#2A3747", "text": "#E6EAF0",
        "muted": "#97A3B4", "accent": "#7FB2F0", "accent2": "#5B8FD0", "accent_soft": "#1C2B40",
        "good": "#53C556", "bad": "#FF7A6E", "warn": "#F2B84B",
        "good_bg": "#14301D", "bad_bg": "#3A1C1C", "warn_bg": "#3A2E14", "info_bg": "#1B2636",
        "grid": "#253142", "axis": "#3A4759",
        "hero_a": "#16253A", "hero_b": "#1F4170",
        "src_user": "#3A2E14", "src_calc": "#16304D", "src_ocr": "#33203E",
        "series": ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23"],
        "shadow": "0 1px 2px rgba(0,0,0,.35), 0 4px 14px rgba(0,0,0,.25)",
        "shadow_hover": "0 8px 26px rgba(0,0,0,.45)",
    },
}


# ---------------------------------------------------------------------------
# Mode detection
# ---------------------------------------------------------------------------
def mode() -> str:
    """Active colour mode as reported by the browser ('light' or 'dark')."""
    try:
        t = st.context.theme.type
    except Exception:
        t = None
    return "dark" if t == "dark" else "light"


def palette() -> dict:
    return PALETTES[mode()]


def detected_device() -> str:
    try:
        ua = (st.context.headers.get("User-Agent") or "").lower()
    except Exception:
        ua = ""
    return "mobile" if any(h in ua for h in MOBILE_HINTS) and "ipad" not in ua else "desktop"


def layout() -> str:
    """'mobile' or 'desktop' - the user's override if set, else detected."""
    choice = st.session_state.get("layout_choice", "Auto")
    if choice == "Desktop":
        return "desktop"
    if choice == "Phone":
        return "mobile"
    return detected_device()


def is_mobile() -> bool:
    return layout() == "mobile"


# ---------------------------------------------------------------------------
# Theme switching
# ---------------------------------------------------------------------------
def switch_theme(choice: str):
    """choice: 'Light' | 'Dark' | 'System'. Saves it where Streamlit reads it, then reloads.
    The workspace survives the reload (see restore_workspace)."""
    if choice not in ("Light", "Dark", "System"):
        return
    st.html(
        "<script>(function(){try{"
        "var k='stActiveTheme-'+window.location.pathname+'-v2';"
        f"window.localStorage.setItem(k, JSON.stringify('{choice}'));"
        "}catch(e){} window.location.reload();})();</script>",
        unsafe_allow_javascript=True)


# ---------------------------------------------------------------------------
# Workspace persistence across reloads
# ---------------------------------------------------------------------------
@st.cache_resource
def _store() -> dict:
    return {}


_KEYS = ("companies", "active", "next_key", "page", "statement", "layout_choice", "theme_pref", "flash")
_TTL = 6 * 3600


def restore_workspace():
    """Give this browser tab a workspace token and restore its workspace after a reload."""
    ss = st.session_state
    token = st.query_params.get("ws")
    if not token:
        token = uuid.uuid4().hex[:12]
        st.query_params["ws"] = token
    ss["_ws"] = token
    store = _store()
    now = time.time()
    for k in [k for k, v in store.items() if now - v.get("_t", now) > _TTL]:
        store.pop(k, None)
    if not ss.get("_restored"):
        saved = store.get(token)
        if saved:
            for k in _KEYS:
                if k in saved:
                    ss[k] = saved[k]
        ss["_restored"] = True


def save_workspace():
    ss = st.session_state
    token = ss.get("_ws")
    if token:
        _store()[token] = {**{k: ss[k] for k in _KEYS if k in ss}, "_t": time.time()}
