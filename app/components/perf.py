"""Utilitaires d'isolation par fragment Streamlit et re-exécution ciblée."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import streamlit as st


def has_streamlit_ctx() -> bool:
    """Retourne True si l'exécution se déroule dans un contexte Streamlit actif."""
    try:
        from streamlit.runtime.scriptrunner_utils.script_run_context import (
            get_script_run_ctx,
        )

        return get_script_run_ctx(suppress_warning=True) is not None
    except Exception:
        return False


def run_fragment(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    """Exécute `fn` dans un `st.fragment` en runtime Streamlit, ou directement en test unitaire."""
    if has_streamlit_ctx() and hasattr(st, "fragment"):
        return st.fragment(fn)(*args, **kwargs)
    return fn(*args, **kwargs)


def rerun_fragment() -> None:
    """Rafraîchit uniquement le fragment actif si supporté, sinon l'application."""
    try:
        st.rerun(scope="fragment")
    except Exception:
        st.rerun()


def rerun_app() -> None:
    """Force un rafraîchissement complet de l'application (ex. navigation entre pages)."""
    try:
        st.rerun(scope="app")
    except Exception:
        st.rerun()
