"""Server-side authorization shared by the Streamlit entry points."""

import logging
import os
import time

import streamlit as st


def role_for_identity(claims, issuer, admins, viewers, now):
    expiry = claims.get("exp")
    subject = claims.get("sub")
    if (
        not issuer
        or claims.get("iss") != issuer
        or not isinstance(subject, str)
        or not subject
        or type(expiry) not in (int, float)
        or not expiry > now
    ):
        return None
    if subject in admins:
        return "admin"
    if subject in viewers:
        return "viewer"
    return None


def require_access(*, admin_only=False):
    identity = getattr(st, "user", None)
    if not getattr(identity, "is_logged_in", False):
        if st.button("Sign in"):
            try:
                st.login()
            except Exception:
                logging.getLogger(__name__).exception("OIDC login could not start")
                st.error("Sign-in is temporarily unavailable.")
        st.stop()

    admins = set(os.getenv("BMS_ADMIN_SUBJECTS", "").split())
    viewers = set(os.getenv("BMS_VIEWER_SUBJECTS", "").split())
    role = role_for_identity(identity.to_dict(), os.getenv("BMS_OIDC_ISSUER"), admins, viewers, time.time())
    if st.sidebar.button("Sign out"):
        st.session_state.clear()
        st.logout()
        st.stop()
    if not role or (admin_only and role != "admin"):
        st.error("This account does not have access.")
        st.stop()
    return role
