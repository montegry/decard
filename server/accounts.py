# -*- coding: utf-8 -*-
"""Аккаунты и серверные сессии Decard.

Пароли не сохраняются: PBKDF2-HMAC-SHA256 со случайной солью. Токен входа
случайный, живёт ограниченное время и проверяется сервером при каждом hello.
В БД попадают только хеши паролей и токенов, а не их исходные значения.
"""
from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import sqlite3
import time

LOGIN_RE = re.compile(r"^[A-Za-z0-9_.-]{3,24}$")
PASSWORD_MIN = 6
PASSWORD_MAX = 128
PBKDF2_ITERATIONS = 310_000
SESSION_TTL_SEC = 30 * 24 * 60 * 60

_SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    login        TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    password_salt TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    created_at   INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS account_sessions (
    token_hash TEXT PRIMARY KEY,
    login      TEXT NOT NULL REFERENCES accounts(login) ON DELETE CASCADE,
    expires_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_account_sessions_login
    ON account_sessions(login);
"""


class AuthError(Exception):
    """Ошибка, которую можно безопасно показать пользователю."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def init_accounts(conn: sqlite3.Connection) -> None:
    conn.executescript(_SCHEMA)
    conn.commit()


def normalize_login(value: object) -> str:
    if not isinstance(value, str):
        raise AuthError("bad_login", "логин: 3–24 символа A–Z, цифры, _ . -")
    display = value.strip()
    if not LOGIN_RE.fullmatch(display):
        raise AuthError("bad_login", "логин: 3–24 символа A–Z, цифры, _ . -")
    return display.casefold()


def _password(value: object) -> str:
    if not isinstance(value, str) or not PASSWORD_MIN <= len(value) <= PASSWORD_MAX:
        raise AuthError("bad_password", "пароль: от 6 до 128 символов")
    return value


def _hash_password(password: str, salt: bytes) -> str:
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return digest.hex()


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def _issue_token(conn: sqlite3.Connection, login: str) -> str:
    token = secrets.token_urlsafe(32)
    conn.execute(
        "INSERT INTO account_sessions(token_hash, login, expires_at) VALUES (?, ?, ?)",
        (_token_hash(token), login, int(time.time()) + SESSION_TTL_SEC))
    conn.commit()
    return token


def register(conn: sqlite3.Connection, login_value: object,
             password_value: object) -> tuple[str, str]:
    """Создать аккаунт и вернуть (canonical_login, session_token)."""
    login = normalize_login(login_value)
    password = _password(password_value)
    salt = secrets.token_bytes(16)
    try:
        conn.execute(
            "INSERT INTO accounts(login, display_name, password_salt,"
            " password_hash, created_at) VALUES (?, ?, ?, ?, ?)",
            (login, login_value.strip(), salt.hex(),
             _hash_password(password, salt), int(time.time())))
    except sqlite3.IntegrityError:
        raise AuthError("login_taken", "этот логин уже зарегистрирован") from None
    conn.commit()
    return login, _issue_token(conn, login)


def login(conn: sqlite3.Connection, login_value: object,
          password_value: object) -> tuple[str, str]:
    """Проверить пароль и выдать новую серверную сессию."""
    canonical = normalize_login(login_value)
    password = _password(password_value)
    row = conn.execute(
        "SELECT password_salt, password_hash FROM accounts WHERE login = ?",
        (canonical,)).fetchone()
    if row is None:
        raise AuthError("bad_credentials", "неверный логин или пароль")
    actual = _hash_password(password, bytes.fromhex(row[0]))
    if not hmac.compare_digest(actual, row[1]):
        raise AuthError("bad_credentials", "неверный логин или пароль")
    return canonical, _issue_token(conn, canonical)


def resolve(conn: sqlite3.Connection, token: object) -> str:
    """Вернуть login по действующему токену или отклонить вход."""
    if not isinstance(token, str) or not 20 <= len(token) <= 256:
        raise AuthError("bad_session", "нужен вход в аккаунт")
    row = conn.execute(
        "SELECT login, expires_at FROM account_sessions WHERE token_hash = ?",
        (_token_hash(token),)).fetchone()
    if row is None or row[1] < int(time.time()):
        if row is not None:
            conn.execute("DELETE FROM account_sessions WHERE token_hash = ?",
                         (_token_hash(token),))
            conn.commit()
        raise AuthError("bad_session", "сессия истекла — войдите снова")
    return row[0]


def logout(conn: sqlite3.Connection, token: object) -> None:
    """Отозвать текущую сессию; повторный logout безопасен."""
    if isinstance(token, str) and 20 <= len(token) <= 256:
        conn.execute("DELETE FROM account_sessions WHERE token_hash = ?",
                     (_token_hash(token),))
        conn.commit()
