import json
import os
import uuid
from typing import Literal

import requests
from pydantic import BaseModel, Field

from .agent import discover_kaggle, discover_web
from .db import q, transaction


class IFRKSQuery(BaseModel):
    question: str = Field(min_length=3, max_length=1000)
    region: Literal[
        "international",
        "indonesia",
        "jawa_barat",
        "kabupaten_kota_jawa_barat",
    ] = "indonesia"
    district: str | None = Field(default=None, max_length=100)
    period_start: int | None = Field(default=None, ge=1900, le=2100)
    period_end: int | None = Field(default=None, ge=1900, le=2100)
    data_types: list[
        Literal["regulation", "statistics", "research", "journal", "dataset"]
    ] = Field(default_factory=lambda: ["statistics", "research"])
    source_types: list[
        Literal["government", "journal", "research", "kaggle", "international"]
    ] = Field(default_factory=lambda: ["government", "research", "kaggle"])


def _json_row(sql, params):
    rows = q(sql, params)
    if not rows:
        return {}
    value = rows[0][0]
    if isinstance(value, str):
        return json.loads(value)
    return value or {}


def agent1_research(payload: IFRKSQuery):
    scopes = ["indonesia", "west_java", "global"]
    if payload.region == "international":
        scopes = ["global"]
    elif payload.region in {"jawa_barat", "kabupaten_kota_jawa_barat"}:
        scopes = ["west_java"]

    if "regulation" in payload.data_types:
        scopes.append("law")
    if "journal" in payload.data_types or "research" in payload.data_types:
        scopes.append("journals")
    if "dataset" in payload.data_types:
        scopes.append("potential_methods")
    scopes = list(dict.fromkeys(scopes))

    web_result = {"status": "SKIPPED", "discovered": 0, "items": []}
    kaggle_result = {"status": "SKIPPED", "discovered": 0, "items": []}
    errors = []

    try:
        web_result = discover_web(
            payload.question,
            limit=3,
            scopes=scopes,
        )
    except (requests.RequestException, RuntimeError, ValueError) as exc:
        errors.append({"source": "web", "error": str(exc)})

    if "kaggle" in payload.source_types or "dataset" in payload.data_types:
        try:
            kaggle_result = discover_kaggle(payload.question, limit=3)
        except (requests.RequestException, RuntimeError, ValueError) as exc:
            errors.append({"source": "kaggle", "error": str(exc)})

    return {
        "status": "completed" if not errors else "partial",
        "web": web_result,
        "kaggle": kaggle_result,
        "errors": errors,
    }


def agent2_validate(payload: IFRKSQuery):
    return _json_row(
        """
        SELECT jsonb_build_object(
            'observations',
            COALESCE((
                SELECT jsonb_agg(to_jsonb(o) ORDER BY o.year DESC NULLS LAST)
                FROM (
                    SELECT category, country, region, species, year,
                           period_label, metric, value, unit, source, source_url
                    FROM statintel.v_agent_observations
                    LIMIT 30
                ) o
            ), '[]'::jsonb),
            'approved_kaggle',
            COALESCE((
                SELECT jsonb_agg(to_jsonb(k) ORDER BY k.retrieved_at DESC)
                FROM (
                    SELECT d.title, d.publisher, d.source_url, d.license,
                           d.record_count, d.retrieved_at,
                           r.row_number, r.payload, r.data_status
                    FROM statintel.v_agent_kaggle_datasets d
                    JOIN statintel.v_agent_kaggle_records r USING (dataset_id)
                    WHERE d.validation_status = 'KAGGLE_REVIEWED'
                      AND r.data_status = 'AI_ENRICHED'
                    LIMIT 15
                ) k
            ), '[]'::jsonb),
            'trusted_sources',
            COALESCE((
                SELECT jsonb_agg(to_jsonb(s) ORDER BY s.trust_class DESC, s.source_name)
                FROM (
                    SELECT source_name, source_type, base_url, description,
                           geographic_scope, source_categories, trust_class
                    FROM statintel.v_agent_sources
                    LIMIT 30
                ) s
            ), '[]'::jsonb),
            'registry',
            COALESCE((
                SELECT jsonb_agg(to_jsonb(r))
                FROM (
                    SELECT name, base_url, category, region, source_type,
                           trust_level
                    FROM fisheries_knowledge.source_registry
                    WHERE enabled = TRUE
                    LIMIT 30
                ) r
            ), '[]'::jsonb)
        ) AS context
        """,
        (),
    )


def agent2_is_complete(context, payload):
    observations = context.get("observations") or []
    approved = context.get("approved_kaggle") or []
    record_count = len(observations) + len(approved)

    required_years = []
    if payload.period_start is not None and payload.period_end is not None:
        required_years = list(range(payload.period_start, payload.period_end + 1))

    present_years = {
        int(item["year"])
        for item in observations
        if item.get("year") is not None
    }
    missing_years = [year for year in required_years if year not in present_years]

    complete = record_count >= 3 and (not required_years or not missing_years)
    if payload.district:
        regions = [
            str(item.get("region") or "").lower()
            for item in observations
            if item.get("region")
        ]
        complete = complete and any(
            payload.district.lower() in region for region in regions
        )

    return {
        "complete": complete,
        "record_count": record_count,
        "missing_years": missing_years,
        "reason": (
            "Data lokal cukup relevan"
            if complete
            else "Data lokal belum relevan atau kelengkapannya belum terpenuhi"
        ),
    }


def agent2_record(payload, request_id, status, details):
    with transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO fisheries_knowledge.search_history
                (query, region, district, category, status, agent_name,
                 request_id, details)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb)
                """,
                (
                    payload.question,
                    payload.region,
                    payload.district,
                    ",".join(payload.data_types),
                    status,
                    "Agent 2",
                    request_id,
                    json.dumps(details, ensure_ascii=False),
                ),
            )
            cur.execute(
                """
                INSERT INTO fisheries_knowledge.audit_logs
                (agent_name, action, status, request_id, details)
                VALUES (%s, %s, %s, %s, %s::jsonb)
                """,
                (
                    "Agent 2",
                    "orchestrate_query",
                    status,
                    request_id,
                    json.dumps(details, ensure_ascii=False),
                ),
            )


def agent3_synthesize(payload: IFRKSQuery, context, completeness, research):
    bounded_context = {
        "observations": (context.get("observations") or [])[:12],
        "approved_kaggle": (context.get("approved_kaggle") or [])[:8],
        "trusted_sources": (context.get("trusted_sources") or [])[:16],
        "completeness": completeness,
        "research_status": research.get("status") if research else "not_needed",
    }
    prompt = (
        "Pertanyaan pengguna:\n"
        + payload.question
        + "\n\nWilayah: "
        + payload.region
        + ("\nKabupaten/kota: " + payload.district if payload.district else "")
        + "\n\nKonteks terkurasi:\n"
        + json.dumps(bounded_context, ensure_ascii=False, default=str)
        + "\n\nSusun JSON dengan tepat key:"
        " summary, analysis, correlation, policy_analysis, conclusion,"
        " recommendation, sources, data_quality."
        " Jangan mengarang angka, wilayah, tahun, satuan, nomor peraturan,"
        " atau URL. sources hanya boleh berasal dari context URL yang tersedia."
    )
    ollama_url = os.getenv(
        "OLLAMA_BASE_URL",
        "http://host.docker.internal:11434",
    ).rstrip("/")
    model = os.getenv("OLLAMA_MODEL", "qwen2.5:7b")
    try:
        tags = requests.get(ollama_url + "/api/tags", timeout=10)
        tags.raise_for_status()
        available = {
            item.get("name")
            for item in tags.json().get("models", [])
            if item.get("name")
        }
        if model not in available:
            model = next(
                (
                    candidate
                    for candidate in (
                        "qwen3.5:4b",
                        "qwen2.5:3b",
                        "fisheries-analyst:latest",
                    )
                    if candidate in available
                ),
                model,
            )
    except (requests.RequestException, KeyError, TypeError, ValueError):
        pass
    try:
        response = requests.post(
            ollama_url + "/api/chat",
            json={
                "model": model,
                "stream": False,
                "think": False,
                "messages": [
                    {
                        "role": "system",
                        "content": (
                            "Anda adalah Agent 3 Intelligence Analyst IFRKS. "
                            "Gunakan hanya bukti dalam konteks. Jangan mengarang "
                            "statistik, sebab-akibat, atau sumber."
                        ),
                    },
                    {"role": "user", "content": prompt},
                ],
                "format": "json",
                "options": {
                    "temperature": 0.1,
                    "num_ctx": 8192,
                    "num_predict": 700,
                    "think": False,
                },
            },
            timeout=240,
        )
        response.raise_for_status()
        content = response.json()["message"]["content"]
        answer = json.loads(content)
    except (requests.RequestException, KeyError, TypeError, ValueError):
        answer = {
            "summary": "Jawaban sintetis belum tersedia karena layanan AI lokal tidak menghasilkan output terstruktur.",
            "analysis": "Data dan referensi tetap tercatat dalam konteks IFRKS.",
            "correlation": "Belum tersedia analisis korelasi yang dapat diverifikasi.",
            "policy_analysis": "Analisis kebijakan memerlukan dokumen sumber yang lengkap.",
            "conclusion": "Kebutuhan data perlu diverifikasi terhadap sumber primer.",
            "recommendation": "Lengkapi data wilayah dan periode sebelum mengambil keputusan.",
            "sources": [],
            "data_quality": {
                "completeness": "partial" if not completeness["complete"] else "complete",
                "verification": "unverified",
            },
        }

    source_urls = []
    for item in bounded_context["trusted_sources"]:
        url = item.get("base_url")
        if url:
            source_urls.append({
                "title": item.get("source_name") or "Sumber perikanan",
                "url": url,
                "publisher": item.get("source_name"),
                "publication_year": None,
            })
    answer.setdefault("sources", source_urls)
    answer.setdefault("data_quality", {
        "completeness": "partial" if not completeness["complete"] else "complete",
        "verification": "mixed",
    })
    return answer


def run_ifrks_query(payload: IFRKSQuery):
    request_id = str(uuid.uuid4())
    agent2_record(
        payload,
        request_id,
        "processing",
        {"stage": "Agent 2 validation"},
    )

    context = agent2_validate(payload)
    completeness = agent2_is_complete(context, payload)
    research = None

    if not completeness["complete"]:
        research = agent1_research(payload)
        context = agent2_validate(payload)
        completeness = agent2_is_complete(context, payload)

    answer = agent3_synthesize(payload, context, completeness, research)

    status = "success" if completeness["complete"] else "partial"
    agent2_record(
        payload,
        request_id,
        status,
        {
            "stage": "Agent 3 response",
            "completeness": completeness,
            "research": research,
        },
    )

    return {
        "status": status,
        "request_id": request_id,
        "question": payload.question,
        "answer": answer,
        "sources": answer.get("sources", []),
        "data_quality": answer.get("data_quality", {}),
        "agent_status": {
            "agent1": research.get("status") if research else "not_needed",
            "agent2": completeness["reason"],
            "agent3": "completed",
        },
    }


def run_public_ifrks_query(payload: IFRKSQuery):
    context = agent2_validate(payload)
    completeness = agent2_is_complete(context, payload)
    research = None
    if not completeness["complete"]:
        research = agent1_research(payload)
        context = agent2_validate(payload)
        completeness = agent2_is_complete(context, payload)

    answer = agent3_synthesize(payload, context, completeness, research)
    return {
        "status": "success" if completeness["complete"] else "partial",
        "question": payload.question,
        "answer": answer,
        "sources": answer.get("sources", []),
        "data_quality": answer.get("data_quality", {}),
        "agent_status": {
            "agent1": research.get("status") if research else "not_needed",
            "agent2": completeness["reason"],
            "agent3": "completed",
        },
    }
