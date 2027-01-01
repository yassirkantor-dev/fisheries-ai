import hashlib
import json
import math
import os
import re
import secrets
import uuid
from pathlib import Path
from urllib.parse import urlencode, urlparse

import pandas as pd
import requests
from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from .agent import (
    KAGGLE_RESULTS_DIR,
    discover_ckan,
    discover_kaggle,
    discover_kkp,
    discover_web,
    discover_world_bank,
    fail_run,
    finish_run,
    start_run,
)
from .auth import (
    ROLES,
    consume_oauth_state,
    create_access_token,
    current_user,
    exchange_login_code,
    finish_oauth,
    hash_password,
    hash_secret,
    normalize_email,
    oauth_identity,
    require_forum_approval,
    require_roles,
    send_forum_approval_email,
    send_forum_verification_email,
    send_verification_email,
    start_oauth,
    sync_discord_role,
    verify_password,
)
from .data import dataframe_from_json, record_payload
from .db import q, transaction
from .kkp import fetch_kkp_dataset, kkp_data_url, normalize_kkp_response
from .local_files import collect_local_files
from .reporting import generate_public_report, latest_public_report
from .ifrks import IFRKSQuery, run_ifrks_query, run_public_ifrks_query

app = FastAPI(
    title="Fisheries Statistical Intelligence API",
    version="0.2",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)
ARCHIVE = Path(os.getenv("ARCHIVE_DIR", "/app/archive"))
ARCHIVE.mkdir(parents=True, exist_ok=True)
DOWNLOAD_DIR = Path(os.getenv("FISHERIES_DOWNLOAD_DIR", "/app/downloads/raw"))
INCOMING_DIR = Path(os.getenv("FISHERIES_INCOMING_DIR", "/app/incoming"))
OLLAMA = os.getenv("OLLAMA_BASE_URL", "http://host.docker.internal:11434").rstrip("/")
MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5:7b")
SYSTEM_PROMPT = Path(__file__).with_name("system_prompt.md").read_text(encoding="utf-8")


@app.get("/")
def public_root():
    return {
        "service": "Fisheries Statistical Intelligence API",
        "status": "ok",
        "kaggle": {
            "status": "available",
            "integration": "Local Kaggle CLI and token configuration",
            "policy": "Kaggle data is supplementary and requires validation before use",
        },
        "endpoints": {
            "health": "/health",
            "public_summary": "/public/summary",
            "public_observations": "/public/observations",
            "public_site_content": "/public/site-content",
        },
    }


class Registration(BaseModel):
    email: str
    password: str = Field(min_length=12, max_length=1024)


class ForumRegistration(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    phone_number: str = Field(min_length=8, max_length=24)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=12, max_length=1024)


class Login(BaseModel):
    email: str
    password: str = Field(max_length=1024)


class TokenExchange(BaseModel):
    code: str


class Edit(BaseModel):
    payload: dict


class RoleChange(BaseModel):
    role: str


class DiscordIdentity(BaseModel):
    discord_user_id: str = Field(min_length=1, max_length=32)


class DiscordAnalysis(DiscordIdentity):
    prompt: str = Field(min_length=1, max_length=1000)
    dataset_id: int | None = None


class Discovery(BaseModel):
    query: str = Field(default="fisheries", min_length=1, max_length=200)
    limit: int = Field(default=15, ge=1, le=50)


class DiscordSearch(DiscordIdentity):
    query: str = Field(default="capture fisheries", min_length=1, max_length=200)
    limit: int = Field(default=5, ge=1, le=10)


class AutomaticDiscovery(BaseModel):
    query: str = Field(default="fisheries", min_length=1, max_length=200)
    limit: int = Field(default=10, ge=1, le=10)


class AutomaticWebSearch(BaseModel):
    query: str = Field(default="fisheries", min_length=1, max_length=200)
    limit: int = Field(default=3, ge=1, le=5)
    scopes: list[str] = Field(default_factory=list, max_length=7)


class PublicForumThread(BaseModel):
    title: str = Field(min_length=3, max_length=160)
    author_name: str = Field(min_length=2, max_length=80)
    body: str = Field(min_length=3, max_length=3000)


class PublicForumReply(BaseModel):
    author_name: str = Field(min_length=2, max_length=80)
    body: str = Field(min_length=2, max_length=2000)
    discord_reference_id: str | None = Field(default=None, max_length=100)


class KaggleProcessedColumn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    inferred_data_type: str = Field(default="unknown", max_length=100)
    description: str | None = Field(default=None, max_length=1000)
    is_region_field: bool = False
    is_period_field: bool = False
    is_sensitive: bool = False


class KaggleProcessedCandidate(BaseModel):
    dataset_slug: str = Field(min_length=3, max_length=300)
    owner_name: str = Field(min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=500)
    description: str | None = Field(default=None, max_length=5000)
    license_name: str | None = Field(default=None, max_length=200)
    source_url: str = Field(min_length=1, max_length=1000)
    version_number: str = Field(default="unknown", max_length=100)
    search_query: str = Field(min_length=1, max_length=200)
    checksum_sha256: str = Field(min_length=64, max_length=64)
    checksum_scope: str = Field(default="dataset_file", max_length=50)
    source_file_name: str | None = Field(default=None, max_length=255)
    row_count: int = Field(ge=0)
    columns: list[KaggleProcessedColumn] = Field(max_length=100)
    data_rows: list[dict] = Field(max_length=500)
    analysis_summary: dict
    processing: dict


class KaggleReviewDecision(BaseModel):
    relevant: bool
    score: float = Field(ge=0, le=1)
    reason: str = Field(min_length=1, max_length=4000)
    model: str = Field(default="unknown", max_length=100)


class KaggleProcessedSubmission(BaseModel):
    candidate: KaggleProcessedCandidate
    review: KaggleReviewDecision


def _source_request_params(url, fmt):
    if (
        urlparse(url).hostname == "api.worldbank.org"
        and (fmt or "").lower() == "json"
    ):
        return {"per_page": 1000}
    return {}


def _require_auto_ingest_token(authorization):
    expected = os.getenv("AUTO_INGEST_TOKEN", "")
    if len(expected) < 32:
        raise HTTPException(status_code=503, detail="AUTO_INGEST_TOKEN is not configured")
    if (
        not authorization.startswith("Bearer ")
        or not secrets.compare_digest(authorization[7:], expected)
    ):
        raise HTTPException(status_code=401, detail="Invalid automation token")


def _service_or_user(authorization):
    service_token = os.getenv("SERVICE_API_TOKEN", "")
    if (
        service_token
        and authorization.startswith("Bearer ")
        and secrets.compare_digest(authorization[7:], service_token)
    ):
        return {"role": "service", "email": "n8n"}
    return current_user(authorization)


def _verification_email_ready():
    return bool(
        os.getenv("SMTP_HOST")
        and os.getenv("SMTP_FROM")
        and os.getenv("AUTH_DASHBOARD_URL")
    )


def _oauth_callback(provider, code, state):
    purpose, user_id = consume_oauth_state(state, provider)
    email, google_sub, discord_id = oauth_identity(provider, code)
    user, login_code = finish_oauth(
        provider, purpose, user_id, email, google_sub, discord_id
    )
    sync_status = "not_applicable"
    if discord_id:
        try:
            sync_status = sync_discord_role(discord_id, user[2])
        except HTTPException:
            sync_status = "failed"

    dashboard = os.getenv("AUTH_DASHBOARD_URL", "").rstrip("/")
    if provider == "discord":
        dashboard = os.getenv("FISHERIES_SITE_ORIGIN", "https://fisheries-ai.my.id").rstrip("/")
        target = f"{dashboard}/forum.html"
    else:
        if not dashboard:
            raise HTTPException(status_code=503, detail="AUTH_DASHBOARD_URL is not configured")
        target = f"{dashboard}/"
    query = {"login_code": login_code}
    if sync_status in ("failed", "not_configured"):
        query["discord_role_sync"] = sync_status
    separator = "?" if "?" not in target else "&"
    return RedirectResponse(f"{target}{separator}{urlencode(query)}", status_code=303)


def _discord_account(discord_user_id, authorization):
    expected = os.getenv("DISCORD_SERVICE_TOKEN", "")
    if (
        len(expected) < 32
        or not authorization.startswith("Bearer ")
        or not secrets.compare_digest(authorization[7:], expected)
    ):
        raise HTTPException(status_code=401, detail="Invalid Discord service token")
    rows = q(
        """SELECT user_id,email,role,discord_user_id
        FROM statintel.auth_users
        WHERE discord_user_id=%s AND email_verified=true AND is_active=true""",
        (discord_user_id,),
    )
    if not rows:
        raise HTTPException(
            status_code=403,
            detail="Link and verify your Discord account before using bot commands",
        )
    return {
        "user_id": rows[0][0],
        "email": rows[0][1],
        "role": rows[0][2],
        "discord_user_id": rows[0][3],
    }


def _analyze_dataset(prompt, dataset_id):
    context = ""
    if dataset_id is not None:
        meta = q(
            """SELECT title,source_url,validation_status,record_count,metadata
            FROM statintel.datasets WHERE dataset_id=%s""",
            (dataset_id,),
        )
        if not meta:
            raise HTTPException(status_code=404, detail="Dataset not found")
        sample = q(
            """SELECT row_number,payload,data_status,validation_notes
            FROM statintel.records WHERE dataset_id=%s
            ORDER BY row_number LIMIT 15""",
            (dataset_id,),
        )
        context = "Metadata dataset: " + json.dumps(meta[0], default=str)
        context += "\nSampel data: " + json.dumps(sample, default=str)
    try:
        response = requests.post(
            OLLAMA + "/api/chat",
            json={
                "model": MODEL,
                "stream": False,
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": context + "\n\nPertanyaan:\n" + prompt},
                ],
                "options": {"temperature": 0.1, "num_ctx": 4096},
            },
            timeout=180,
        )
        response.raise_for_status()
        answer = response.json()["message"]["content"]
    except (requests.RequestException, KeyError, ValueError) as exc:
        raise HTTPException(status_code=502, detail="AI analysis service unavailable") from exc
    return {"analysis": answer, "model": MODEL}


@app.get("/health")
def health():
    try:
        q("SELECT 1")
        return {"ok": True}
    except Exception:
        return {"ok": False}


@app.get("/public/summary")
def public_summary():
    row = q(
        """SELECT
            (SELECT COUNT(*) FROM statintel.datasets
             WHERE validation_status IN ('VALIDATED','VALIDATED_WITH_WARNINGS')),
            (SELECT COUNT(*) FROM statintel.records AS r
             JOIN statintel.datasets AS d USING (dataset_id)
             WHERE d.validation_status IN ('VALIDATED','VALIDATED_WITH_WARNINGS')),
            (SELECT COUNT(*) FROM statintel.observations AS o
             JOIN statintel.datasets AS d USING (dataset_id)
             WHERE d.validation_status IN ('VALIDATED','VALIDATED_WITH_WARNINGS'))"""
    )[0]
    return {"datasets": row[0], "records": row[1], "observations": row[2]}


@app.get("/public/datasets")
def public_datasets():
    return q(
        """SELECT dataset_id,title,publisher,source_url,format,validation_status,
        record_count,retrieved_at FROM statintel.datasets
        WHERE validation_status IN ('VALIDATED','VALIDATED_WITH_WARNINGS')
        ORDER BY retrieved_at DESC LIMIT 500"""
    )


@app.get("/public/datasets/{did}/records")
def public_records(did: int, limit: int = Query(default=300, ge=1, le=1000)):
    if not q(
        """SELECT 1 FROM statintel.datasets WHERE dataset_id=%s
        AND validation_status IN ('VALIDATED','VALIDATED_WITH_WARNINGS')""",
        (did,),
    ):
        raise HTTPException(status_code=404, detail="Published dataset not found")
    return q(
        """SELECT r.row_number,r.payload,r.data_status
        FROM statintel.records AS r
        JOIN statintel.datasets AS d ON d.dataset_id=r.dataset_id
        WHERE d.dataset_id=%s
          AND d.validation_status IN ('VALIDATED','VALIDATED_WITH_WARNINGS')
        ORDER BY r.row_number LIMIT %s""",
        (did, limit),
    )


@app.get("/public/observations")
def public_observations(
    category: str | None = None,
    limit: int = Query(default=1000, ge=1, le=5000),
):
    conditions = [
        "d.validation_status IN ('VALIDATED','VALIDATED_WITH_WARNINGS')"
    ]
    parameters = []
    if category:
        conditions.append("o.category=%s")
        parameters.append(category)
    return q(
        """SELECT o.dataset_id,d.title,o.source,o.category,o.country,o.region,
                  o.species,o.year,o.period_label,o.metric,o.value,o.unit,
                  o.source_url,o.updated_at
           FROM statintel.observations AS o
           JOIN statintel.datasets AS d USING (dataset_id)
           WHERE """ + " AND ".join(conditions) + """
           ORDER BY o.year DESC NULLS LAST,o.updated_at DESC
           LIMIT %s""",
        tuple(parameters + [limit]),
    )


@app.get("/public/site-content")
def public_site_content(
    content_type: str | None = Query(default=None, max_length=16),
    limit: int = Query(default=100, ge=1, le=200),
):
    allowed_types = {"menu", "topic", "law"}
    if content_type and content_type not in allowed_types:
        raise HTTPException(status_code=400, detail="Jenis konten tidak valid.")

    conditions = ["is_published = TRUE"]
    parameters = []
    if content_type:
        conditions.append("content_type = %s")
        parameters.append(content_type)

    rows = q(
        """SELECT content_type,group_key,title,description,href,sort_order
           FROM statintel.site_content
           WHERE """ + " AND ".join(conditions) + """
           ORDER BY content_type,group_key,sort_order,content_id
           LIMIT %s""",
        tuple(parameters + [limit]),
    )
    fields = ("content_type", "group_key", "title", "description", "href", "sort_order")
    return [dict(zip(fields, row)) for row in rows]


@app.get("/public/ai-report/latest")
def public_ai_report_latest():
    report = latest_public_report()
    if report is None:
        raise HTTPException(status_code=404, detail="Laporan AI belum tersedia.")
    return report


@app.post("/auth/register")
def register(body: Registration):
    if not _verification_email_ready():
        raise HTTPException(
            status_code=503,
            detail="Configure SMTP_HOST, SMTP_FROM and AUTH_DASHBOARD_URL before registration",
        )
    email = normalize_email(body.email)
    password_hash = hash_password(body.password)
    raw_token = secrets.token_urlsafe(32)
    with transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO statintel.auth_users
                (email,password_hash,role,email_verified,verification_token_hash,
                 verification_expires_at)
                VALUES (%s,%s,'user',false,%s,now() + interval '24 hours')
                ON CONFLICT (email) DO UPDATE SET
                    password_hash=EXCLUDED.password_hash,
                    verification_token_hash=EXCLUDED.verification_token_hash,
                    verification_expires_at=EXCLUDED.verification_expires_at,
                    updated_at=now()
                WHERE statintel.auth_users.email_verified=false
                  AND statintel.auth_users.is_active=true
                RETURNING user_id""",
                (email, password_hash, hash_secret(raw_token)),
            )
            created = cur.fetchone()
    if created:
        send_verification_email(email, raw_token)
    return {
        "message": "If this email can be registered, a verification message has been sent."
    }


@app.post("/auth/forum-register")
def forum_register(body: ForumRegistration):
    if not _verification_email_ready():
        raise HTTPException(
            status_code=503,
            detail="Email verification is not configured; forum registration is unavailable",
        )
    email = normalize_email(body.email)
    if not email.endswith("@gmail.com"):
        raise HTTPException(status_code=422, detail="Use a Gmail address for forum registration")
    name = " ".join(body.name.split())
    if not 2 <= len(name) <= 80:
        raise HTTPException(status_code=422, detail="Name must be 2-80 characters")
    phone_number = re.sub(r"[\s()-]", "", body.phone_number)
    if not re.fullmatch(r"\+?[1-9]\d{7,14}", phone_number):
        raise HTTPException(status_code=422, detail="Enter a valid phone number in international format")

    password_hash = hash_password(body.password)
    raw_token = secrets.token_urlsafe(32)
    with transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO statintel.auth_users
                (email,password_hash,role,email_verified,is_active,display_name,
                 phone_number,forum_approved,verification_token_hash,
                 verification_expires_at)
                VALUES (%s,%s,'user',false,true,%s,%s,false,%s,
                        now() + interval '24 hours')
                ON CONFLICT (email) DO UPDATE SET
                    password_hash=CASE
                        WHEN statintel.auth_users.email_verified
                        THEN statintel.auth_users.password_hash
                        ELSE EXCLUDED.password_hash
                    END,
                    display_name=EXCLUDED.display_name,
                    phone_number=EXCLUDED.phone_number,
                    verification_token_hash=CASE
                        WHEN statintel.auth_users.email_verified
                        THEN statintel.auth_users.verification_token_hash
                        ELSE EXCLUDED.verification_token_hash
                    END,
                    verification_expires_at=CASE
                        WHEN statintel.auth_users.email_verified
                        THEN statintel.auth_users.verification_expires_at
                        ELSE EXCLUDED.verification_expires_at
                    END,
                    updated_at=now()
                WHERE statintel.auth_users.is_active=true
                  AND statintel.auth_users.forum_approved=false
                RETURNING email_verified""",
                (email, password_hash, name, phone_number, hash_secret(raw_token)),
            )
            created = cur.fetchone()
    if created and not created[0]:
        send_forum_verification_email(email, raw_token)
    return {
        "message": "If this Gmail can be used, an email was sent when verification is needed."
    }


@app.post("/auth/verify-email")
def verify_email(token: str):
    token_hash = hash_secret(token)
    with transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """UPDATE statintel.auth_users
                SET email_verified=true, verification_token_hash=NULL,
                    verification_expires_at=NULL, updated_at=now()
                WHERE verification_token_hash=%s
                  AND verification_expires_at>now() AND is_active=true
                RETURNING user_id,email,role""",
                (token_hash,),
            )
            row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=400, detail="Invalid or expired verification link")
    return {"verified": True, "email": row[1]}


@app.get("/auth/forum-applications")
def forum_applications(user=Depends(current_user)):
    require_roles(user, "administrator")
    rows = q(
        """SELECT user_id,email,display_name,phone_number,created_at
        FROM statintel.auth_users
        WHERE forum_approved=false AND email_verified=true AND is_active=true
          AND display_name IS NOT NULL
        ORDER BY created_at ASC
        LIMIT 200"""
    )
    fields = ("user_id", "email", "name", "phone_number", "created_at")
    return {"applications": [dict(zip(fields, row)) for row in rows]}


@app.post("/auth/forum-applications/{user_id}/approve")
def approve_forum_application(user_id: int, user=Depends(current_user)):
    require_roles(user, "administrator")
    with transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT email FROM statintel.auth_users
                WHERE user_id=%s AND email_verified=true AND is_active=true
                  AND display_name IS NOT NULL
                FOR UPDATE""",
                (user_id,),
            )
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Verified forum application not found")
            cur.execute(
                """UPDATE statintel.auth_users SET forum_approved=true,updated_at=now()
                WHERE user_id=%s AND forum_approved=false
                RETURNING email""",
                (user_id,),
            )
            approved = cur.fetchone()
            if not approved:
                return {"approved": True, "already_approved": True}
            cur.execute(
                """INSERT INTO statintel.audit_log
                (table_name,record_id,action,before_value,after_value,actor)
                VALUES ('auth_users',%s,'APPROVE_FORUM_MEMBER','{}'::jsonb,
                        %s::jsonb,%s)""",
                (
                    user_id,
                    json.dumps({"forum_approved": True}),
                    user["email"],
                ),
            )
    send_forum_approval_email(approved[0])
    return {"approved": True, "already_approved": False}


@app.post("/auth/login")
def login(body: Login):
    email = normalize_email(body.email)
    rows = q(
        """SELECT user_id,email,password_hash,role,email_verified,is_active
        FROM statintel.auth_users WHERE email=%s""",
        (email,),
    )
    if not rows or not rows[0][2] or not verify_password(body.password, rows[0][2]):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    user_id, address, _, role, verified, active = rows[0]
    if not active:
        raise HTTPException(status_code=403, detail="Account is disabled")
    if not verified:
        raise HTTPException(status_code=403, detail="Verify your email before signing in")
    token = create_access_token({"user_id": user_id, "email": address, "role": role})
    return {"access_token": token, "token_type": "bearer"}


@app.post("/auth/exchange")
def auth_exchange(body: TokenExchange):
    return exchange_login_code(body.code)


@app.get("/auth/me")
def profile(user=Depends(current_user)):
    return {
        "user_id": user["user_id"],
        "email": user["email"],
        "role": user["role"],
        "display_name": user["display_name"],
        "forum_approved": user["forum_approved"],
        "discord_linked": bool(user["discord_user_id"]),
    }


@app.get("/auth/{provider}/start")
def oauth_start(provider: str):
    return start_oauth(provider)


@app.get("/auth/{provider}/link/start")
def oauth_link_start(provider: str, user=Depends(current_user)):
    return start_oauth(provider, purpose="link", user_id=user["user_id"])


@app.get("/auth/{provider}/callback")
def oauth_callback(provider: str, code: str, state: str):
    return _oauth_callback(provider, code, state)


@app.post("/auth/bootstrap-admin")
def bootstrap_admin(email: str, bootstrap_token: str = Header(default="", alias="X-Bootstrap-Token")):
    expected = os.getenv("BOOTSTRAP_ADMIN_TOKEN", "")
    if len(expected) < 32 or not secrets.compare_digest(bootstrap_token, expected):
        raise HTTPException(status_code=403, detail="Invalid bootstrap token")
    address = normalize_email(email)
    with transaction() as conn:
        with conn.cursor() as cur:
            cur.execute("LOCK TABLE statintel.auth_users IN EXCLUSIVE MODE")
            cur.execute(
                "SELECT count(*) FROM statintel.auth_users WHERE role='administrator' AND is_active=true"
            )
            if cur.fetchone()[0]:
                raise HTTPException(status_code=409, detail="An administrator already exists")
            cur.execute(
                """UPDATE statintel.auth_users SET role='administrator',updated_at=now()
                WHERE email=%s AND email_verified=true AND is_active=true
                RETURNING user_id,email,role""",
                (address,),
            )
            user = cur.fetchone()
            if not user:
                raise HTTPException(status_code=404, detail="Verified active account not found")
            cur.execute(
                """INSERT INTO statintel.audit_log
                (table_name,record_id,action,before_value,after_value,actor)
                VALUES ('auth_users',%s,'BOOTSTRAP_ADMIN','{}'::jsonb,%s::jsonb,%s)""",
                (user[0], json.dumps({"role": "administrator"}), address),
            )
    return {"user_id": user[0], "email": user[1], "role": user[2]}


@app.get("/summary")
def summary(user=Depends(current_user)):
    datasets = q("SELECT count(*) FROM statintel.datasets")[0][0]
    records = q("SELECT count(*) FROM statintel.records")[0][0]
    observations = q("SELECT count(*) FROM statintel.observations")[0][0]
    return {
        "datasets": datasets,
        "records": records,
        "observations": observations,
    }


@app.get("/datasets")
def datasets(user=Depends(current_user)):
    return q(
        """SELECT dataset_id,title,source_url,format,validation_status,
        record_count,retrieved_at FROM statintel.datasets
        ORDER BY retrieved_at DESC LIMIT 500"""
    )


@app.get("/observations")
def observations(
    category: str | None = None,
    year: int | None = None,
    limit: int = Query(default=2000, ge=1, le=5000),
    user=Depends(current_user),
):
    conditions = []
    parameters = []
    if category:
        conditions.append("category=%s")
        parameters.append(category)
    if year is not None:
        conditions.append("year=%s")
        parameters.append(year)
    where = " WHERE " + " AND ".join(conditions) if conditions else ""
    return q(
        """SELECT source,category,country,region,species,year,period_label,
                  metric,value,unit,source_url,updated_at
           FROM statintel.observations"""
        + where + " ORDER BY year DESC NULLS LAST,updated_at DESC LIMIT %s",
        tuple(parameters + [limit]),
    )


@app.post("/discovery/run")
def discovery(
    body: Discovery,
    authorization: str = Header(default=""),
):
    actor = _service_or_user(authorization)
    if actor["role"] != "service":
        require_roles(actor, "administrator", "crue")
    try:
        return discover_world_bank(query=body.query.strip(), limit=body.limit)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail="World Bank API unavailable") from exc
    except Exception as exc:
        raise HTTPException(
            status_code=500, detail="World Bank discovery failed; inspect agent_runs"
        ) from exc


@app.post("/discovery/kkp")
def kkp_discovery(
    limit: int = Query(default=100, ge=1, le=100),
    user=Depends(current_user),
):
    require_roles(user, "administrator", "crue")
    try:
        return discover_kkp(limit=limit)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail="KKP catalog unavailable") from exc


def _discover_and_import(query, limit, actor):
    discovery_result = discover_world_bank(query=query.strip(), limit=limit)
    imports = []
    for item in discovery_result["items"]:
        dataset_id = item["dataset_id"]
        rows = q(
            """SELECT source_url,format,validation_status
            FROM statintel.datasets WHERE dataset_id=%s""",
            (dataset_id,),
        )
        if not rows:
            continue
        url, fmt, status = rows[0]
        if status == "PENDING":
            if fmt != "json" or urlparse(url).hostname != "api.worldbank.org":
                imports.append(
                    {
                        "dataset_id": dataset_id,
                        "title": item["title"],
                        "status": "SKIPPED_UNTRUSTED_SOURCE",
                        "records": 0,
                        "action": "skipped",
                    }
                )
                continue
            result = import_data(dataset_id, actor)
            status = result["status"]
            record_count = result.get("records", 0)
            action = "imported"
        else:
            record_count = q(
                "SELECT count(*) FROM statintel.records WHERE dataset_id=%s",
                (dataset_id,),
            )[0][0]
            action = "already_stored"
        imports.append(
            {
                "dataset_id": dataset_id,
                "title": item["title"],
                "status": status,
                "records": record_count,
                "action": action,
            }
        )

    return {
        "run_id": discovery_result["run_id"],
        "discovered": discovery_result["discovered"],
        "catalog_inserted": discovery_result["inserted"],
        "imported": sum(
            item["action"] == "imported"
            and item["status"] in ("VALIDATED", "VALIDATED_WITH_WARNINGS")
            for item in imports
        ),
        "no_data": sum(item["status"] == "NO_DATA" for item in imports),
        "already_stored": sum(
            item["action"] == "already_stored" for item in imports
        ),
        "imports": imports,
    }


@app.post("/automation/world-bank")
def automatic_world_bank_import(
    body: AutomaticDiscovery,
    authorization: str = Header(default=""),
):
    _require_auto_ingest_token(authorization)
    return _discover_and_import(
        body.query, body.limit, {"role": "crue", "email": "automation:worldbank"}
    )


@app.post("/automation/kkp")
def automatic_kkp_import(
    limit: int = Query(default=100, ge=1, le=100),
    authorization: str = Header(default=""),
):
    _require_auto_ingest_token(authorization)
    try:
        discovery_result = discover_kkp(limit=limit)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail="KKP catalog unavailable") from exc

    imports = []
    failures = list(discovery_result["failed_items"])
    actor = {"role": "crue", "email": "automation:kkp"}
    for item in discovery_result["items"]:
        try:
            imports.append(
                _import_kkp_dataset(
                    item["dataset_id"],
                    item["source_url"],
                    item["metadata"],
                    actor,
                )
            )
        except requests.RequestException as exc:
            failures.append({
                "dataset_id": item["dataset_id"],
                "error": f"KKP import request failed: {exc}",
            })
        except (ValueError, LookupError) as exc:
            failures.append({
                "dataset_id": item["dataset_id"],
                "error": str(exc),
            })

    return {
        "status": "PARTIAL" if failures else "SUCCEEDED",
        "discovered": discovery_result["discovered"],
        "imported": len(imports),
        "failed": len(failures),
        "failures": failures,
        "items": imports,
    }


@app.post("/automation/kaggle/discover")
def automatic_kaggle_discovery(
    body: AutomaticDiscovery,
    authorization: str = Header(default=""),
):
    _require_auto_ingest_token(authorization)
    try:
        return discover_kaggle(query=body.query, limit=body.limit)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail="Kaggle catalog unavailable") from exc


def _kaggle_license_is_approved(license_name):
    normalized = re.sub(r"[^a-z0-9]+", "", str(license_name or "").lower())
    return normalized in {
        "cc0publicdomain",
        "publicdomain",
        "ccby40",
        "ccby4",
        "creativecommonsattribution40internationalccby40",
        "ccbysa40",
        "ccbysa4",
        "creativecommonsattributionsharealike40internationalccbysa40",
        "ccby30",
        "ccbysa30",
        "apache20",
        "mit",
        "odcby",
    }


def _kaggle_review_status(candidate, review):
    if not review.relevant or review.score < 0.50:
        return "rejected"
    if (
        review.score < 0.85
        or not _kaggle_license_is_approved(candidate.license_name)
        or candidate.row_count < 1
        or not candidate.data_rows
        or not candidate.columns
    ):
        return "needs_review"
    return "accepted"


def _json_safe(value):
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


@app.post("/automation/kaggle/processed")
def automatic_kaggle_processed(
    body: KaggleProcessedSubmission,
    authorization: str = Header(default=""),
):
    _require_auto_ingest_token(authorization)
    candidate = body.candidate
    review = body.review
    if not re.fullmatch(r"[A-Za-z0-9._-]+/[A-Za-z0-9._-]+", candidate.dataset_slug):
        raise HTTPException(status_code=400, detail="Invalid Kaggle dataset slug")
    expected_url = f"https://www.kaggle.com/datasets/{candidate.dataset_slug}"
    if candidate.source_url.rstrip("/") != expected_url:
        raise HTTPException(status_code=400, detail="Kaggle URL does not match dataset slug")
    if not re.fullmatch(r"[a-fA-F0-9]{64}", candidate.checksum_sha256):
        raise HTTPException(status_code=400, detail="Invalid dataset SHA-256")
    column_names = [column.name.strip() for column in candidate.columns]
    if (
        not column_names
        or any(not name for name in column_names)
        or len(column_names) != len(set(column_names))
    ):
        raise HTTPException(status_code=400, detail="Dataset columns must be unique and non-empty")
    if candidate.row_count < len(candidate.data_rows):
        raise HTTPException(
            status_code=400,
            detail="Processed sample cannot exceed the source row count",
        )

    status = _kaggle_review_status(candidate, review)
    stored_rows = candidate.data_rows if status == "accepted" else []
    document = {
        "candidate": candidate.model_dump(mode="json", exclude={"data_rows"}),
        "review": review.model_dump(mode="json"),
        "status": status,
        "data_rows": stored_rows,
        "saved_at": pd.Timestamp.now(tz="UTC").isoformat(),
    }
    content = json.dumps(
        _json_safe(document),
        ensure_ascii=False,
        indent=2,
        default=str,
        allow_nan=False,
    ).encode("utf-8")
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Processed result exceeds 5 MiB")

    digest = hashlib.sha256(content).hexdigest()
    safe_slug = re.sub(r"[^A-Za-z0-9._-]+", "_", candidate.dataset_slug.replace("/", "__"))
    filename = f"{safe_slug[:160]}__{candidate.checksum_sha256[:12]}__{digest[:8]}.json"
    archive_dir = KAGGLE_RESULTS_DIR / "processed"
    archive_path = archive_dir / filename
    temporary_path = archive_path.with_suffix(".json.tmp")
    archive_dir.mkdir(parents=True, exist_ok=True)
    temporary_path.write_bytes(content)
    temporary_path.replace(archive_path)
    archive_relative_path = f"kaggle/results/processed/{filename}"

    review_report = {
        "decision": status,
        "score": review.score,
        "reason": review.reason,
        "model": review.model,
        "license_approved": _kaggle_license_is_approved(candidate.license_name),
        "source_row_count": candidate.row_count,
        "stored_sample_rows": len(stored_rows),
        "checksum_scope": candidate.checksum_scope,
        "processing": candidate.processing,
        "analysis_summary": candidate.analysis_summary,
    }
    quality_checks = [
        ("sha256", "passed", 0, {"checksum": candidate.checksum_sha256}),
        (
            "relevance",
            "passed" if status == "accepted" else (
                "failed" if status == "rejected" else "warning"
            ),
            0 if status == "accepted" else 1,
            {"score": review.score, "reason": review.reason},
        ),
        (
            "license",
            "passed" if _kaggle_license_is_approved(candidate.license_name) else "warning",
            0 if _kaggle_license_is_approved(candidate.license_name) else 1,
            {"license": candidate.license_name},
        ),
        (
            "sample_rows",
            "passed" if stored_rows else "warning",
            0 if stored_rows else 1,
            {"stored_rows": len(stored_rows), "source_rows": candidate.row_count},
        ),
    ]

    with transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO kaggle_catalog.datasets
                   (dataset_slug,owner_name,title,description,license_name,
                    source_url,version_number,validation_status,metadata,updated_at)
                   VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,now())
                   ON CONFLICT(dataset_slug) DO UPDATE SET
                    owner_name=EXCLUDED.owner_name,title=EXCLUDED.title,
                    description=EXCLUDED.description,
                    license_name=EXCLUDED.license_name,
                    source_url=EXCLUDED.source_url,
                    version_number=EXCLUDED.version_number,
                    validation_status=EXCLUDED.validation_status,
                    metadata=COALESCE(kaggle_catalog.datasets.metadata,'{}'::jsonb)
                             || EXCLUDED.metadata,
                    updated_at=now()
                   RETURNING dataset_id""",
                (
                    candidate.dataset_slug,
                    candidate.owner_name,
                    candidate.title,
                    candidate.description,
                    candidate.license_name,
                    candidate.source_url,
                    candidate.version_number,
                    status,
                    json.dumps({
                        "search_query": candidate.search_query,
                        "checksum_sha256": candidate.checksum_sha256,
                        "checksum_scope": candidate.checksum_scope,
                        "source_file_name": candidate.source_file_name,
                        "analysis_summary": candidate.analysis_summary,
                        "processing": candidate.processing,
                        "review": review_report,
                        "archive_path": archive_relative_path,
                    }, ensure_ascii=False, default=str),
                ),
            )
            kaggle_dataset_id = cur.fetchone()[0]
            cur.execute(
                """INSERT INTO kaggle_catalog.ingestion_runs
                   (dataset_id,source_version,checksum_sha256,row_count,status,
                    validation_report,staging_location,completed_at)
                   VALUES(%s,%s,%s,%s,%s,%s::jsonb,%s,now())
                   RETURNING ingestion_id""",
                (
                    kaggle_dataset_id,
                    candidate.version_number,
                    candidate.checksum_sha256,
                    candidate.row_count,
                    status,
                    json.dumps(review_report, ensure_ascii=False, default=str),
                    archive_relative_path,
                ),
            )
            ingestion_id = cur.fetchone()[0]
            for column in candidate.columns:
                cur.execute(
                    """INSERT INTO kaggle_catalog.dataset_columns
                       (dataset_id,column_name,inferred_data_type,description,
                        is_region_field,is_period_field,is_sensitive)
                       VALUES(%s,%s,%s,%s,%s,%s,%s)
                       ON CONFLICT(dataset_id,column_name) DO UPDATE SET
                        inferred_data_type=EXCLUDED.inferred_data_type,
                        description=EXCLUDED.description,
                        is_region_field=EXCLUDED.is_region_field,
                        is_period_field=EXCLUDED.is_period_field,
                        is_sensitive=EXCLUDED.is_sensitive""",
                    (
                        kaggle_dataset_id,
                        column.name.strip(),
                        column.inferred_data_type,
                        column.description,
                        column.is_region_field,
                        column.is_period_field,
                        column.is_sensitive,
                    ),
                )
            cur.executemany(
                """INSERT INTO kaggle_catalog.data_quality_results
                   (ingestion_id,check_name,check_status,affected_rows,details)
                   VALUES(%s,%s,%s,%s,%s::jsonb)""",
                [
                    (
                        ingestion_id,
                        check_name,
                        check_status,
                        affected_rows,
                        json.dumps(details, ensure_ascii=False, default=str),
                    )
                    for check_name, check_status, affected_rows, details
                    in quality_checks
                ],
            )

            statintel_dataset_id = None
            if status == "accepted":
                cur.execute(
                    """INSERT INTO statintel.sources
                       (source_name,source_type,base_url,enabled)
                       VALUES('Kaggle Reviewed Datasets','API',
                              'https://www.kaggle.com/api/v1/datasets/list',true)
                       ON CONFLICT(source_name,base_url)
                       DO UPDATE SET enabled=true
                       RETURNING source_id"""
                )
                source_id = cur.fetchone()[0]
                cur.execute(
                    """INSERT INTO statintel.datasets
                       (source_id,external_id,title,description,source_url,
                        format,license,publisher,checksum,archive_path,
                        validation_status,record_count,metadata,retrieved_at)
                       VALUES(%s,%s,%s,%s,%s,'kaggle_processed',%s,%s,%s,%s,
                              'KAGGLE_REVIEWED',%s,%s::jsonb,now())
                       ON CONFLICT(source_url) DO UPDATE SET
                        source_id=EXCLUDED.source_id,
                        external_id=EXCLUDED.external_id,
                        title=EXCLUDED.title,description=EXCLUDED.description,
                        format=EXCLUDED.format,license=EXCLUDED.license,
                        publisher=EXCLUDED.publisher,checksum=EXCLUDED.checksum,
                        archive_path=EXCLUDED.archive_path,
                        validation_status='KAGGLE_REVIEWED',
                        record_count=EXCLUDED.record_count,
                        metadata=COALESCE(statintel.datasets.metadata,'{}'::jsonb)
                                 || EXCLUDED.metadata,
                        retrieved_at=now()
                       RETURNING dataset_id""",
                    (
                        source_id,
                        candidate.dataset_slug,
                        candidate.title,
                        candidate.description,
                        candidate.source_url,
                        candidate.license_name,
                        candidate.owner_name,
                        candidate.checksum_sha256,
                        archive_relative_path,
                        len(stored_rows),
                        json.dumps({
                            "kaggle_dataset_id": kaggle_dataset_id,
                            "ingestion_id": ingestion_id,
                            "source_row_count": candidate.row_count,
                            "sample_only": len(stored_rows) < candidate.row_count,
                            "analysis_summary": candidate.analysis_summary,
                            "review": review_report,
                            "processing": candidate.processing,
                        }, ensure_ascii=False, default=str),
                    ),
                )
                statintel_dataset_id = cur.fetchone()[0]
                cur.execute(
                    "DELETE FROM statintel.records WHERE dataset_id=%s",
                    (statintel_dataset_id,),
                )
                validation_notes = json.dumps(
                    {
                        "source": "Kaggle public dataset",
                        "review": review_report,
                        "sample_only": len(stored_rows) < candidate.row_count,
                        "source_row_count": candidate.row_count,
                    },
                    ensure_ascii=False,
                )
                cur.executemany(
                    """INSERT INTO statintel.records
                       (dataset_id,row_number,payload,data_status,validation_notes)
                       VALUES(%s,%s,%s::jsonb,'AI_ENRICHED',%s::jsonb)""",
                    [
                        (
                            statintel_dataset_id,
                            row_number,
                            json.dumps({
                                "data": _json_safe(row),
                                "_metadata": {
                                    "sample_only": len(stored_rows) < candidate.row_count,
                                    "source_row_count": candidate.row_count,
                                    "kaggle_slug": candidate.dataset_slug,
                                },
                            }, ensure_ascii=False, allow_nan=False, default=str),
                            validation_notes,
                        )
                        for row_number, row in enumerate(stored_rows, start=1)
                    ],
                )
                cur.execute(
                    """INSERT INTO statintel.audit_log
                       (table_name,record_id,action,after_value,actor)
                       VALUES('datasets',%s,'KAGGLE_REVIEWED_IMPORT',%s::jsonb,
                              'automation:n8n-kaggle-review')""",
                    (
                        statintel_dataset_id,
                        json.dumps({
                            "checksum": candidate.checksum_sha256,
                            "ingestion_id": ingestion_id,
                            "stored_sample_rows": len(stored_rows),
                            "source_row_count": candidate.row_count,
                            "review_score": review.score,
                            "license": candidate.license_name,
                            "archive_path": archive_relative_path,
                        }, ensure_ascii=False),
                    ),
                )

    return {
        "status": status,
        "dataset_slug": candidate.dataset_slug,
        "kaggle_dataset_id": kaggle_dataset_id,
        "ingestion_id": ingestion_id,
        "statintel_dataset_id": statintel_dataset_id,
        "source_rows": candidate.row_count,
        "stored_sample_rows": len(stored_rows),
        "archive_file": archive_relative_path,
        "review_score": review.score,
        "license_approved": _kaggle_license_is_approved(candidate.license_name),
    }


@app.post("/automation/web-search/discover")
def automatic_web_search(
    body: AutomaticWebSearch,
    authorization: str = Header(default=""),
):
    _require_auto_ingest_token(authorization)
    try:
        return discover_web(
            query=body.query,
            limit=body.limit,
            scopes=body.scopes or None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (requests.RequestException, RuntimeError) as exc:
        raise HTTPException(
            status_code=502,
            detail="SearXNG search unavailable; inspect agent_runs",
        ) from exc


@app.post("/automation/ifrks/query")
def automatic_ifrks_query(
    body: IFRKSQuery,
    authorization: str = Header(default=""),
):
    _require_auto_ingest_token(authorization)
    try:
        return run_ifrks_query(body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (RuntimeError, requests.RequestException) as exc:
        raise HTTPException(
            status_code=502,
            detail="IFRKS orchestration service unavailable",
        ) from exc


@app.post("/public/ifrks/query")
def public_ifrks_query(body: IFRKSQuery):
    try:
        return run_public_ifrks_query(body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (RuntimeError, requests.RequestException) as exc:
        raise HTTPException(
            status_code=502,
            detail="Pencarian AI publik sementara tidak tersedia.",
        ) from exc


def _discord_forum_bridge(kind, title, author, body, thread_id=None):
    webhook = os.getenv("DISCORD_FORUM_WEBHOOK_URL", "").strip()
    if not webhook:
        return None
    def _sanitize_discord_mentions(value):
        text = str(value or "")
        text = text.replace("@everyone", "@ everyone")
        text = text.replace("@here", "@ here")
        text = text.replace("<@", "< @")
        text = text.replace("<#", "< #")
        return text[:1900]

    content = (
        f"**Forum Fisheries Intelligence — {kind}**\n"
        f"**Judul:** {_sanitize_discord_mentions(title)}\n"
        f"**Penulis:** {_sanitize_discord_mentions(author)}\n"
        f"{_sanitize_discord_mentions(body)}"
    )
    try:
        response = requests.post(
            webhook,
            json={
                "content": content,
                "allowed_mentions": {"parse": []},
            },
            timeout=8,
        )
        response.raise_for_status()
        payload = response.json()
        return str(payload.get("id") or "") or None
    except (requests.RequestException, ValueError):
        return None


@app.get("/public/forum/threads")
def public_forum_threads():
    rows = q(
        """
        SELECT COALESCE(jsonb_agg(
            jsonb_build_object(
                'thread_id', t.thread_id,
                'title', t.title,
                'author_name', t.author_name,
                'body', t.body,
                'created_at', t.created_at,
                'replies', COALESCE((
                    SELECT jsonb_agg(
                        jsonb_build_object(
                            'reply_id', r.reply_id,
                            'author_name', r.author_name,
                            'body', r.body,
                            'created_at', r.created_at
                        )
                        ORDER BY r.created_at ASC
                    )
                    FROM fisheries_knowledge.forum_replies r
                    WHERE r.thread_id = t.thread_id
                      AND r.status = 'published'
                ), '[]'::jsonb)
            )
            ORDER BY t.created_at DESC
        ), '[]'::jsonb)
        FROM fisheries_knowledge.forum_threads t
        WHERE t.status = 'published'
        """,
    )
    value = rows[0][0] if rows else []
    if isinstance(value, str):
        value = json.loads(value)
    return {"threads": value or []}


@app.post("/public/forum/threads")
def public_forum_create_thread(
    body: PublicForumThread,
    user=Depends(current_user),
):
    require_forum_approval(user)
    title = " ".join(body.title.split())
    author = " ".join((user["display_name"] or body.author_name).split())
    text = " ".join(body.body.split())
    discord_id = _discord_forum_bridge(
        "Topik Baru",
        title,
        author,
        text,
    )
    with transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO fisheries_knowledge.forum_threads
                (title, author_name, body, discord_message_id)
                VALUES (%s, %s, %s, %s)
                RETURNING thread_id
                """,
                (title, author, text, discord_id),
            )
            thread_id = str(cur.fetchone()[0])
    return {"status": "success", "thread_id": thread_id}


@app.post("/public/forum/threads/{thread_id}/replies")
def public_forum_create_reply(
    thread_id: str,
    body: PublicForumReply,
    user=Depends(current_user),
):
    require_forum_approval(user)
    try:
        uuid.UUID(thread_id)
    except (ValueError, AttributeError):
        raise HTTPException(status_code=400, detail="ID topik forum tidak valid.")
    author = " ".join((user["display_name"] or body.author_name).split())
    text = " ".join(body.body.split())
    title_row = q(
        """
        SELECT title FROM fisheries_knowledge.forum_threads
        WHERE thread_id = %s::uuid AND status = 'published'
        """,
        (thread_id,),
    )
    if not title_row:
        raise HTTPException(status_code=404, detail="Topik forum tidak ditemukan.")
    discord_id = _discord_forum_bridge(
        "Balasan",
        str(title_row[0][0]),
        author,
        text,
        thread_id,
    )
    with transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO fisheries_knowledge.forum_replies
                (thread_id, author_name, body, discord_message_id)
                VALUES (%s::uuid, %s, %s, %s)
                RETURNING reply_id
                """,
                (thread_id, author, text, discord_id),
            )
            reply_id = str(cur.fetchone()[0])
    return {"status": "success", "reply_id": reply_id}


def _discord_service_authorized(authorization):
    service_token = os.getenv("SERVICE_API_TOKEN", "") or os.getenv("DISCORD_SERVICE_TOKEN", "")
    return (
        len(service_token) >= 32
        and authorization.startswith("Bearer ")
        and secrets.compare_digest(authorization[7:], service_token)
    )


@app.get("/public/forum/discord/outbound")
def public_forum_discord_outbound(authorization: str = Header(default="")):
    if not _discord_service_authorized(authorization):
        raise HTTPException(status_code=401, detail="Discord service authentication required.")
    threads = q(
        """
        SELECT thread_id::text,title,author_name,body,created_at
        FROM fisheries_knowledge.forum_threads
        WHERE status='published' AND discord_message_id IS NULL
        ORDER BY created_at ASC
        LIMIT 20
        """
    )
    replies = q(
        """
        SELECT r.reply_id::text,r.thread_id::text,r.author_name,r.body,r.created_at,
               t.discord_message_id
        FROM fisheries_knowledge.forum_replies r
        JOIN fisheries_knowledge.forum_threads t ON t.thread_id=r.thread_id
        WHERE r.status='published'
          AND r.discord_message_id IS NULL
          AND t.discord_message_id IS NOT NULL
        ORDER BY r.created_at ASC
        LIMIT 20
        """
    )
    return {
        "threads": [
            {
                "id": str(row[0]),
                "title": row[1],
                "author_name": row[2],
                "body": row[3],
                "created_at": str(row[4]),
                "parent_discord_message_id": row[5],
            }
            for row in threads
        ],
        "replies": [
            {
                "id": str(row[0]),
                "thread_id": str(row[1]),
                "author_name": row[2],
                "body": row[3],
                "created_at": str(row[4]),
            }
            for row in replies
        ],
    }


@app.post("/public/forum/discord/mark")
def public_forum_discord_mark(
    payload: dict,
    authorization: str = Header(default=""),
):
    if not _discord_service_authorized(authorization):
        raise HTTPException(status_code=401, detail="Discord service authentication required.")
    kind = payload.get("kind")
    record_id = str(payload.get("id") or "")
    discord_message_id = str(payload.get("discord_message_id") or "")
    if kind not in {"thread", "reply"} or not record_id or not discord_message_id:
        raise HTTPException(status_code=400, detail="Invalid bridge record.")
    table = (
        "fisheries_knowledge.forum_threads"
        if kind == "thread"
        else "fisheries_knowledge.forum_replies"
    )
    id_column = "thread_id" if kind == "thread" else "reply_id"
    with transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"UPDATE {table} SET discord_message_id=%s "
                f"WHERE {id_column}=%s::uuid",
                (discord_message_id, record_id),
            )
    return {"status": "success"}


@app.post("/public/forum/discord/import")
def public_forum_import_discord(
    body: PublicForumThread,
    authorization: str = Header(default=""),
    x_discord_message_id: str = Header(default=""),
):
    service_token = os.getenv("SERVICE_API_TOKEN", "") or os.getenv("DISCORD_SERVICE_TOKEN", "")
    if (
        len(service_token) < 32
        or not authorization.startswith("Bearer ")
        or not secrets.compare_digest(authorization[7:], service_token)
    ):
        raise HTTPException(status_code=401, detail="Discord service authentication required.")
    if not x_discord_message_id or len(x_discord_message_id) > 100:
        raise HTTPException(status_code=400, detail="Discord message ID is required.")

    existing = q(
        """
        SELECT thread_id FROM fisheries_knowledge.forum_threads
        WHERE discord_message_id = %s
        LIMIT 1
        """,
        (x_discord_message_id,),
    )
    if existing:
        return {"status": "duplicate", "thread_id": str(existing[0][0])}

    discord_id = str(x_discord_message_id)
    title = " ".join(body.title.split())
    author = " ".join(body.author_name.split())
    text = " ".join(body.body.split())
    with transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO fisheries_knowledge.forum_threads
                (title, author_name, body, discord_message_id)
                VALUES (%s, %s, %s, %s)
                RETURNING thread_id
                """,
                (title, author, text, discord_id),
            )
            thread_id = str(cur.fetchone()[0])
    return {"status": "success", "thread_id": thread_id}


@app.post("/public/forum/discord/import-reply")
def public_forum_import_discord_reply(
    body: PublicForumThread,
    authorization: str = Header(default=""),
    x_discord_message_id: str = Header(default=""),
    x_discord_reference_id: str = Header(default=""),
):
    service_token = os.getenv("SERVICE_API_TOKEN", "") or os.getenv("DISCORD_SERVICE_TOKEN", "")
    if (
        len(service_token) < 32
        or not authorization.startswith("Bearer ")
        or not secrets.compare_digest(authorization[7:], service_token)
    ):
        raise HTTPException(status_code=401, detail="Discord service authentication required.")
    if not x_discord_message_id or len(x_discord_message_id) > 100:
        raise HTTPException(status_code=400, detail="Discord message ID is required.")
    if not x_discord_reference_id or len(x_discord_reference_id) > 100:
        raise HTTPException(status_code=400, detail="Discord reference ID is required.")

    existing_reply = q(
        """
        SELECT reply_id FROM fisheries_knowledge.forum_replies
        WHERE discord_message_id = %s
        LIMIT 1
        """,
        (x_discord_message_id,),
    )
    if existing_reply:
        return {"status": "duplicate", "reply_id": str(existing_reply[0][0])}

    thread = q(
        """
        SELECT thread_id FROM fisheries_knowledge.forum_threads
        WHERE discord_message_id = %s
        LIMIT 1
        """,
        (x_discord_reference_id,),
    )
    if not thread:
        thread = q(
            """
            SELECT reply_id FROM fisheries_knowledge.forum_replies
            WHERE discord_message_id = %s
            LIMIT 1
            """,
            (x_discord_reference_id,),
        )
        if thread:
            parent = q(
                """
                SELECT thread_id FROM fisheries_knowledge.forum_replies
                WHERE reply_id = %s
                LIMIT 1
                """,
                (thread[0][0],),
            )
            thread = parent
    if not thread:
        raise HTTPException(
            status_code=404,
            detail="Discord reference is not linked to a forum thread.",
        )

    author = " ".join(body.author_name.split())
    text = " ".join(body.body.split())
    with transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO fisheries_knowledge.forum_replies
                (thread_id, author_name, body, discord_message_id)
                VALUES (%s, %s, %s, %s)
                RETURNING reply_id
                """,
                (thread[0][0], author, text, str(x_discord_message_id)),
            )
            reply_id = str(cur.fetchone()[0])
    return {"status": "success", "reply_id": reply_id}


@app.post("/automation/local-files/snapshot")
def automatic_local_file_snapshot(
    authorization: str = Header(default=""),
):
    _require_auto_ingest_token(authorization)
    run_id = start_run(
        "LOCAL_FILE_SNAPSHOT",
        {"sources": ["data_raw", "incoming"]},
    )
    try:
        snapshot = collect_local_files(DOWNLOAD_DIR, INCOMING_DIR)
    except (OSError, ValueError) as exc:
        fail_run(run_id, exc)
        raise HTTPException(
            status_code=503,
            detail="A configured local data folder is unavailable.",
        ) from exc

    manifest = {
        key: value
        for key, value in snapshot.items()
        if key != "files"
    }
    manifest["files"] = [
        {
            key: value
            for key, value in file.items()
            if key != "sample_rows"
        }
        for file in snapshot["files"]
    ]
    status = (
        "PARTIAL"
        if snapshot["file_errors"] or snapshot["truncated_files"]
        else "SUCCEEDED"
    )
    finish_run(run_id, {"status": status, **manifest})
    return {"run_id": run_id, "status": status, **snapshot}


@app.post("/discovery/ckan")
def ckan(
    base_url: str,
    qtext: str = "fisheries",
    limit: int = 10,
    user=Depends(current_user),
):
    require_roles(user, "administrator", "crue")
    try:
        return discover_ckan(base_url=base_url, query=qtext, limit=limit)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail="CKAN API unavailable") from exc


def _import_kkp_dataset(did, source_url, metadata, actor):
    item_id = metadata.get("item_id") if isinstance(metadata, dict) else None
    try:
        item_id = int(item_id)
    except (TypeError, ValueError) as exc:
        raise ValueError("KKP dataset is missing its official item ID") from exc

    if source_url != kkp_data_url(item_id):
        raise ValueError("KKP dataset URL does not match its official item ID")

    payload, content = fetch_kkp_dataset(item_id)
    observations = normalize_kkp_response(
        payload,
        dataset_id=did,
        item_id=item_id,
        source_url=source_url,
    )
    raw_rows = payload.get("matrix_rows")
    if raw_rows is None:
        raw_rows = payload.get("rows")
    if not isinstance(raw_rows, list) or not raw_rows:
        raise ValueError("KKP response contains no raw rows")

    checksum = hashlib.sha256(content).hexdigest()
    folder = ARCHIVE / str(did)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"raw_{checksum[:16]}.json"
    path.write_bytes(content)
    duplicate_count = len(raw_rows) - len({
        json.dumps(row, sort_keys=True, ensure_ascii=False, default=str)
        for row in raw_rows
    })
    status = "VALIDATED_WITH_WARNINGS" if duplicate_count else "VALIDATED"
    source_item = payload["item"]

    with transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT dataset_id FROM statintel.datasets WHERE dataset_id=%s FOR UPDATE",
                (did,),
            )
            if not cur.fetchone():
                raise LookupError("Dataset not found")
            cur.execute("DELETE FROM statintel.records WHERE dataset_id=%s", (did,))
            cur.execute(
                "DELETE FROM statintel.observations WHERE dataset_id=%s",
                (did,),
            )
            cur.executemany(
                """INSERT INTO statintel.records
                (dataset_id,row_number,payload,data_status)
                VALUES(%s,%s,%s::jsonb,'OBSERVED')""",
                [
                    (
                        did,
                        index,
                        json.dumps(row, ensure_ascii=False, default=str),
                    )
                    for index, row in enumerate(raw_rows, start=1)
                ],
            )
            cur.executemany(
                """INSERT INTO statintel.observations
                (dataset_id,source,category,country,region,species,year,
                 period_label,metric,value,unit,source_url,dimensions,natural_key)
                VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s)""",
                [
                    (
                        did,
                        observation["source"],
                        observation["category"],
                        observation["country"],
                        observation["region"],
                        observation["species"],
                        observation["year"],
                        observation["period_label"],
                        observation["metric"],
                        observation["value"],
                        observation["unit"],
                        observation["source_url"],
                        json.dumps(
                            observation["dimensions"],
                            ensure_ascii=False,
                        ),
                        observation["natural_key"],
                    )
                    for observation in observations
                ],
            )
            cur.execute(
                """UPDATE statintel.datasets
                SET title=%s,description=%s,checksum=%s,archive_path=%s,
                    validation_status=%s,record_count=%s,retrieved_at=now(),
                    metadata=COALESCE(metadata,'{}'::jsonb) || %s::jsonb
                WHERE dataset_id=%s""",
                (
                    source_item.get("judul") or "",
                    source_item.get("deskripsi"),
                    checksum,
                    str(path),
                    status,
                    len(raw_rows),
                    json.dumps({
                        "year": source_item.get("tahun"),
                        "published_at": source_item.get("tanggal"),
                        "subject": source_item.get("subjek"),
                    }, ensure_ascii=False),
                    did,
                ),
            )
            cur.execute(
                """INSERT INTO statintel.audit_log
                (table_name,record_id,action,after_value,actor)
                VALUES('datasets',%s,'IMPORT',%s::jsonb,%s)""",
                (
                    did,
                    json.dumps({
                        "source": "KKP",
                        "checksum": checksum,
                        "validation_status": status,
                        "record_count": len(raw_rows),
                        "observation_count": len(observations),
                    }),
                    actor["email"],
                ),
            )

    return {
        "status": status,
        "dataset_id": did,
        "records": len(raw_rows),
        "observations": len(observations),
        "duplicate_rows": duplicate_count,
        "checksum": checksum,
    }


def _create_public_report():
    try:
        return generate_public_report(MODEL, OLLAMA)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.post("/automation/public-report/generate")
def automatic_public_report(authorization: str = Header(default="")):
    _require_auto_ingest_token(authorization)
    return _create_public_report()


@app.post("/admin/public-report/refresh")
def refresh_public_report(user=Depends(current_user)):
    require_roles(user, "administrator", "crue")
    imports = []
    for item_id in (1, 2):
        source_url = kkp_data_url(item_id)
        datasets = q(
            """SELECT dataset_id,metadata FROM statintel.datasets
            WHERE source_url=%s
              AND validation_status IN ('VALIDATED','VALIDATED_WITH_WARNINGS')""",
            (source_url,),
        )
        if not datasets:
            raise HTTPException(
                status_code=409,
                detail="Jalankan discovery KKP sebelum memperbarui laporan publik.",
            )
        try:
            result = _import_kkp_dataset(
                datasets[0][0],
                source_url,
                datasets[0][1] or {},
                {"email": user["email"]},
            )
        except requests.RequestException as exc:
            raise HTTPException(
                status_code=502,
                detail=f"Sumber KKP item {item_id} tidak dapat diperbarui.",
            ) from exc
        except ValueError as exc:
            raise HTTPException(
                status_code=502,
                detail=f"Respons KKP item {item_id} tidak valid.",
            ) from exc
        imports.append(result)
    return {"imports": imports, "report": _create_public_report()}


@app.post("/datasets/{did}/import")
def import_data(did: int, user=Depends(current_user)):
    require_roles(user, "administrator", "crue")
    rows = q(
        "SELECT source_url,format,metadata FROM statintel.datasets WHERE dataset_id=%s",
        (did,),
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Dataset not found")

    url, fmt, metadata = rows[0]
    if isinstance(metadata, dict) and metadata.get("adapter") == "kkp":
        try:
            return _import_kkp_dataset(did, url, metadata, user)
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except requests.RequestException as exc:
            raise HTTPException(
                status_code=502,
                detail="KKP data endpoint unavailable; existing records were preserved",
            ) from exc

    try:
        response = requests.get(
            url, params=_source_request_params(url, fmt), timeout=60
        )
        response.raise_for_status()
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail="Dataset source unavailable") from exc
    content = response.content
    checksum = hashlib.sha256(content).hexdigest()
    ext = (fmt or url.split("?")[0].split(".")[-1]).lower()
    ext = ext if ext in ("csv", "xlsx", "xls", "json") else "bin"
    folder = ARCHIVE / str(did)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"raw_{checksum[:16]}.{ext}"
    path.write_bytes(content)

    try:
        if ext == "csv":
            frame = pd.read_csv(path)
        elif ext in ("xlsx", "xls"):
            frame = pd.read_excel(path)
        elif ext == "json":
            frame = dataframe_from_json(content)
        else:
            with transaction() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """UPDATE statintel.datasets SET checksum=%s,archive_path=%s,
                        validation_status='ARCHIVED_ONLY',retrieved_at=now()
                        WHERE dataset_id=%s""",
                        (checksum, str(path), did),
                    )
            return {"status": "ARCHIVED_ONLY", "checksum": checksum}
    except (ValueError, UnicodeDecodeError, pd.errors.ParserError) as exc:
        raise HTTPException(status_code=422, detail="Dataset could not be parsed") from exc

    if frame.empty:
        if urlparse(url).hostname == "api.worldbank.org" and ext == "json":
            with transaction() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT count(*) FROM statintel.records WHERE dataset_id=%s",
                        (did,),
                    )
                    existing_records = cur.fetchone()[0]
                    cur.execute(
                        """UPDATE statintel.datasets SET checksum=%s,archive_path=%s,
                        validation_status='NO_DATA',record_count=%s,retrieved_at=now()
                        WHERE dataset_id=%s""",
                        (checksum, str(path), existing_records, did),
                    )
                    cur.execute(
                        """INSERT INTO statintel.audit_log
                        (table_name,record_id,action,after_value,actor)
                        VALUES('datasets',%s,'IMPORT_NO_DATA',%s::jsonb,%s)""",
                        (
                            did,
                            json.dumps(
                                {
                                    "checksum": checksum,
                                    "validation_status": "NO_DATA",
                                    "preserved_record_count": existing_records,
                                }
                            ),
                            user["email"],
                        ),
                    )
            return {"status": "NO_DATA", "records": existing_records}
        raise HTTPException(status_code=422, detail="Empty dataset; old records preserved")
    duplicate_count = int(frame.duplicated().sum())
    status = "VALIDATED_WITH_WARNINGS" if duplicate_count else "VALIDATED"

    with transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT dataset_id FROM statintel.datasets WHERE dataset_id=%s FOR UPDATE",
                (did,),
            )
            if not cur.fetchone():
                raise HTTPException(status_code=404, detail="Dataset not found")
            cur.execute("DELETE FROM statintel.records WHERE dataset_id=%s", (did,))
            cur.executemany(
                """INSERT INTO statintel.records
                (dataset_id,row_number,payload,data_status)
                VALUES(%s,%s,%s::jsonb,'OBSERVED')""",
                [
                    (
                        did,
                        int(index) + 1,
                        json.dumps(record_payload(row.to_dict()), default=str),
                    )
                    for index, row in frame.iterrows()
                ],
            )
            cur.execute(
                """UPDATE statintel.datasets SET checksum=%s,archive_path=%s,
                validation_status=%s,record_count=%s,retrieved_at=now()
                WHERE dataset_id=%s""",
                (checksum, str(path), status, len(frame), did),
            )
            cur.execute(
                """INSERT INTO statintel.audit_log
                (table_name,record_id,action,after_value,actor)
                VALUES('datasets',%s,'IMPORT',%s::jsonb,%s)""",
                (
                    did,
                    json.dumps(
                        {
                            "checksum": checksum,
                            "validation_status": status,
                            "record_count": len(frame),
                        }
                    ),
                    user["email"],
                ),
            )
    return {
        "status": status,
        "records": len(frame),
        "duplicate_rows": duplicate_count,
        "checksum": checksum,
    }


@app.get("/datasets/{did}/records")
def records(
    did: int,
    limit: int = 300,
    user=Depends(current_user),
):
    if not q("SELECT 1 FROM statintel.datasets WHERE dataset_id=%s", (did,)):
        raise HTTPException(status_code=404, detail="Dataset not found")
    return q(
        """SELECT record_id,row_number,payload,data_status
        FROM statintel.records WHERE dataset_id=%s
        ORDER BY row_number LIMIT %s""",
        (did, max(1, min(limit, 1000))),
    )


@app.put("/records/{rid}")
def edit(rid: int, body: Edit, user=Depends(current_user)):
    require_roles(user, "administrator", "crue")
    with transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT payload FROM statintel.records WHERE record_id=%s FOR UPDATE",
                (rid,),
            )
            old = cur.fetchone()
            if not old:
                raise HTTPException(status_code=404, detail="Record not found")
            cur.execute(
                """UPDATE statintel.records SET payload=%s::jsonb,updated_at=now()
                WHERE record_id=%s""",
                (json.dumps(body.payload, default=str), rid),
            )
            cur.execute(
                """INSERT INTO statintel.audit_log
                (table_name,record_id,action,before_value,after_value,actor)
                VALUES('records',%s,'UPDATE',%s::jsonb,%s::jsonb,%s)""",
                (
                    rid,
                    json.dumps(old[0], default=str),
                    json.dumps(body.payload, default=str),
                    user["email"],
                ),
            )
    return {"updated": True, "record_id": rid}


@app.get("/audit")
def audit(user=Depends(current_user)):
    require_roles(user, "administrator")
    return q(
        """SELECT audit_id,table_name,record_id,action,actor,changed_at
        FROM statintel.audit_log ORDER BY changed_at DESC LIMIT 200"""
    )


@app.get("/admin/users")
def list_users(user=Depends(current_user)):
    require_roles(user, "administrator")
    return q(
        """SELECT user_id,email,role,email_verified,is_active,
        (discord_user_id IS NOT NULL) AS discord_linked,created_at
        FROM statintel.auth_users ORDER BY created_at DESC LIMIT 500"""
    )


@app.put("/admin/users/{user_id}/role")
def set_user_role(
    user_id: int,
    body: RoleChange,
    user=Depends(current_user),
):
    require_roles(user, "administrator")
    if body.role not in ROLES:
        raise HTTPException(status_code=422, detail="Role must be administrator, crue, or user")
    with transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT role,discord_user_id,email FROM statintel.auth_users WHERE user_id=%s FOR UPDATE",
                (user_id,),
            )
            target = cur.fetchone()
            if not target:
                raise HTTPException(status_code=404, detail="Account not found")
            if target[0] == "administrator" and body.role != "administrator":
                cur.execute(
                    "SELECT count(*) FROM statintel.auth_users WHERE role='administrator' AND is_active=true"
                )
                if cur.fetchone()[0] <= 1:
                    raise HTTPException(status_code=409, detail="Cannot demote the last active administrator")
            cur.execute(
                "UPDATE statintel.auth_users SET role=%s,updated_at=now() WHERE user_id=%s",
                (body.role, user_id),
            )
            cur.execute(
                """INSERT INTO statintel.audit_log
                (table_name,record_id,action,before_value,after_value,actor)
                VALUES('auth_users',%s,'ROLE_CHANGE',%s::jsonb,%s::jsonb,%s)""",
                (
                    user_id,
                    json.dumps({"role": target[0]}),
                    json.dumps({"role": body.role}),
                    user["email"],
                ),
            )
    discord_status = sync_discord_role(target[1], body.role) if target[1] else "not_linked"
    return {"user_id": user_id, "role": body.role, "discord_sync": discord_status}


@app.get("/admin/agent-runs")
def agent_runs(user=Depends(current_user)):
    require_roles(user, "administrator")
    return q(
        """SELECT run_id,agent_name,task_type,status,input,output,error,
        started_at,finished_at,created_at
        FROM statintel.agent_runs ORDER BY created_at DESC LIMIT 200"""
    )


@app.post("/ai/analyze")
def ai(
    prompt: str = Query(min_length=1, max_length=4000),
    dataset_id: int | None = None,
    user=Depends(current_user),
):
    return _analyze_dataset(prompt, dataset_id)


@app.get("/ai/status")
def ai_status(user=Depends(current_user)):
    try:
        response = requests.get(OLLAMA + "/api/tags", timeout=5)
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError):
        return {
            "connected": False,
            "model_available": False,
            "model": MODEL,
            "available_models": [],
            "error": "Layanan Ollama tidak dapat dihubungi atau memberikan respons tidak valid.",
        }

    models = payload.get("models") if isinstance(payload, dict) else None
    if not isinstance(models, list):
        return {
            "connected": False,
            "model_available": False,
            "model": MODEL,
            "available_models": [],
            "error": "Layanan Ollama mengembalikan daftar model dengan format tidak valid.",
        }

    available_models = [
        item.get("name")
        for item in models
        if isinstance(item, dict) and isinstance(item.get("name"), str)
    ]
    return {
        "connected": True,
        "model_available": MODEL in available_models,
        "model": MODEL,
        "available_models": available_models,
        "error": None,
    }


@app.post("/discord/summary")
def discord_summary(
    body: DiscordIdentity,
    authorization: str = Header(default=""),
):
    _discord_account(body.discord_user_id, authorization)
    return {
        "datasets": q("SELECT count(*) FROM statintel.datasets")[0][0],
        "records": q("SELECT count(*) FROM statintel.records")[0][0],
    }


@app.post("/discord/datasets")
def discord_datasets(
    body: DiscordIdentity,
    authorization: str = Header(default=""),
):
    _discord_account(body.discord_user_id, authorization)
    return q(
        """SELECT dataset_id,title,format,validation_status,record_count
        FROM statintel.datasets ORDER BY retrieved_at DESC LIMIT 20"""
    )


@app.post("/discord/capture")
def discord_capture(
    body: DiscordIdentity,
    authorization: str = Header(default=""),
):
    _discord_account(body.discord_user_id, authorization)
    dataset = q(
        """SELECT dataset_id,title,publisher,source_url,record_count
        FROM statintel.datasets
        WHERE title ILIKE '%capture fisheries production%'
          AND validation_status IN ('VALIDATED','VALIDATED_WITH_WARNINGS')
        ORDER BY retrieved_at DESC LIMIT 1"""
    )
    if not dataset:
        raise HTTPException(status_code=404, detail="Validated capture fisheries data not found")
    points = q(
        """SELECT payload->>'date',
        CASE WHEN payload->>'value' ~ '^-?[0-9]+(\\.[0-9]+)?$'
             THEN (payload->>'value')::double precision END
        FROM statintel.records
        WHERE dataset_id=%s AND payload->>'date' ~ '^[0-9]{4}$'
        ORDER BY (payload->>'date')::integer DESC LIMIT 10""",
        (dataset[0][0],),
    )
    values = [
        {"year": int(year), "value": value}
        for year, value in reversed(points)
        if value is not None
    ]
    return {
        "dataset_id": dataset[0][0],
        "title": dataset[0][1],
        "publisher": dataset[0][2],
        "source_url": dataset[0][3],
        "record_count": dataset[0][4],
        "observations": values,
    }


@app.post("/discord/search")
def discord_search(
    body: DiscordSearch,
    authorization: str = Header(default=""),
):
    user = _discord_account(body.discord_user_id, authorization)
    require_roles(user, "administrator", "crue")
    return _discover_and_import(
        body.query, body.limit, {"role": user["role"], "email": user["email"]}
    )


@app.post("/discord/analyze")
def discord_analyze(
    body: DiscordAnalysis,
    authorization: str = Header(default=""),
):
    _discord_account(body.discord_user_id, authorization)
    return _analyze_dataset(body.prompt, body.dataset_id)


@app.post("/discord/monitor")
def discord_monitor(
    body: DiscordIdentity,
    authorization: str = Header(default=""),
):
    user = _discord_account(body.discord_user_id, authorization)
    require_roles(user, "administrator")
    return q(
        """SELECT run_id,agent_name,task_type,status,error,started_at,finished_at
        FROM statintel.agent_runs ORDER BY created_at DESC LIMIT 20"""
    )
