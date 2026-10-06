"""Authentification mono-utilisateur : mot de passe (haché en base, sinon SW_PASSWORD), jetons signés, anti-force brute."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time
from collections import defaultdict, deque

from itsdangerous import BadSignature, URLSafeTimedSerializer

from .db import USER_ID, Database

TOKEN_MAX_AGE = 90 * 86400
PBKDF2_ROUNDS = 390_000
MAX_FAILURES = 5
FAILURE_WINDOW_S = 15 * 60
MIN_PASSWORD_LEN = 10


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PBKDF2_ROUNDS)
    return f"pbkdf2_sha256${PBKDF2_ROUNDS}${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _algo, rounds, salt_b64, dk_b64 = stored.split("$")
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(), base64.b64decode(salt_b64), int(rounds))
        return hmac.compare_digest(dk, base64.b64decode(dk_b64))
    except Exception:
        return False


class Auth:
    """Le mot de passe défini depuis l'app (haché en base) prime sur SW_PASSWORD du fichier .env."""

    def __init__(self, db: Database, env_password: str) -> None:
        self.db = db
        self.env_password = env_password
        self._failures: dict[str, deque[float]] = defaultdict(deque)
        self._load_signer()

    def _load_signer(self) -> None:
        secret = self.db.kv_get("secret_key")
        if not secret:
            secret = secrets.token_urlsafe(32)
            self.db.kv_set("secret_key", secret)
        self.signer = URLSafeTimedSerializer(secret, salt="auth")

    # --- mot de passe -------------------------------------------------------------------------------
    @property
    def stored_hash(self) -> str | None:
        return self.db.kv_get("password_hash")

    @property
    def required(self) -> bool:
        return bool(self.stored_hash or self.env_password)

    @property
    def source(self) -> str:
        return "app" if self.stored_hash else "env" if self.env_password else "none"

    def check_password(self, password: str) -> bool:
        if self.stored_hash:
            return verify_password(password, self.stored_hash)
        if self.env_password:
            return hmac.compare_digest(password.encode(), self.env_password.encode())
        return True

    def set_password(self, new: str) -> None:
        if len(new) < MIN_PASSWORD_LEN:
            raise ValueError(f"Le mot de passe doit faire au moins {MIN_PASSWORD_LEN} caractères.")
        self.db.kv_set("password_hash", hash_password(new))
        self.revoke_all()

    # --- anti force brute ------------------------------------------------------------------------------
    def blocked_for(self, client: str) -> int:
        """Secondes d'attente restantes si ce client a trop échoué récemment, sinon 0."""
        q = self._failures[client]
        now = time.monotonic()
        while q and now - q[0] > FAILURE_WINDOW_S:
            q.popleft()
        return int(FAILURE_WINDOW_S - (now - q[0])) + 1 if len(q) >= MAX_FAILURES else 0

    def record_failure(self, client: str) -> None:
        self._failures[client].append(time.monotonic())

    def clear_failures(self, client: str) -> None:
        self._failures.pop(client, None)

    # --- jetons ------------------------------------------------------------------------------------------
    def issue_token(self) -> str:
        return self.signer.dumps({"u": USER_ID})

    def check_token(self, token: str | None) -> bool:
        if not self.required:
            return True
        if not token:
            return False
        try:
            self.signer.loads(token, max_age=TOKEN_MAX_AGE)
            return True
        except BadSignature:
            return False

    def revoke_all(self) -> None:
        """Change la clé de signature : toutes les sessions ouvertes (téléphone, PC…) sont déconnectées."""
        self.db.kv_set("secret_key", secrets.token_urlsafe(32))
        self._load_signer()
