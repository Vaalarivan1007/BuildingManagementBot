"""Username/password sign-in shared by the BMS Streamlit entry points."""

from collections import deque
from getpass import getpass
from hashlib import pbkdf2_hmac
from hmac import compare_digest
from secrets import token_bytes
from threading import Lock
import time

import streamlit as st
from streamlit import errors


SESSION_KEY = "_bms_login"
SESSION_SECONDS = 8 * 60 * 60
ROLES = {"admin", "viewer"}
DUMMY_HASH = "00" * 16 + ":" + "00" * 32


def password_digest(password, salt):
    return pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 600_000)


def valid_password(password, encoded):
    try:
        salt_hex, digest_hex = encoded.split(":")
        salt, expected = bytes.fromhex(salt_hex), bytes.fromhex(digest_hex)
    except (AttributeError, ValueError):
        return False
    return len(salt) == 16 and len(expected) == 32 and compare_digest(
        password_digest(password, salt), expected
    )


@st.cache_resource
def login_attempts():
    return Lock(), deque(maxlen=30)


def allow_attempt():
    lock, attempts = login_attempts()
    with lock:
        now = time.monotonic()
        while attempts and attempts[0] <= now - 60:
            attempts.popleft()
        if len(attempts) == attempts.maxlen:
            return False
        attempts.append(now)
        return True


def require_access(*, admin_only=False):
    try:
        accounts = st.secrets.get("bms_accounts", {})
    except (FileNotFoundError, getattr(errors, "StreamlitSecretNotFoundError", FileNotFoundError)):
        accounts = {}

    session = st.session_state.get(SESSION_KEY)
    if session:
        username, signed_in_hash, expiration = session
        account = accounts.get(username, {})
        role = account.get("role")
        if role in ROLES and time.monotonic() < expiration and account.get("password_hash") == signed_in_hash:
            st.sidebar.markdown(f"👤 Operator: **{username}**")
            if st.sidebar.button("🚪 Log out", use_container_width=True):
                st.session_state.clear()
                st.rerun()
            st.sidebar.divider()
            if admin_only and role != "admin":
                st.error("This account does not have access.")
                st.stop()
            return role
        st.session_state.clear()

    st.markdown("## ⚡ Building Management AI Portal — Login")
    st.caption("Please enter your authorized control room credentials to access the Building Management dashboard.")
    with st.form("bms_sign_in", clear_on_submit=True):
        username = st.text_input("Username", max_chars=128).strip()
        password = st.text_input("Password", type="password", max_chars=256)
        submitted = st.form_submit_button("Log in", use_container_width=True)
    if submitted:
        if not accounts:
            st.error("Sign-in is unavailable. Contact the administrator.")
        elif not allow_attempt():
            st.error("Too many sign-in attempts. Try again in a minute.")
        else:
            account = accounts.get(username, {})
            encoded = account.get("password_hash", DUMMY_HASH)
            if valid_password(password, encoded) and account.get("role") in ROLES:
                st.session_state[SESSION_KEY] = (username, encoded, time.monotonic() + SESSION_SECONDS)
                st.rerun()
            st.error("Invalid username or password.")
    st.stop()


if __name__ == "__main__":
    entered = getpass("Password: ")
    if len(entered) < 12 or len(entered) > 256 or entered != getpass("Confirm password: "):
        raise SystemExit("Enter matching passwords between 12 and 256 characters.")
    salt = token_bytes(16)
    print(f"{salt.hex()}:{password_digest(entered, salt).hex()}")
