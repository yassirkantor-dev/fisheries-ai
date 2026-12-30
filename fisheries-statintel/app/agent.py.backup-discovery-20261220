

import json
from urllib.parse import urlparse

import requests

from .db import transaction

AGENT_NAME = "fisheries_discovery_agent"
REQUEST_TIMEOUT = 30
MAX_LIMIT = 100


def _limit(value):
    return max(1, min(int(value), MAX_LIMIT))


def _valid_http_url(url):
    parsed = urlparse(str(url or ""))
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def start_run(task_type, input_data):
    with transaction() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO statintel.agent_runs
                (agent_name, task_type, status, input, started_at)
                VALUES (%s, %s, 'RUNNING', %s::jsonb, now())
                RETURNING run_id
            """, (AGENT_NAME, task_type,
                  json.dumps(input_data, default=str)))
            return cur.fetchone()[0]


def finish_run(run_id, output):
    with transaction() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                UPDATE statintel.agent_runs
                SET status='SUCCEEDED',
                    output=%s::jsonb,
                    finished_at=now(),
                    error=NULL
                WHERE run_id=%s
            """, (json.dumps(output, default=str), run_id))


def fail_run(run_id, error):
    with transaction() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                UPDATE statintel.agent_runs
                SET status='FAILED',
                    error=%s,
                    finished_at=now()
                WHERE run_id=%s
            """, (str(error)[:10000], run_id))


def register_source(source_name, source_type, base_url):
    if not _valid_http_url(base_url):
        raise ValueError("Invalid source URL")

    with transaction() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO statintel.sources
                    (source_name, source_type, base_url, enabled)
                VALUES (%s, %s, %s, true)
                ON CONFLICT (source_name, base_url)
                DO UPDATE SET enabled=true
                RETURNING source_id
            """, (source_name, source_type, base_url.rstrip("/")))
            return cur.fetchone()[0]


def register_dataset(source_id, item):
    url = item.get("source_url")
    title = str(item.get("title") or "").strip()

    if not _valid_http_url(url):
        raise ValueError("Invalid dataset URL")
    if not title:
        raise ValueError("Dataset title is required")

    with transaction() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO statintel.datasets
                (source_id, external_id, title, description,
                 source_url, format, license, publisher, metadata)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb)
                ON CONFLICT (source_url) DO NOTHING
                RETURNING dataset_id
            """, (
                source_id, item.get("id"), title,
                item.get("description"), url,
                item.get("format"), item.get("license"),
                item.get("publisher"),
                json.dumps(item.get("metadata") or {}, default=str)
            ))

            row = cur.fetchone()
            if row:
                return row[0], True

            cur.execute("""
                SELECT dataset_id
                FROM statintel.datasets
                WHERE source_url=%s
            """, (url,))
            row = cur.fetchone()

            if not row:
                raise RuntimeError("Dataset registration failed")

            return row[0], False


def discover_world_bank(query="fisheries", limit=15):
    query = str(query).strip()
    limit = _limit(limit)

    if not query:
        raise ValueError("Search query cannot be empty")

    run_id = start_run(
        "WORLD_BANK_DISCOVERY",
        {"query": query, "limit": limit}
    )

    try:
        base = "https://api.worldbank.org/v2"
        sid = register_source("World Bank Open Data", "API", base)

        hits = []
        inserted = 0
        page = 1

        while len(hits) < limit and page <= 20:
            response = requests.get(
                base + "/indicator",
                params={
                    "format": "json",
                    "per_page": 100,
                    "page": page
                },
                timeout=REQUEST_TIMEOUT
            )
            response.raise_for_status()
            payload = response.json()

            if not isinstance(payload, list) or len(payload) < 2:
                break

            meta, indicators = payload

            if not indicators:
                break

            for indicator in indicators:
                name = indicator.get("name") or ""

                if query.lower() not in name.lower():
                    continue

                iid = indicator.get("id")

                item = {
                    "id": iid,
                    "title": name,
                    "description": indicator.get("sourceNote"),
                    "source_url": (
                        f"{base}/country/IDN/indicator/{iid}?format=json"
                    ),
                    "format": "json",
                    "publisher": "World Bank",
                    "metadata": {
                        "unit": indicator.get("unit"),
                        "topics": indicator.get("topics", []),
                        "country": "IDN"
                    }
                }

                did, created = register_dataset(sid, item)
                inserted += int(created)

                hits.append({
                    "dataset_id": did,
                    "new": created,
                    **item
                })

                if len(hits) >= limit:
                    break

            if page >= int(meta.get("pages", page)):
                break

            page += 1

        output = {
            "discovered": len(hits),
            "inserted": inserted,
            "duplicates": len(hits) - inserted,
            "items": hits
        }

        finish_run(run_id, output)
        return {"run_id": run_id, **output}

    except Exception as exc:
        fail_run(run_id, exc)
        raise


def discover_ckan(base_url, query="fisheries", limit=10):
    base_url = str(base_url).strip().rstrip("/")
    query = str(query).strip()
    limit = _limit(limit)

    if not _valid_http_url(base_url):
        raise ValueError("Invalid CKAN URL")
    if not query:
        raise ValueError("Search query cannot be empty")

    run_id = start_run(
        "CKAN_DISCOVERY",
        {"base_url": base_url, "query": query, "limit": limit}
    )

    try:
        sid = register_source(base_url, "CKAN", base_url)

        response = requests.get(
            base_url + "/api/3/action/package_search",
            params={"q": query, "rows": limit},
            timeout=REQUEST_TIMEOUT
        )
        response.raise_for_status()

        data = response.json()

        if not data.get("success"):
            raise RuntimeError("CKAN API unsuccessful")

        packages = data.get("result", {}).get("results", [])
        hits = []
        inserted = 0

        for package in packages:
            for resource in package.get("resources") or []:
                url = resource.get("url")

                if not _valid_http_url(url):
                    continue

                organization = package.get("organization") or {}

                item = {
                    "id": package.get("id"),
                    "title": package.get("title") or package.get("name"),
                    "description": package.get("notes"),
                    "source_url": url,
                    "format": (resource.get("format") or "").lower(),
                    "publisher": organization.get("title"),
                    "license": package.get("license_title"),
                    "metadata": {
                        "resource_id": resource.get("id"),
                        "resource_name": resource.get("name"),
                        "license": package.get("license_title")
                    }
                }

                if not item["title"]:
                    continue

                did, created = register_dataset(sid, item)
                inserted += int(created)

                hits.append({
                    "dataset_id": did,
                    "new": created,
                    **item
                })

                if len(hits) >= limit:
                    break

            if len(hits) >= limit:
                break

        output = {
            "discovered": len(hits),
            "inserted": inserted,
            "duplicates": len(hits) - inserted,
            "items": hits
        }

        finish_run(run_id, output)
        return {"run_id": run_id, **output}

    except Exception as exc:
        fail_run(run_id, exc)
        raise

