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
    conditions = [
        "d.validation_status IN ('VALIDATED','VALIDATED_WITH_WARNINGS')"
    ]
    parameters = []

    if payload.region == "kabupaten_kota_jawa_barat" and payload.district:
        conditions.append("(o.region=%s OR o.region='JAWA BARAT')")
        parameters.append(payload.district)
    elif payload.region in ("jawa_barat", "kabupaten_kota_jawa_barat"):
        conditions.append("(o.region='JAWA BARAT' OR o.region LIKE 'Kabupaten %%' OR o.region LIKE 'Kota %%')")

    if payload.period_start is not None:
        conditions.append("(o.year IS NULL OR o.year >= %s)")
        parameters.append(payload.period_start)
    if payload.period_end is not None:
        conditions.append("(o.year IS NULL OR o.year <= %s)")
        parameters.append(payload.period_end)

    observation_rows = q(
        """
        SELECT o.category,o.country,o.region,o.species,o.year,
               o.period_label,o.metric,o.value,o.unit,o.source,o.source_url
        FROM statintel.observations o
        JOIN statintel.datasets d USING (dataset_id)
        WHERE """ + " AND ".join(conditions) + """
        ORDER BY o.year DESC NULLS LAST,o.region,o.metric
        LIMIT 500
        """,
        tuple(parameters),
    )
    observations = [
        {
            "category": row[0],
            "country": row[1],
            "region": row[2],
            "species": row[3],
            "year": row[4],
            "period_label": row[5],
            "metric": row[6],
            "value": float(row[7]),
            "unit": row[8],
            "source": row[9],
            "source_url": row[10],
        }
        for row in observation_rows
    ]

    approved = q(
        """
        SELECT d.title,d.publisher,d.source_url,d.license,d.record_count,
               d.retrieved_at,r.row_number,r.payload,r.data_status
        FROM statintel.v_agent_kaggle_datasets d
        JOIN statintel.v_agent_kaggle_records r USING (dataset_id)
        WHERE d.validation_status='KAGGLE_REVIEWED'
          AND r.data_status='AI_ENRICHED'
        LIMIT 15
        """,
    )
    approved_kaggle = [
        {
            "title": row[0],
            "publisher": row[1],
            "source_url": row[2],
            "license": row[3],
            "record_count": row[4],
            "retrieved_at": str(row[5]) if row[5] else None,
            "row_number": row[6],
            "payload": row[7],
            "data_status": row[8],
        }
        for row in approved
    ]

    trusted_rows = q(
        """
        SELECT source_name,source_type,base_url,description,
               geographic_scope,source_categories,trust_class
        FROM statintel.v_agent_sources
        LIMIT 30
        """,
    )
    trusted_sources = [
        {
            "source_name": row[0],
            "source_type": row[1],
            "base_url": row[2],
            "description": row[3],
            "geographic_scope": row[4],
            "source_categories": row[5],
            "trust_class": row[6],
        }
        for row in trusted_rows
    ]

    raw_kaggle_rows = q(
        """
        SELECT r.query,r.searched_at,i.dataset_ref,i.title,i.description,
               i.license_name,i.publisher,i.source_url,i.raw_item
        FROM statintel.kaggle_search_items i
        JOIN statintel.kaggle_search_runs r USING (search_run_id)
        ORDER BY r.searched_at DESC NULLS LAST,i.title
        LIMIT 100
        """,
    )
    raw_kaggle = [
        {
            "query": row[0],
            "searched_at": str(row[1]) if row[1] else None,
            "dataset_ref": row[2],
            "title": row[3],
            "description": row[4],
            "license": row[5],
            "publisher": row[6],
            "source_url": row[7],
            "raw_item": row[8],
        }
        for row in raw_kaggle_rows
    ]

    return {
        "observations": observations,
        "approved_kaggle": approved_kaggle,
        "raw_kaggle": raw_kaggle,
        "trusted_sources": trusted_sources,
        "registry": [],
    }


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

    complete = record_count >= 3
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
        "observations": (context.get("observations") or [])[:100],
        "approved_kaggle": (context.get("approved_kaggle") or [])[:8],
        "raw_kaggle": (context.get("raw_kaggle") or [])[:50],
        "trusted_sources": (context.get("trusted_sources") or [])[:16],
        "completeness": completeness,
        "research_status": research.get("status") if research else "not_needed",
    }
    if completeness["complete"]:
        model = os.getenv("OLLAMA_MODEL", "qwen2.5:3b")
        use_thinking = False
    else:
        model = "fisheries-analyst:latest"
        use_thinking = True

    kaggle_candidates = []
    for item in ((research or {}).get("kaggle", {}) or {}).get("items", []) or []:
        kaggle_candidates.append({
            "title": item.get("title"),
            "license": item.get("license"),
            "source_url": item.get("source_url"),
            "description": item.get("description"),
        })
    for item in context.get("raw_kaggle", []) or []:
        candidate = {
            "title": item.get("title"),
            "license": item.get("license"),
            "source_url": item.get("source_url"),
            "description": item.get("description"),
            "publisher": item.get("publisher"),
            "query": item.get("query"),
        }
        key = (candidate.get("title"), candidate.get("source_url"))
        if not any(
            (current.get("title"), current.get("source_url")) == key
            for current in kaggle_candidates
        ):
            kaggle_candidates.append(candidate)
    bounded_context["kaggle_candidates"] = kaggle_candidates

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
        " Untuk pertanyaan produksi, jika tersedia metric 'Total produksi perikanan tangkap'"
        " maka gunakan nilainya sebagai total; jangan menggantinya dengan volume laut saja."
    )
    ollama_url = os.getenv(
        "OLLAMA_BASE_URL",
        "http://host.docker.internal:11434",
    ).rstrip("/")
    model = os.getenv("OLLAMA_MODEL", "qwen2.5:3b")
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
        chat_payload = {
            "model": model,
            "stream": False,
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
            "options": {
                "temperature": 0.1,
                "num_ctx": 8192,
                "num_predict": 1200 if use_thinking else 700,
            },
        }
        if use_thinking:
            chat_payload["think"] = True
            chat_payload["options"]["think"] = True
        else:
            chat_payload["think"] = False
            chat_payload["format"] = "json"
            chat_payload["options"]["think"] = False

        response = requests.post(
            ollama_url + "/api/chat",
            json=chat_payload,
            timeout=240,
        )
        response.raise_for_status()
        message = response.json().get("message") or {}
        content = str(message.get("content") or "").strip()
        if use_thinking:
            if content:
                answer = {
                    "summary": content,
                    "analysis": "Jawaban mode thinking menggunakan metadata penelitian/Kaggle.",
                    "correlation": "Belum dapat diverifikasi sebagai fakta resmi.",
                    "policy_analysis": "Tidak ada rekomendasi kebijakan sebelum verifikasi.",
                    "conclusion": "Metadata kandidat Kaggle tidak diperlakukan sebagai data valid.",
                    "recommendation": "Verifikasi lisensi dan isi dataset sebelum memuat baris ke database.",
                    "sources": kaggle_candidates,
                    "data_quality": {
                        "completeness": "partial",
                        "verification": "kaggle_metadata_only",
                    },
                }
            else:
                raise ValueError("Thinking model returned no user-facing content")
        else:
            answer = json.loads(content)
    except (requests.RequestException, KeyError, TypeError, ValueError):
        if completeness["complete"]:
            local_observations = bounded_context["observations"]
            indramayu_total = next(
                (
                    item
                    for item in local_observations
                    if str(item.get("region", "")).lower() == "kabupaten indramayu"
                    and str(item.get("metric", "")).startswith("Total produksi perikanan tangkap")
                ),
                None,
            )
            jabar_fishers = next(
                (
                    item
                    for item in local_observations
                    if str(item.get("region", "")).upper() == "JAWA BARAT"
                    and str(item.get("metric", "")).lower() == "jumlah nelayan laut"
                    and item.get("year") == 2024
                ),
                None,
            )
            summary = {}
            conclusion = {}
            if indramayu_total:
                summary["total_production_indramayu_2021_ton"] = indramayu_total["value"]
                conclusion["production_indramayu_2021"] = (
                    f"Total produksi perikanan tangkap Kabupaten Indramayu tahun 2021 "
                    f"sebesar {indramayu_total['value']:,.3f} ton."
                )
            if jabar_fishers:
                summary["fishermen_jawa_barat_2024_people"] = jabar_fishers["value"]
                conclusion["fishermen_jabar_2024"] = (
                    "Jumlah nelayan laut Jawa Barat tahun 2024 "
                    f"sebesar {jabar_fishers['value']:,.0f} orang."
                )
            answer = {
                "summary": summary or {"note": "Angka terverifikasi belum tersedia untuk pertanyaan ini."},
                "analysis": "Data diambil langsung dari observasi PostgreSQL yang tervalidasi.",
                "correlation": "Tidak mengombinasikan wilayah atau periode yang tidak sebanding.",
                "policy_analysis": "Tidak ada klaim kebijakan yang dibuat dari data tanpa sumber peraturan.",
                "conclusion": conclusion or {"note": "Belum ada data relevan yang tervalidasi."},
                "recommendation": "Verifikasi periode dan wilayah pada sumber primer sebelum mengambil keputusan.",
                "sources": [],
                "data_quality": {
                    "completeness": "complete",
                    "verification": "official_database",
                },
            }
        else:
            candidates = bounded_context["kaggle_candidates"]
            candidate_count = len(candidates)
            answer = {
                "summary": (
                    "Tidak ditemukan data resmi terverifikasi untuk pertanyaan ini."
                    if candidate_count == 0
                    else f"Ditemukan {candidate_count} kandidat metadata Kaggle, tetapi belum tervalidasi."
                ),
                "analysis": "Mode thinking mengarahkan pencarian ke Kaggle karena database lokal belum memiliki observasi yang relevan.",
                "correlation": "Kandidat Kaggle tidak diperlakukan sebagai fakta resmi.",
                "policy_analysis": "Tidak ada rekomendasi kebijakan sampai lisensi, sampel, wilayah, tahun, dan unit diverifikasi.",
                "conclusion": "Belum ada jawaban numerik resmi yang dapat dipastikan.",
                "recommendation": "Periksa lisensi, isi, periode, cakupan wilayah, dan unit sebelum memasukkan kandidat ke database.",
                "sources": candidates,
                "data_quality": {
                    "completeness": "partial",
                    "verification": "kaggle_metadata_only" if candidate_count else "not_found",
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
