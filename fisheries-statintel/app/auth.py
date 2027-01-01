import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import smtplib
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from urllib.parse import urlsplit

import requests
from fastapi import Header, HTTPException

from .db import q, transaction

ROLES = ("administrator", "crue", "user")
TOKEN_TTL_SECONDS = 3600
EMAIL_TOKEN_TTL = timedelta(hours=24)
OAUTH_STATE_TTL = timedelta(minutes=10)
LOGIN_CODE_TTL = timedelta(minutes=2)
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _secret():
    value = os.getenv("AUTH_SECRET_KEY", "")
    if len(value) < 32:
        raise HTTPException(
            status_code=503,
            detail="AUTH_SECRET_KEY must contain at least 32 characters",
        )
    return value.encode("utf-8")


def _b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unb64(value):
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def hash_secret(value):
    return hmac.new(_secret(), value.encode("utf-8"), hashlib.sha256).hexdigest()


def hash_password(password):
    if len(password) < 12:
        raise HTTPException(status_code=422, detail="Password must be at least 12 characters")
    salt = secrets.token_bytes(16)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=16384,
        r=8,
        p=1,
        dklen=32,
    )
    return f"scrypt$16384$8$1${_b64(salt)}${_b64(derived)}"


def verify_password(password, encoded):
    try:
        scheme, n, r, p, salt, digest = encoded.split("$")
        if scheme != "scrypt":
            return False
        derived = hashlib.scrypt(
            password.encode("utf-8"),
            salt=_unb64(salt),
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=32,
        )
        return hmac.compare_digest(derived, _unb64(digest))
    except (ValueError, TypeError):
        return False


def create_access_token(user):
    now = int(datetime.now(timezone.utc).timestamp())
    header = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    payload = _b64(
        json.dumps(
            {
                "sub": int(user["user_id"]),
                "email": user["email"],
                "role": user["role"],
                "iat": now,
                "exp": now + TOKEN_TTL_SECONDS,
            },
            separators=(",", ":"),
        ).encode()
    )
    signing_input = f"{header}.{payload}".encode("ascii")
    signature = hmac.new(_secret(), signing_input, hashlib.sha256).digest()
    return f"{header}.{payload}.{_b64(signature)}"


def decode_access_token(token):
    try:
        header, payload, signature = token.split(".")
        signing_input = f"{header}.{payload}".encode("ascii")
        expected = hmac.new(_secret(), signing_input, hashlib.sha256).digest()
        if not hmac.compare_digest(expected, _unb64(signature)):
            raise ValueError("Invalid token signature")
        claims = json.loads(_unb64(payload))
        if claims.get("exp", 0) <= int(datetime.now(timezone.utc).timestamp()):
            raise ValueError("Expired token")
        if claims.get("role") not in ROLES:
            raise ValueError("Invalid role")
        return claims
    except HTTPException:
        raise
    except (ValueError, TypeError, KeyError, json.JSONDecodeError):
        raise HTTPException(status_code=401, detail="Invalid or expired access token")


def current_user(authorization: str = Header(default="")):
    if not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    claims = decode_access_token(authorization[7:])
    rows = q(
        """SELECT user_id,email,role,email_verified,is_active,discord_user_id,
                  forum_approved,display_name
        FROM statintel.auth_users WHERE user_id=%s""",
        (claims["sub"],),
    )
    if not rows:
        raise HTTPException(status_code=401, detail="Account not found")
    user_id, email, role, verified, active, discord_id, forum_approved, display_name = rows[0]
    if not active or not verified or role != claims["role"] or email != claims["email"]:
        raise HTTPException(status_code=401, detail="Account is inactive or access has changed")
    return {
        "user_id": user_id,
        "email": email,
        "role": role,
        "discord_user_id": discord_id,
        "forum_approved": forum_approved,
        "display_name": display_name,
    }


def require_roles(user, *roles):
    if user["role"] not in roles:
        raise HTTPException(status_code=403, detail="Insufficient role")


def require_forum_approval(user):
    if user["role"] != "administrator" and not user.get("forum_approved", False):
        raise HTTPException(
            status_code=403,
            detail="Admin approval is required before posting in the forum",
        )


def normalize_email(email):
    normalized = str(email or "").strip().lower()
    if len(normalized) > 254 or not EMAIL_PATTERN.fullmatch(normalized):
        raise HTTPException(status_code=422, detail="A valid email address is required")
    return normalized


def send_verification_email(email, raw_token):
    host = os.getenv("SMTP_HOST", "")
    sender = os.getenv("SMTP_FROM", "")
    dashboard = os.getenv("AUTH_DASHBOARD_URL", "").rstrip("/")
    if not host or not sender or not dashboard:
        raise HTTPException(
            status_code=503,
            detail="Email verification is not configured; set SMTP and AUTH_DASHBOARD_URL",
        )

    message = EmailMessage()
    message["Subject"] = "Verifikasi akun Fisheries Intelligence"
    message["From"] = sender
    message["To"] = email
    message.set_content(
        "Verifikasi email Anda dengan membuka tautan berikut:\n"
        f"{dashboard}/?verify_email={raw_token}\n\n"
        "Tautan berlaku selama 24 jam. Jika Anda tidak mendaftar, abaikan email ini."
    )

    port = int(os.getenv("SMTP_PORT", "587"))
    username = os.getenv("SMTP_USER", "")
    password = os.getenv("SMTP_PASSWORD", "")
    try:
        if os.getenv("SMTP_USE_SSL", "false").lower() == "true":
            with smtplib.SMTP_SSL(host, port, timeout=20) as client:
                if username:
                    client.login(username, password)
                client.send_message(message)
        else:
            with smtplib.SMTP(host, port, timeout=20) as client:
                client.starttls()
                if username:
                    client.login(username, password)
                client.send_message(message)
    except (OSError, smtplib.SMTPException) as exc:
        raise HTTPException(status_code=502, detail="Could not send verification email") from exc


def send_forum_verification_email(email, raw_token):
    host = os.getenv("SMTP_HOST", "")
    sender = os.getenv("SMTP_FROM", "")
    site_url = _forum_site_url()
    if not host or not sender or not site_url:
        raise HTTPException(
            status_code=503,
            detail="Email verification is not configured; set SMTP and AUTH_DASHBOARD_URL",
        )

    message = EmailMessage()
    message["Subject"] = "Verifikasi pendaftaran Forum Fisheries AI"
    message["From"] = sender
    message["To"] = email
    message.set_content(
        "Verifikasi alamat Gmail Anda untuk melanjutkan pendaftaran forum:\n"
        f"{site_url}/forum.html?verify_email={raw_token}\n\n"
        "Setelah verifikasi, admin akan meninjau pendaftaran Anda. "
        "Jika Anda tidak mendaftar, abaikan email ini."
    )

    port = int(os.getenv("SMTP_PORT", "587"))
    username = os.getenv("SMTP_USER", "")
    password = os.getenv("SMTP_PASSWORD", "")
    try:
        if os.getenv("SMTP_USE_SSL", "false").lower() == "true":
            with smtplib.SMTP_SSL(host, port, timeout=20) as client:
                if username:
                    client.login(username, password)
                client.send_message(message)
        else:
            with smtplib.SMTP(host, port, timeout=20) as client:
                client.starttls()
                if username:
                    client.login(username, password)
                client.send_message(message)
    except (OSError, smtplib.SMTPException) as exc:
        raise HTTPException(status_code=502, detail="Could not send forum verification email") from exc


def send_forum_approval_email(email):
    host = os.getenv("SMTP_HOST", "")
    sender = os.getenv("SMTP_FROM", "")
    site_url = _forum_site_url()
    if not host or not sender or not site_url:
        raise HTTPException(
            status_code=503,
            detail="Forum notification email is not configured",
        )

    message = EmailMessage()
    message["Subject"] = "Pendaftaran forum Fisheries AI disetujui"
    message["From"] = sender
    message["To"] = email
    message.set_content(
        "Pendaftaran forum Anda telah disetujui admin. "
        "Silakan masuk dan mulai berdiskusi:\n"
        f"{site_url}/forum.html"
    )

    port = int(os.getenv("SMTP_PORT", "587"))
    username = os.getenv("SMTP_USER", "")
    password = os.getenv("SMTP_PASSWORD", "")
    try:
        if os.getenv("SMTP_USE_SSL", "false").lower() == "true":
            with smtplib.SMTP_SSL(host, port, timeout=20) as client:
                if username:
                    client.login(username, password)
                client.send_message(message)
        else:
            with smtplib.SMTP(host, port, timeout=20) as client:
                client.starttls()
                if username:
                    client.login(username, password)
                client.send_message(message)
    except (OSError, smtplib.SMTPException) as exc:
        raise HTTPException(status_code=502, detail="Could not send forum approval email") from exc


def _forum_site_url():
    configured_url = os.getenv("AUTH_DASHBOARD_URL", "").rstrip("/")
    parsed = urlsplit(configured_url)
    if parsed.scheme and parsed.netloc:
        return f"{parsed.scheme}://{parsed.netloc}"
    return configured_url


def start_oauth(provider, purpose="login", user_id=None):
    if provider not in ("google", "discord"):
        raise HTTPException(status_code=404, detail="OAuth provider not supported")
    client_id = os.getenv(f"{provider.upper()}_CLIENT_ID", "")
    redirect_uri = os.getenv(f"{provider.upper()}_REDIRECT_URI", "")
    if not client_id or not redirect_uri:
        raise HTTPException(status_code=503, detail=f"{provider.title()} OAuth is not configured")
    if purpose == "link" and not user_id:
        raise HTTPException(status_code=401, detail="Authentication required")

    state = secrets.token_urlsafe(32)
    with transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO statintel.auth_oauth_states
                (state_hash,provider,purpose,user_id,expires_at)
                VALUES (%s,%s,%s,%s,now() + interval '10 minutes')""",
                (hash_secret(state), provider, purpose, user_id),
            )

    if provider == "google":
        endpoint = "https://accounts.google.com/o/oauth2/v2/auth"
        scope = "openid email profile"
    else:
        endpoint = "https://discord.com/oauth2/authorize"
        scope = "identify email"
    from urllib.parse import urlencode

    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": scope,
        "state": state,
    }
    return {"authorization_url": endpoint + "?" + urlencode(params)}


def consume_oauth_state(state, provider):
    with transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """DELETE FROM statintel.auth_oauth_states
                WHERE state_hash=%s AND provider=%s AND expires_at>now()
                RETURNING purpose,user_id""",
                (hash_secret(state), provider),
            )
            row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=400, detail="Invalid or expired OAuth state")
    return row


def oauth_identity(provider, code):
    client_id = os.getenv(f"{provider.upper()}_CLIENT_ID", "")
    client_secret = os.getenv(f"{provider.upper()}_CLIENT_SECRET", "")
    redirect_uri = os.getenv(f"{provider.upper()}_REDIRECT_URI", "")
    if not client_id or not client_secret or not redirect_uri:
        raise HTTPException(status_code=503, detail=f"{provider.title()} OAuth is not configured")

    if provider == "google":
        token_url = "https://oauth2.googleapis.com/token"
        user_url = "https://openidconnect.googleapis.com/v1/userinfo"
    else:
        token_url = "https://discord.com/api/oauth2/token"
        user_url = "https://discord.com/api/users/@me"

    try:
        response = requests.post(
            token_url,
            data={
                "client_id": client_id,
                "client_secret": client_secret,
                "code": code,
                "grant_type": "authorization_code",
                "redirect_uri": redirect_uri,
            },
            timeout=15,
        )
        response.raise_for_status()
        access_token = response.json()["access_token"]
        response = requests.get(
            user_url,
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=15,
        )
        response.raise_for_status()
        profile = response.json()
    except (requests.RequestException, KeyError, ValueError) as exc:
        raise HTTPException(status_code=502, detail=f"{provider.title()} sign-in failed") from exc

    email = normalize_email(profile.get("email"))
    if provider == "google":
        if profile.get("email_verified") is not True:
            raise HTTPException(status_code=403, detail="Google email is not verified")
        return email, str(profile["sub"]), None
    if profile.get("verified") is not True:
        raise HTTPException(status_code=403, detail="Discord email is not verified")
    return email, None, str(profile["id"])


def finish_oauth(provider, purpose, user_id, email, google_sub, discord_id):
    code = secrets.token_urlsafe(32)
    with transaction() as conn:
        with conn.cursor() as cur:
            if purpose == "link":
                cur.execute(
                    "SELECT user_id FROM statintel.auth_users WHERE user_id=%s AND is_active=true",
                    (user_id,),
                )
                if not cur.fetchone():
                    raise HTTPException(status_code=401, detail="Account is unavailable")
                if google_sub:
                    cur.execute(
                        """SELECT user_id FROM statintel.auth_users
                        WHERE google_sub=%s AND user_id<>%s""",
                        (google_sub, user_id),
                    )
                else:
                    cur.execute(
                        """SELECT user_id FROM statintel.auth_users
                        WHERE discord_user_id=%s AND user_id<>%s""",
                        (discord_id, user_id),
                    )
                if cur.fetchone():
                    raise HTTPException(status_code=409, detail="Provider account is linked elsewhere")
                cur.execute(
                    """UPDATE statintel.auth_users SET google_sub=COALESCE(%s,google_sub),
                    discord_user_id=COALESCE(%s,discord_user_id),email_verified=true
                    WHERE user_id=%s RETURNING user_id,email,role,discord_user_id""",
                    (google_sub, discord_id, user_id),
                )
                user = cur.fetchone()
            else:
                cur.execute(
                    """SELECT user_id,email,role,google_sub,discord_user_id
                    FROM statintel.auth_users WHERE email=%s FOR UPDATE""",
                    (email,),
                )
                existing = cur.fetchone()
                if existing:
                    if google_sub and existing[3] not in (None, google_sub):
                        raise HTTPException(status_code=409, detail="Email is linked to another Google account")
                    if discord_id and existing[4] not in (None, discord_id):
                        raise HTTPException(status_code=409, detail="Email is linked to another Discord account")
                    cur.execute(
                        """UPDATE statintel.auth_users SET email_verified=true,
                        google_sub=COALESCE(%s,google_sub),
                        discord_user_id=COALESCE(%s,discord_user_id)
                        WHERE user_id=%s RETURNING user_id,email,role,discord_user_id""",
                        (google_sub, discord_id, existing[0]),
                    )
                    user = cur.fetchone()
                else:
                    cur.execute(
                        """INSERT INTO statintel.auth_users
                        (email,role,email_verified,google_sub,discord_user_id,display_name)
                        VALUES (%s,'user',true,%s,%s,
                                COALESCE(NULLIF(split_part(%s,'@',1),''),'Anggota'))
                        RETURNING user_id,email,role,discord_user_id""",
                        (email, google_sub, discord_id, email),
                    )
                    user = cur.fetchone()

            cur.execute(
                """INSERT INTO statintel.auth_login_codes
                (code_hash,user_id,expires_at)
                VALUES (%s,%s,now() + interval '2 minutes')""",
                (hash_secret(code), user[0]),
            )
    return user, code


def exchange_login_code(code):
    with transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """DELETE FROM statintel.auth_login_codes
                WHERE code_hash=%s AND expires_at>now()
                RETURNING user_id""",
                (hash_secret(code),),
            )
            row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=400, detail="Invalid or expired login code")
    users = q(
        """SELECT user_id,email,role,email_verified,is_active,discord_user_id
        FROM statintel.auth_users WHERE user_id=%s""",
        (row[0],),
    )
    if not users or not users[0][3] or not users[0][4]:
        raise HTTPException(status_code=401, detail="Account is not active and verified")
    user_id, email, role, _, _, discord_id = users[0]
    user = {"user_id": user_id, "email": email, "role": role}
    return {
        "access_token": create_access_token(user),
        "token_type": "bearer",
        "user": {
            "user_id": user_id,
            "email": email,
            "role": role,
            "discord_linked": bool(discord_id),
        },
    }


def sync_discord_role(discord_user_id, role):
    token = os.getenv("DISCORD_BOT_TOKEN", "")
    guild_id = os.getenv("DISCORD_GUILD_ID", "")
    role_ids = {
        name: os.getenv(f"DISCORD_ROLE_{name.upper()}_ID", "")
        for name in ROLES
    }
    if not discord_user_id or not token or not guild_id:
        return "not_configured"
    headers = {"Authorization": f"Bot {token}"}
    guild_url = f"https://discord.com/api/v10/guilds/{guild_id}"
    try:
        if not all(role_ids.values()):
            response = requests.get(f"{guild_url}/roles", headers=headers, timeout=10)
            response.raise_for_status()
            existing = {
                str(item.get("name", "")).casefold(): str(item["id"])
                for item in response.json()
                if item.get("id") and item.get("name")
            }
            for name in ROLES:
                if not role_ids[name]:
                    role_ids[name] = existing.get(name.casefold(), "")
                if not role_ids[name]:
                    response = requests.post(
                        f"{guild_url}/roles",
                        headers=headers,
                        json={
                            "name": name,
                            "permissions": "0",
                            "hoist": False,
                            "mentionable": False,
                        },
                        timeout=10,
                    )
                    response.raise_for_status()
                    role_ids[name] = str(response.json()["id"])
        if len(set(role_ids.values())) != len(ROLES):
            raise HTTPException(
                status_code=503,
                detail="Discord role IDs must refer to three distinct roles",
            )
        base = f"{guild_url}/members/{discord_user_id}/roles"
        response = requests.put(f"{base}/{role_ids[role]}", headers=headers, timeout=10)
        response.raise_for_status()
        for other_role, other_id in role_ids.items():
            if other_role != role:
                response = requests.delete(f"{base}/{other_id}", headers=headers, timeout=10)
                if response.status_code not in (204, 404):
                    response.raise_for_status()
    except requests.RequestException as exc:
        raise HTTPException(
            status_code=502,
            detail="Application role saved, but Discord role synchronization failed",
        ) from exc
    return "synchronized"
