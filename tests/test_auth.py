"""Authentication (#37): password hashing, login check and signed session token. Pure functions, fictive secrets."""

import base64

import pytest

from app.domain.auth import (
    SESSION_SECONDS,
    check_login,
    hash_password,
    make_session_token,
    read_session_token,
    verify_password,
)

SECRET = "fictive-session-secret-for-tests-only-0123456789"
NOW = 1_800_000_000


# --- Password hashing ---------------------------------------------------------------------------------


def test_hashed_password_verifies():
    stored = hash_password("chêne-massif-49")

    assert verify_password("chêne-massif-49", stored) is True


def test_wrong_password_is_refused():
    stored = hash_password("chêne-massif-49")

    assert verify_password("chene-massif-49", stored) is False
    assert verify_password("", stored) is False


def test_hash_is_salted_and_does_not_contain_the_password():
    first, second = hash_password("chêne-massif-49"), hash_password("chêne-massif-49")

    assert first != second
    assert first.startswith("scrypt$")
    assert "chêne-massif-49" not in first
    assert verify_password("chêne-massif-49", second) is True


def test_empty_password_cannot_be_hashed():
    with pytest.raises(ValueError):
        hash_password("")


@pytest.mark.parametrize("stored", ["", "abc", "scrypt$", "scrypt$16384$8$1$!!$!!", "bcrypt$16384$8$1$c2FsdA$aGFzaA",
                                    "scrypt$abc$8$1$c2FsdA$aGFzaA"])
def test_malformed_stored_hash_is_refused(stored):
    assert verify_password("chêne-massif-49", stored) is False


# --- Login check ----------------------------------------------------------------------------------------


def test_login_with_the_right_user_and_password():
    stored = hash_password("chêne-massif-49")

    assert check_login("bruno", "chêne-massif-49", expected_user="bruno", stored_hash=stored) is True


def test_login_with_a_wrong_user_or_password_is_refused():
    stored = hash_password("chêne-massif-49")

    assert check_login("michel", "chêne-massif-49", expected_user="bruno", stored_hash=stored) is False
    assert check_login("bruno", "pin-des-landes", expected_user="bruno", stored_hash=stored) is False
    assert check_login("", "", expected_user="bruno", stored_hash=stored) is False


@pytest.mark.parametrize("expected_user, stored_hash", [(None, "scrypt$x"), ("bruno", None), ("", "scrypt$x"),
                                                         ("bruno", "")])
def test_login_is_refused_when_the_account_is_not_configured(expected_user, stored_hash):
    # Fail closed: without a configured account, nobody can log in.
    assert check_login("bruno", "chêne-massif-49", expected_user=expected_user, stored_hash=stored_hash) is False


# --- Session token --------------------------------------------------------------------------------------


def test_session_lasts_12_hours():
    assert SESSION_SECONDS == 12 * 3600


def test_token_gives_back_the_user_until_it_expires():
    token = make_session_token("bruno", SECRET, now=NOW)

    assert read_session_token(token, SECRET, now=NOW) == "bruno"
    assert read_session_token(token, SECRET, now=NOW + SESSION_SECONDS - 1) == "bruno"
    assert read_session_token(token, SECRET, now=NOW + SESSION_SECONDS) is None


def test_token_does_not_contain_the_secret():
    assert SECRET not in make_session_token("bruno", SECRET, now=NOW)


def test_token_signed_with_another_secret_is_refused():
    token = make_session_token("bruno", SECRET, now=NOW)

    assert read_session_token(token, "another-fictive-secret-0123456789abcdef", now=NOW) is None


def test_tampered_payload_is_refused():
    token = make_session_token("bruno", SECRET, now=NOW)
    _, signature = token.split(".")
    longer = base64.urlsafe_b64encode(f"bruno|{NOW + 10 * SESSION_SECONDS}".encode()).decode().rstrip("=")

    assert read_session_token(f"{longer}.{signature}", SECRET, now=NOW) is None


def test_tampered_signature_is_refused():
    token = make_session_token("bruno", SECRET, now=NOW)
    payload, signature = token.split(".")
    flipped = ("A" if signature[0] != "A" else "B") + signature[1:]

    assert read_session_token(f"{payload}.{flipped}", SECRET, now=NOW) is None


@pytest.mark.parametrize("token", ["", "abc", "a.b.c", ".", "!!!.???", None])
def test_malformed_token_is_refused(token):
    assert read_session_token(token, SECRET, now=NOW) is None


def test_no_secret_means_no_session():
    token = make_session_token("bruno", SECRET, now=NOW)

    assert read_session_token(token, "", now=NOW) is None
    with pytest.raises(ValueError):
        make_session_token("bruno", "", now=NOW)


def test_token_needs_a_user():
    with pytest.raises(ValueError):
        make_session_token("", SECRET, now=NOW)
