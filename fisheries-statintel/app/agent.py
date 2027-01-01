

import ipaddress
import json
import os
import re
import socket
from datetime import datetime, timezone
from urllib.parse import urlparse
from pathlib import Path

import requests

from .db import q, transaction
from .kkp import fetch_kkp_catalog, fetch_kkp_dataset, kkp_data_url

AGENT_NAME = "fisheries_discovery_agent"
REQUEST_TIMEOUT = 30
MAX_LIMIT = 100
KAGGLE_RESULTS_DIR = Path(
    os.getenv(
        "KAGGLE_RESULTS_DIR",
        str(Path(__file__).resolve().parents[1] / "kaggle" / "results"),
    )
)
MAX_KAGGLE_ARCHIVE_BYTES = 5 * 1024 * 1024
WEB_SEARCH_SCOPES = (
    "global",
    "southeast_asia",
    "indonesia",
    "west_java",
    "law",
    "journals",
    "potential_methods",
)
JABAR_ADMINISTRATIONS = (
    '"Kabupaten Bandung" OR "Kabupaten Bandung Barat" OR '
    '"Kabupaten Bekasi" OR "Kabupaten Bogor" OR "Kabupaten Ciamis" OR '
    '"Kabupaten Cianjur" OR "Kabupaten Cirebon" OR "Kabupaten Garut" OR '
    '"Kabupaten Indramayu" OR "Kabupaten Karawang" OR "Kabupaten Kuningan" OR '
    '"Kabupaten Majalengka" OR "Kabupaten Pangandaran" OR '
    '"Kabupaten Purwakarta" OR "Kabupaten Subang" OR '
    '"Kabupaten Sukabumi" OR "Kabupaten Sumedang" OR '
    '"Kabupaten Tasikmalaya" OR "Kota Bandung" OR "Kota Banjar" OR '
    '"Kota Bekasi" OR "Kota Bogor" OR "Kota Cimahi" OR "Kota Cirebon" OR '
    '"Kota Depok" OR "Kota Sukabumi" OR "Kota Tasikmalaya"'
)


def _limit(value):
    return max(1, min(int(value), MAX_LIMIT))


def _valid_http_url(url):
    parsed = urlparse(str(url or ""))
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


class _PinnedHostAdapter(requests.adapters.HTTPAdapter):
    def __init__(self, hostname, secure):
        self.hostname = hostname
        self.secure = secure
        super().__init__()

    def init_poolmanager(self, connections, maxsize, block=False, **pool_kwargs):
        if self.secure:
            pool_kwargs["assert_hostname"] = self.hostname
            pool_kwargs["server_hostname"] = self.hostname
        super().init_poolmanager(connections, maxsize, block, **pool_kwargs)


def _validate_public_ckan_url(url):
    value = str(url or "").strip().rstrip("/")
    parsed = urlparse(value)
    host = (parsed.hostname or "").lower().rstrip(".")

    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError("Invalid CKAN URL") from exc

    expected_port = 443 if parsed.scheme == "https" else 80
    if (
        parsed.scheme not in ("http", "https")
        or not host
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or (port is not None and port != expected_port)
        or host == "localhost"
        or host.endswith((".localhost", ".local"))
    ):
        raise ValueError("CKAN URL must use a public HTTP(S) host on its default port")

    try:
        try:
            addresses = {ipaddress.ip_address(host)}
        except ValueError:
            addresses = {
                ipaddress.ip_address(result[4][0].split("%", 1)[0])
                for result in socket.getaddrinfo(
                    host,
                    port or expected_port,
                    type=socket.SOCK_STREAM,
                )
            }
    except (OSError, ValueError) as exc:
        raise ValueError("CKAN URL host could not be resolved safely") from exc

    if not addresses or any(not address.is_global for address in addresses):
        raise ValueError("CKAN URL must resolve only to public IP addresses")

    return value, host, str(next(iter(addresses)))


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


def _refresh_web_search_dataset(source_id, dataset_id, item):
    with transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE statintel.datasets
                SET description=%s,
                    publisher=%s,
                    retrieved_at=now(),
                    metadata=COALESCE(metadata, '{}'::jsonb) || %s::jsonb
                WHERE dataset_id=%s
                  AND source_id=%s
                  AND metadata->>'search_provider'='SearXNG'
                """,
                (
                    item["description"],
                    item["publisher"],
                    json.dumps(item["metadata"], default=str),
                    dataset_id,
                    source_id,
                ),
            )


def archive_kaggle_search(run_id, query, output):
    created_at = datetime.now(timezone.utc)
    filename = (
        f"kaggle_search_{created_at.strftime('%Y%m%dT%H%M%SZ')}_{run_id}.json"
    )
    path = KAGGLE_RESULTS_DIR / filename
    temporary_path = path.with_suffix(".json.tmp")
    archive = {
        "run_id": run_id,
        "query": query,
        "created_at": created_at.isoformat(),
        **output,
    }
    content = json.dumps(
        archive, ensure_ascii=False, indent=2, default=str
    ).encode("utf-8")
    if len(content) > MAX_KAGGLE_ARCHIVE_BYTES:
        raise RuntimeError("Kaggle search result exceeds the 5 MiB archive limit")

    KAGGLE_RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    try:
        temporary_path.write_bytes(content)
        temporary_path.replace(path)
    except OSError:
        temporary_path.unlink(missing_ok=True)
        raise

    return f"kaggle/results/{filename}"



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
        sid = register_source(
            "World Bank Open Data", "API", base
        )

        hits = []
        inserted = 0
        candidates = {}

        # Prioritas indikator perikanan yang sudah tervalidasi.
        fisheries_codes = [
            "ER.FSH.PROD.MT",
            "ER.FSH.AQUA.MT",
            "ER.FSH.CAPT.MT"
        ]

        fisheries_query = any(
            term in query.lower()
            for term in ["fish", "fisher", "aquaculture"]
        )

        # Ambil indikator prioritas secara langsung.
        if fisheries_query:
            for iid in fisheries_codes:
                response = requests.get(
                    f"{base}/indicator/{iid}",
                    params={"format": "json"},
                    timeout=REQUEST_TIMEOUT
                )
                response.raise_for_status()
                payload = response.json()

                if (
                    isinstance(payload, list)
                    and len(payload) > 1
                    and payload[1]
                ):
                    candidates[iid] = payload[1][0]

        # Perluas pencarian menggunakan kata kunci terkait.
        keywords = [query.lower()]

        if fisheries_query:
            keywords.extend([
                "fisheries",
                "fishery",
                "aquaculture",
                "capture fisheries",
                "fish production"
            ])

        keywords = list(dict.fromkeys(keywords))

        # Pindai katalog berdasarkan metadata pagination API.
        page = 1
        per_page = 1000
        max_pages = 1000

        while page <= max_pages:
            response = requests.get(
                base + "/indicator",
                params={
                    "format": "json",
                    "per_page": per_page,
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
                iid = indicator.get("id")
                name = indicator.get("name") or ""
                description = indicator.get("sourceNote") or ""

                searchable = (
                    name + " " + description
                ).lower()

                if iid and any(
                    keyword in searchable
                    for keyword in keywords
                ):
                    candidates.setdefault(iid, indicator)

            total_pages = int(meta.get("pages", page))

            if page >= total_pages:
                break

            page += 1

        existing_urls = {
            row[0] for row in q("SELECT source_url FROM statintel.datasets")
        }
        query_terms = [term for term in query.lower().split() if len(term) > 2]
        ordered_candidates = sorted(
            candidates.items(),
            key=lambda item: (
                -sum(
                    term in (item[1].get("name") or "").lower()
                    for term in query_terms
                ),
                f"{base}/country/IDN/indicator/{item[0]}?format=json"
                in existing_urls,
                item[0],
            ),
        )

        # Rank relevant matches first, then prefer unseen indicators for scheduled searches.
        for iid, indicator in ordered_candidates:
            if len(hits) >= limit:
                break

            name = indicator.get("name") or iid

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

        output = {
            "discovered": len(hits),
            "inserted": inserted,
            "duplicates": len(hits) - inserted,
            "catalog_candidates": len(candidates),
            "catalog_pages_scanned": page,
            "items": hits
        }

        finish_run(run_id, output)
        return {"run_id": run_id, **output}

    except Exception as exc:
        fail_run(run_id, exc)
        raise


def _safe_web_result_url(value):
    url = str(value or "").strip()
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower().rstrip(".")
    if (
        len(url) > 2048
        or parsed.scheme not in ("http", "https")
        or not host
        or parsed.username
        or parsed.password
        or host.endswith(".onion")
        or host == "localhost"
        or host.endswith(".localhost")
        or host.endswith(".local")
    ):
        return False
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return True
    return address.is_global


def discover_web(query="fisheries", limit=3, scopes=None):
    query = str(query).strip()
    limit = max(1, min(int(limit), 5))
    if not query:
        raise ValueError("Search query cannot be empty")

    searches = [
        ("user_query", query[:200]),
    ]
    scope_queries = {
        "global": (
            f"{query} fisheries catch aquaculture stock statistics "
            "(site:fao.org OR site:seaaroundus.org OR "
            "site:globalfishingwatch.org OR site:data.worldbank.org)"
        ),
        "southeast_asia": (
            f"{query} fisheries aquaculture statistics Southeast Asia ASEAN "
            "(site:seafdec.org OR site:asean.org OR site:fao.org)"
        ),
        "indonesia": (
            f"{query} perikanan kelautan statistik Indonesia "
            "(site:kkp.go.id OR site:bps.go.id OR site:data.go.id)"
        ),
        "west_java": (
            f"{query} perikanan kelautan statistik Jawa Barat "
            f"({JABAR_ADMINISTRATIONS}) "
            "(site:opendata.jabarprov.go.id OR site:jabarprov.go.id "
            "OR site:go.id)"
        ),
        "law": (
            f"{query} peraturan hukum perikanan kelautan "
            "(site:jdih.kkp.go.id OR site:jdih.jabarprov.go.id "
            "OR site:peraturan.bpk.go.id OR site:jdih.setneg.go.id "
            "OR site:fao.org/faolex)"
        ),
        "journals": (
            f"{query} fisheries marine science journal open access "
            "(site:doaj.org OR site:crossref.org OR site:openalex.org "
            "OR site:journal.ipb.ac.id)"
        ),
        "potential_methods": (
            f"{query} fisheries potential stock assessment CPUE MSY "
            "surplus production method "
            "(site:fao.org OR site:seafdec.org OR site:kkp.go.id "
            "OR site:journal.ipb.ac.id)"
        ),
    }
    selected_scopes = list(WEB_SEARCH_SCOPES if scopes is None else scopes)
    if len(selected_scopes) > len(WEB_SEARCH_SCOPES):
        raise ValueError("At most seven fisheries search scopes may be requested")
    if any(scope not in WEB_SEARCH_SCOPES for scope in selected_scopes):
        raise ValueError("Unsupported fisheries search scope")
    if len(set(selected_scopes)) != len(selected_scopes):
        raise ValueError("Fisheries search scopes must be unique")
    searches.extend(
        (scope, scope_queries[scope])
        for scope in selected_scopes
    )

    run_id = start_run(
        "WEB_SEARCH_DISCOVERY",
        {
            "query": query,
            "limit_per_query": limit,
            "provider": "Google and Bing",
            "scopes": selected_scopes,
        },
    )

    try:
        search_url = os.getenv(
            "SEARXNG_URL",
            "http://fisheries-searxng:8080/search",
        )
        if not _valid_http_url(search_url):
            raise ValueError("Invalid SearXNG search URL")
        source_id = register_source(
            "Google and Bing via local SearXNG",
            "SEARCH",
            "https://www.google.com",
        )

        found = {}
        search_runs = []
        for category, search_query in searches:
            response = requests.get(
                search_url,
                params={
                    "q": search_query,
                    "format": "json",
                    "engines": "google,bing",
                    "language": "all",
                    "safesearch": 2,
                },
                timeout=REQUEST_TIMEOUT,
            )
            response.raise_for_status()
            try:
                payload = response.json()
            except ValueError as exc:
                raise RuntimeError(
                    "SearXNG returned a non-JSON response"
                ) from exc
            results = payload.get("results") if isinstance(payload, dict) else None
            if not isinstance(results, list):
                raise RuntimeError("SearXNG returned an invalid response")
            engine_failures = payload.get("unresponsive_engines") or []

            accepted = 0
            for result in results:
                if not isinstance(result, dict):
                    continue
                source_url = str(result.get("url") or "").strip()
                title = str(result.get("title") or "").strip()
                if not _safe_web_result_url(source_url) or not title:
                    continue

                snippet = str(result.get("content") or "").strip()[:1500]
                existing = found.get(source_url)
                if existing:
                    if category not in existing["search_categories"]:
                        existing["search_categories"].append(category)
                    if not existing["description"] and snippet:
                        existing["description"] = snippet
                else:
                    found[source_url] = {
                        "id": source_url,
                        "title": title[:500],
                        "description": snippet,
                        "source_url": source_url,
                        "format": "html",
                        "publisher": urlparse(source_url).hostname,
                        "license": None,
                        "search_categories": [category],
                        "metadata": {
                            "search_provider": "SearXNG",
                            "search_engines": ["Google", "Bing"],
                            "search_query": search_query,
                            "search_run_id": run_id,
                            "search_category": category,
                            "geographic_scopes": selected_scopes,
                            "snippet": snippet,
                            "published_at": result.get("publishedDate"),
                            "retrieved_at": datetime.now(timezone.utc).isoformat(),
                            "license_review_required": True,
                            "content_unverified": True,
                        },
                    }
                accepted += 1
                if accepted >= limit:
                    break

            search_runs.append({
                "category": category,
                "query": search_query,
                "discovered": accepted,
                "engine_failures": engine_failures,
            })

        items = []
        inserted = 0
        for item in found.values():
            item["metadata"]["search_categories"] = item["search_categories"]
            dataset_id, created = register_dataset(source_id, item)
            if not created:
                _refresh_web_search_dataset(source_id, dataset_id, item)
            inserted += int(created)
            items.append({
                "dataset_id": dataset_id,
                "new": created,
                **item,
            })

        output = {
            "status": (
                "PARTIAL"
                if any(search["engine_failures"] for search in search_runs)
                else "SUCCEEDED"
            ),
            "provider": "Google and Bing via local SearXNG",
            "discovered": len(items),
            "inserted": inserted,
            "duplicates": len(items) - inserted,
            "searches": search_runs,
            "items": items,
        }
        finish_run(run_id, output)
        return {"run_id": run_id, **output}
    except (requests.RequestException, RuntimeError, ValueError) as exc:
        fail_run(run_id, exc)
        raise


def discover_ckan(base_url, query="fisheries", limit=10):
    base_url, hostname, address = _validate_public_ckan_url(base_url)
    parsed_url = urlparse(base_url)
    pinned_address = f"[{address}]" if ":" in address else address
    request_base_url = parsed_url._replace(netloc=pinned_address).geturl()
    query = str(query).strip()
    limit = _limit(limit)

    if not query:
        raise ValueError("Search query cannot be empty")

    run_id = start_run(
        "CKAN_DISCOVERY",
        {"base_url": base_url, "query": query, "limit": limit}
    )

    try:
        sid = register_source(base_url, "CKAN", base_url)

        with requests.Session() as session:
            session.trust_env = False
            session.mount(
                parsed_url.scheme + "://",
                _PinnedHostAdapter(hostname, parsed_url.scheme == "https"),
            )
            response = session.get(
                request_base_url + "/api/3/action/package_search",
                params={"q": query, "rows": limit},
                timeout=REQUEST_TIMEOUT,
                allow_redirects=False,
                headers={"Host": hostname},
            )
        if response.is_redirect:
            raise requests.exceptions.TooManyRedirects(
                "CKAN API redirects are not allowed"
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


def discover_kkp(limit=100):
    limit = _limit(limit)
    run_id = start_run("KKP_DISCOVERY", {"limit": limit})

    try:
        candidates = fetch_kkp_catalog()[:limit]
        catalog_url = "https://bursaikan.kkp.go.id/statistik-perikanan"
        source_id = register_source("KKP Bursa Ikan", "API", catalog_url)
        items = []
        failures = []
        inserted = 0

        for candidate in candidates:
            item_id = candidate["item_id"]
            try:
                payload, _ = fetch_kkp_dataset(item_id)
                source_item = payload["item"]
            except requests.HTTPError as exc:
                status_code = (
                    exc.response.status_code
                    if exc.response is not None
                    else None
                )
                failures.append({
                    "item_id": item_id,
                    "error": f"KKP returned HTTP {status_code or 'error'}",
                })
                continue
            except requests.RequestException as exc:
                failures.append({
                    "item_id": item_id,
                    "error": f"KKP request failed: {exc}",
                })
                continue
            except ValueError as exc:
                failures.append({"item_id": item_id, "error": str(exc)})
                continue

            title = str(source_item.get("judul") or "").strip()
            if not title:
                failures.append({
                    "item_id": item_id,
                    "error": "KKP response did not include a dataset title",
                })
                continue

            item = {
                "id": str(item_id),
                "title": title,
                "description": source_item.get("deskripsi"),
                "source_url": kkp_data_url(item_id),
                "format": "json",
                "publisher": source_item.get("instansi") or "KKP",
                "metadata": {
                    "adapter": "kkp",
                    "item_id": item_id,
                    "subject_id": candidate["subject_id"],
                    "subject": source_item.get("subjek"),
                    "year": source_item.get("tahun"),
                    "published_at": source_item.get("tanggal"),
                    "catalog_url": catalog_url,
                },
            }
            dataset_id, created = register_dataset(source_id, item)
            inserted += int(created)
            items.append({
                "dataset_id": dataset_id,
                "new": created,
                **item,
            })

        output = {
            "status": "PARTIAL" if failures else "SUCCEEDED",
            "discovered": len(items),
            "inserted": inserted,
            "duplicates": len(items) - inserted,
            "catalog_candidates": len(candidates),
            "failed_items": failures,
            "items": items,
        }
        finish_run(run_id, output)
        return {"run_id": run_id, **output}
    except (requests.RequestException, ValueError, RuntimeError) as exc:
        fail_run(run_id, exc)
        raise


def discover_kaggle(query="fisheries", limit=10):
    query = str(query).strip()
    limit = _limit(limit)

    if not query:
        raise ValueError("Search query cannot be empty")

    run_id = start_run(
        "KAGGLE_DISCOVERY",
        {"query": query, "limit": limit},
    )

    try:
        base_url = "https://www.kaggle.com/api/v1/datasets/list"
        source_id = register_source(
            "Kaggle Public Datasets",
            "API",
            base_url,
        )
        response = requests.get(
            base_url,
            params={"search": query, "page": 1},
            timeout=REQUEST_TIMEOUT,
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, list):
            raise RuntimeError("Kaggle dataset search returned an invalid response")

        items = []
        inserted = 0
        for candidate in payload:
            if not isinstance(candidate, dict) or candidate.get("isPrivate") is True:
                continue

            dataset_ref = str(candidate.get("ref") or "").strip()
            if not re.fullmatch(
                r"[A-Za-z0-9._-]+/[A-Za-z0-9._-]+",
                dataset_ref,
            ):
                continue

            title = str(
                candidate.get("title")
                or candidate.get("titleNullable")
                or ""
            ).strip()
            if not title:
                continue

            source_url = f"https://www.kaggle.com/datasets/{dataset_ref}"
            license_name = (
                candidate.get("licenseName")
                or candidate.get("licenseNameNullable")
            )
            item = {
                "id": dataset_ref,
                "title": title,
                "description": (
                    candidate.get("subtitle")
                    or candidate.get("subtitleNullable")
                ),
                "source_url": source_url,
                "format": "dataset",
                "license": license_name,
                "publisher": (
                    candidate.get("ownerName")
                    or candidate.get("ownerNameNullable")
                    or "Kaggle contributor"
                ),
                "metadata": {
                    "dataset_ref": dataset_ref,
                    "owner_ref": (
                        candidate.get("ownerRef")
                        or candidate.get("ownerRefNullable")
                    ),
                    "license_review_required": True,
                    "size_bytes": (
                        candidate.get("totalBytes")
                        or candidate.get("totalBytesNullable")
                    ),
                    "last_updated": candidate.get("lastUpdated"),
                    "download_count": candidate.get("downloadCount"),
                    "current_version": (
                        candidate.get("currentVersionNumber")
                        or candidate.get("currentVersionNumberNullable")
                    ),
                },
            }
            dataset_id, created = register_dataset(source_id, item)
            inserted += int(created)
            items.append({
                "dataset_id": dataset_id,
                "new": created,
                **item,
            })
            if len(items) >= limit:
                break

        output = {
            "status": "SUCCEEDED",
            "discovered": len(items),
            "inserted": inserted,
            "duplicates": len(items) - inserted,
            "items": items,
        }
        output["archive_file"] = archive_kaggle_search(
            run_id, query, output
        )
        finish_run(run_id, output)
        return {"run_id": run_id, **output}
    except (OSError, requests.RequestException, RuntimeError, ValueError) as exc:
        fail_run(run_id, exc)
        raise

