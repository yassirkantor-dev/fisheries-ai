import os
import time
import uuid
import html
from collections import defaultdict, deque

import requests
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse


INTERNAL_REPORT_URL = os.getenv(
    "INTERNAL_REPORT_URL",
    "http://statintel-api:8787/public/ai-report/latest",
)
INTERNAL_IFRKS_URL = os.getenv(
    "INTERNAL_IFRKS_URL",
    "http://statintel-api:8787/public/ifrks/query",
)
INTERNAL_FORUM_URL = os.getenv(
    "INTERNAL_FORUM_URL",
    "http://statintel-api:8787/public/forum",
)
INTERNAL_PUBLIC_DATA_URL = os.getenv(
    "INTERNAL_PUBLIC_DATA_URL",
    "http://statintel-api:8787/public",
).rstrip("/")
INTERNAL_AUTH_URL = os.getenv(
    "INTERNAL_AUTH_URL",
    "http://statintel-api:8787/auth",
).rstrip("/")
DISCORD_INVITE_URL = os.getenv(
    "DISCORD_INVITE_URL",
    "https://discord.com/app",
).strip()
FISHERIES_SITE_ORIGIN = os.getenv(
    "FISHERIES_SITE_ORIGIN",
    "https://fisheries-ai.my.id",
).rstrip("/")

app = FastAPI(
    title="Fisheries Public Report",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        origin
        for origin in (FISHERIES_SITE_ORIGIN,)
        if origin
    ],
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


search_attempts = defaultdict(deque)
SEARCH_RATE_LIMIT = 8
SEARCH_WINDOW_SECONDS = 60


def _check_search_rate_limit(request: Request):
    client = request.client.host if request.client else "unknown"
    now = time.monotonic()
    attempts = search_attempts[client]
    while attempts and now - attempts[0] > SEARCH_WINDOW_SECONDS:
        attempts.popleft()
    if len(attempts) >= SEARCH_RATE_LIMIT:
        raise HTTPException(
            status_code=429,
            detail="Terlalu banyak permintaan. Coba lagi setelah satu menit.",
        )
    attempts.append(now)


def _auth_request(path, request, method, payload=None):
    headers = {}
    authorization = request.headers.get("authorization")
    if authorization:
        headers["Authorization"] = authorization
    try:
        response = requests.request(
            method,
            INTERNAL_AUTH_URL + path,
            params=request.query_params,
            json=payload,
            headers=headers,
            timeout=15,
        )
    except requests.RequestException as exc:
        raise HTTPException(status_code=503, detail="Layanan akun sementara tidak tersedia.") from exc
    try:
        result = response.json()
    except ValueError as exc:
        raise HTTPException(
            status_code=502,
            detail="Layanan akun mengembalikan format yang tidak valid.",
        ) from exc
    if not response.ok:
        detail = result.get("detail") if isinstance(result, dict) else None
        raise HTTPException(
            status_code=response.status_code,
            detail=detail or "Permintaan akun gagal.",
        )
    return JSONResponse(result, headers={"Cache-Control": "no-store"})


@app.post("/auth/forum-register")
def public_forum_register(payload: dict, request: Request):
    _check_search_rate_limit(request)
    return _auth_request("/forum-register", request, "POST", payload)


@app.post("/auth/login")
def public_auth_login(payload: dict, request: Request):
    _check_search_rate_limit(request)
    return _auth_request("/login", request, "POST", payload)


@app.post("/auth/verify-email")
def public_auth_verify_email(request: Request):
    return _auth_request("/verify-email", request, "POST")


@app.post("/auth/exchange")
def public_auth_exchange(payload: dict, request: Request):
    _check_search_rate_limit(request)
    return _auth_request("/exchange", request, "POST", payload)


@app.get("/auth/{provider}/start")
def public_oauth_start(provider: str, request: Request):
    try:
        response = requests.get(
            INTERNAL_AUTH_URL + f"/{provider}/start",
            timeout=15,
            allow_redirects=False,
        )
    except requests.RequestException as exc:
        raise HTTPException(status_code=503, detail="Pendaftaran Discord sementara tidak tersedia.") from exc
    try:
        payload = response.json()
    except ValueError as exc:
        raise HTTPException(status_code=502, detail="Layanan Discord mengembalikan respons tidak valid.") from exc
    if not response.ok:
        detail = payload.get("detail") if isinstance(payload, dict) else None
        raise HTTPException(status_code=response.status_code, detail=detail or "Pendaftaran Discord gagal.")
    return JSONResponse(payload, headers={"Cache-Control": "no-store"})


@app.get("/auth/{provider}/callback")
def public_oauth_callback(provider: str, request: Request):
    try:
        response = requests.get(
            INTERNAL_AUTH_URL + f"/{provider}/callback",
            params=request.query_params,
            timeout=15,
            allow_redirects=False,
        )
    except requests.RequestException as exc:
        raise HTTPException(status_code=503, detail="Verifikasi Discord tidak dapat dijangkau.") from exc
    location = response.headers.get("location")
    if response.is_redirect and location:
        return RedirectResponse(location=location, status_code=response.status_code)
    try:
        payload = response.json()
    except ValueError as exc:
        raise HTTPException(status_code=502, detail="Callback Discord mengembalikan respons tidak valid.") from exc
    detail = payload.get("detail") if isinstance(payload, dict) else None
    raise HTTPException(status_code=response.status_code, detail=detail or "Callback Discord gagal.")


@app.get("/auth/me")
def public_auth_profile(request: Request):
    return _auth_request("/me", request, "GET")


@app.get("/auth/forum-applications")
def public_forum_applications(request: Request):
    return _auth_request("/forum-applications", request, "GET")


@app.post("/auth/forum-applications/{user_id}/approve")
def public_forum_approve(user_id: int, request: Request):
    return _auth_request(f"/forum-applications/{user_id}/approve", request, "POST")


def _public_data(path, params=None):
    try:
        response = requests.get(
            INTERNAL_PUBLIC_DATA_URL + path,
            params=params,
            timeout=10,
        )
    except requests.RequestException as exc:
        raise HTTPException(
            status_code=503,
            detail="Data publik sementara tidak dapat dimuat.",
        ) from exc
    try:
        payload = response.json()
    except ValueError as exc:
        raise HTTPException(
            status_code=502,
            detail="Layanan data publik mengembalikan format yang tidak valid.",
        ) from exc
    if not response.ok:
        detail = payload.get("detail") if isinstance(payload, dict) else None
        raise HTTPException(
            status_code=response.status_code,
            detail=detail or "Permintaan data publik gagal.",
        )
    return JSONResponse(payload, headers={"Cache-Control": "no-store"})


@app.get("/public/summary")
def public_summary():
    return _public_data("/summary")


@app.get("/public/datasets")
def public_datasets():
    return _public_data("/datasets")


@app.get("/public/observations")
def public_observations(
    category: str | None = None,
    limit: int = Query(default=1000, ge=1, le=5000),
):
    params = {"limit": limit}
    if category:
        params["category"] = category
    return _public_data("/observations", params)


@app.get("/public/site-content")
def public_site_content(
    content_type: str | None = Query(default=None, max_length=16),
    limit: int = Query(default=100, ge=1, le=200),
):
    params = {"limit": limit}
    if content_type:
        params["content_type"] = content_type
    return _public_data("/site-content", params)


@app.get("/public/ai-report/latest")
@app.get("/report/latest")
def latest_report():
    try:
        response = requests.get(INTERNAL_REPORT_URL, timeout=8)
    except requests.RequestException as exc:
        raise HTTPException(
            status_code=503,
            detail="Laporan publik sementara tidak dapat dimuat.",
        ) from exc
    if response.status_code == 404:
        raise HTTPException(status_code=404, detail="Laporan AI belum tersedia.")
    if not response.ok:
        raise HTTPException(
            status_code=503,
            detail="Layanan laporan publik sementara tidak tersedia.",
        )
    try:
        report = response.json()
    except ValueError as exc:
        raise HTTPException(
            status_code=502,
            detail="Layanan laporan mengembalikan format yang tidak valid.",
        ) from exc
    return JSONResponse(
        report,
        headers={"Cache-Control": "no-store"},
    )


@app.get("/health")
def health():
    return {"ok": True}


@app.post("/search")
def public_search(payload: dict, request: Request):
    _check_search_rate_limit(request)
    question = str(payload.get("question") or payload.get("query") or "").strip()
    if len(question) < 3:
        raise HTTPException(status_code=400, detail="Masukkan pertanyaan minimal 3 karakter.")
    if len(question) > 1000:
        raise HTTPException(status_code=400, detail="Pertanyaan maksimal 1000 karakter.")

    allowed_regions = {
        "international",
        "indonesia",
        "jawa_barat",
        "kabupaten_kota_jawa_barat",
    }
    region = str(payload.get("region") or "indonesia")
    if region not in allowed_regions:
        region = "indonesia"

    district = payload.get("district")
    district = str(district).strip()[:100] if district else None
    allowed_types = {"regulation", "statistics", "research", "journal", "dataset"}
    data_types = [
        value
        for value in payload.get("data_types") or ["statistics", "research"]
        if value in allowed_types
    ]
    allowed_sources = {"government", "journal", "research", "kaggle", "international"}
    source_types = [
        value
        for value in payload.get("source_types") or ["government", "research", "kaggle"]
        if value in allowed_sources
    ]

    body = {
        "question": question,
        "region": region,
        "district": district,
        "data_types": data_types[:5] or ["statistics", "research"],
        "source_types": source_types[:5] or ["government", "research", "kaggle"],
    }
    period_start = payload.get("period_start")
    period_end = payload.get("period_end")
    if isinstance(period_start, int) and 1900 <= period_start <= 2100:
        body["period_start"] = period_start
    if isinstance(period_end, int) and 1900 <= period_end <= 2100:
        body["period_end"] = period_end

    try:
        response = requests.post(
            INTERNAL_IFRKS_URL,
            json=body,
            timeout=240,
        )
        response.raise_for_status()
        return JSONResponse(
            response.json(),
            headers={"Cache-Control": "no-store"},
        )
    except requests.Timeout:
        raise HTTPException(
            status_code=504,
            detail="Pencarian AI membutuhkan waktu terlalu lama. Sederhanakan pertanyaan lalu coba lagi.",
        )
    except requests.RequestException:
        raise HTTPException(
            status_code=503,
            detail="Mesin pencarian AI sementara tidak dapat dijangkau.",
        )
    except ValueError:
        raise HTTPException(
            status_code=502,
            detail="Mesin pencarian AI mengembalikan format yang tidak valid.",
        )


@app.get("/forum/threads")
def public_forum_threads(request: Request):
    _check_search_rate_limit(request)
    try:
        response = requests.get(
            INTERNAL_FORUM_URL + "/threads",
            timeout=10,
        )
        response.raise_for_status()
        return JSONResponse(
            response.json(),
            headers={"Cache-Control": "no-store"},
        )
    except requests.RequestException:
        raise HTTPException(
            status_code=503,
            detail="Forum sementara tidak dapat dijangkau.",
        )
    except ValueError:
        raise HTTPException(
            status_code=502,
            detail="Forum mengembalikan format yang tidak valid.",
        )


@app.post("/forum/threads")
def public_forum_create_thread(payload: dict, request: Request):
    _check_search_rate_limit(request)
    title = str(payload.get("title") or "").strip()
    author_name = str(payload.get("author_name") or "").strip()
    body = str(payload.get("body") or "").strip()
    if not 3 <= len(title) <= 160:
        raise HTTPException(status_code=400, detail="Judul forum harus 3-160 karakter.")
    if not 2 <= len(author_name) <= 80:
        raise HTTPException(status_code=400, detail="Nama penulis harus 2-80 karakter.")
    if not 3 <= len(body) <= 3000:
        raise HTTPException(status_code=400, detail="Isi topik harus 3-3000 karakter.")
    try:
        response = requests.post(
            INTERNAL_FORUM_URL + "/threads",
            json={
                "title": title,
                "author_name": author_name,
                "body": body,
            },
            headers={"Authorization": request.headers.get("authorization", "")},
            timeout=15,
        )
        response.raise_for_status()
        return JSONResponse(
            response.json(),
            headers={"Cache-Control": "no-store"},
        )
    except requests.HTTPError as exc:
        status = exc.response.status_code if exc.response is not None else 503
        try:
            detail = exc.response.json().get("detail")
        except (AttributeError, ValueError):
            detail = None
        raise HTTPException(status_code=status, detail=detail or "Topik forum tidak dapat disimpan.")
    except requests.RequestException:
        raise HTTPException(status_code=503, detail="Topik forum tidak dapat disimpan.")
    except ValueError:
        raise HTTPException(status_code=502, detail="Respons forum tidak valid.")


@app.post("/forum/threads/{thread_id}/replies")
def public_forum_create_reply(thread_id: str, payload: dict, request: Request):
    _check_search_rate_limit(request)
    try:
        uuid.UUID(thread_id)
    except (ValueError, AttributeError):
        raise HTTPException(status_code=400, detail="ID topik forum tidak valid.")
    author_name = str(payload.get("author_name") or "").strip()
    body = str(payload.get("body") or "").strip()
    if not 2 <= len(author_name) <= 80:
        raise HTTPException(status_code=400, detail="Nama penulis harus 2-80 karakter.")
    if not 2 <= len(body) <= 2000:
        raise HTTPException(status_code=400, detail="Balasan harus 2-2000 karakter.")
    try:
        response = requests.post(
            INTERNAL_FORUM_URL + "/threads/" + thread_id + "/replies",
            json={
                "author_name": author_name,
                "body": body,
            },
            headers={"Authorization": request.headers.get("authorization", "")},
            timeout=15,
        )
        response.raise_for_status()
        return JSONResponse(
            response.json(),
            headers={"Cache-Control": "no-store"},
        )
    except requests.HTTPError as exc:
        if exc.response is not None and exc.response.status_code == 404:
            raise HTTPException(status_code=404, detail="Topik forum tidak ditemukan.")
        status = exc.response.status_code if exc.response is not None else 503
        try:
            detail = exc.response.json().get("detail")
        except (AttributeError, ValueError):
            detail = None
        raise HTTPException(
            status_code=status,
            detail=detail or "Balasan forum tidak dapat disimpan.",
        )
    except requests.RequestException:
        raise HTTPException(status_code=503, detail="Balasan forum tidak dapat disimpan.")
    except ValueError:
        raise HTTPException(status_code=502, detail="Respons forum tidak valid.")


@app.get("/widget", response_class=HTMLResponse)
def search_widget():
    return HTMLResponse(
        WIDGET_HTML.replace(
            "{{DISCORD_INVITE_URL}}",
            DISCORD_INVITE_URL,
        )
    )


@app.get("/", response_class=HTMLResponse)
def public_root():
    return search_widget()


@app.get("/dashboard", response_class=HTMLResponse)
def public_dashboard():
    try:
        response = requests.get(INTERNAL_REPORT_URL, timeout=8)
        response.raise_for_status()
        report = response.json()
    except (requests.RequestException, ValueError):
        report = {
            "data": {"metrics": {}, "categories": [], "time_series": []},
            "ai_summary": "Data publik belum tersedia. Silakan coba kembali setelah sinkronisasi.",
            "source_urls": [],
        }

    data = report.get("data") or {}
    metrics = data.get("metrics") or {}
    categories = data.get("categories") or []
    time_series = data.get("time_series") or []

    metric_cards = "".join(
        [
            f'<div class="metric"><b>{html.escape(str(metrics.get("validated_datasets", 0)))}</b><span>dataset tervalidasi</span></div>',
            f'<div class="metric"><b>{html.escape(str(metrics.get("records", 0)))}</b><span>baris data</span></div>',
            f'<div class="metric"><b>{html.escape(str(metrics.get("observations", 0)))}</b><span>observasi terstandardisasi</span></div>',
        ]
    )

    category_items = "".join(
        [
            f'<div class="category"><span>{html.escape(str(item.get("category", "")))}</span>'
            f'<b>{html.escape(str(item.get("count", 0)))}</b></div>'
            for item in categories
        ]
    )

    series_cards = []
    for series in time_series:
        points = series.get("points") or []
        point_items = "".join(
            [
                f'<li><span>{html.escape(str(point.get("year", "")))}</span>'
                f'<b>{html.escape(str(point.get("value", "")))}</b></li>'
                for point in points
            ]
        )
        latest_year = html.escape(str(series.get("latest_year", "")))
        latest_value = html.escape(str(series.get("latest_value", "")))
        unit = html.escape(str(series.get("unit", "")))
        series_cards.append(
            '<section class="panel">'
            f'<h2>{html.escape(str(series.get("label", "Indikator")))}</h2>'
            f'<p>{latest_year} · <strong>{latest_value} {unit}</strong></p>'
            f'<ol class="series">{point_items}</ol>'
            '</section>'
        )

    source_links = "".join(
        [
            f'<li><a href="{html.escape(str(url))}" target="_blank" rel="noopener noreferrer">'
            f'{html.escape(str(url))}</a></li>'
            for url in (report.get("source_urls") or [])
            if str(url).strip()
        ]
    )

    report_html = f"""<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Dashboard Fisheries Intelligence</title>
  <style>
    *{{box-sizing:border-box}}
    body{{margin:0;font-family:Arial,Helvetica,sans-serif;background:linear-gradient(145deg,#edf9f7,#dff1f4 58%,#edf8f5);color:#17334b}}
    .fai-nav{{position:sticky;top:0;z-index:20;display:flex;gap:8px;margin:0;padding:10px calc((100% - 1120px)/2);background:#087e89;border-bottom:1px solid #6dc7c2}}
    .fai-nav a{{display:inline-flex;align-items:center;min-height:40px;padding:9px 14px;border-radius:8px;text-decoration:none;font-weight:bold}}
    .fai-search{{background:#fff;color:#087e89}}
    .fai-dashboard{{background:#06384a;color:#fff;box-shadow:inset 0 0 0 1px #6dc7c2}}
    main{{max-width:1120px;margin:18px auto 40px}}
    .hero{{padding:28px;border-radius:18px;background:linear-gradient(120deg,#073b68,#087d88 62%,#12a88f);color:#fff}}
    .hero h1{{margin:0 0 8px}}
    .hero p{{margin:0;max-width:760px;line-height:1.6}}
    .metrics{{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin:14px 0}}
    .metric,.panel,.sources{{border:1px solid #dceaf0;border-radius:14px;background:#fff;box-shadow:0 8px 22px rgba(13,57,79,.08)}}
    .metric{{padding:16px}}
    .metric b{{display:block;color:#087e89;font-size:28px}}
    .grid{{display:grid;grid-template-columns:1.35fr .65fr;gap:12px}}
    .panel{{padding:16px}}
    .panel h2{{margin-top:0;color:#143b58}}
    .series{{list-style:none;margin:0;padding:0;display:grid;gap:7px}}
    .series li{{display:flex;justify-content:space-between;border-bottom:1px solid #edf3f5;padding:6px 0}}
    .categories{{display:grid;gap:7px}}
    .category{{display:flex;justify-content:space-between;padding:8px 10px;border-radius:8px;background:#eef7f9}}
    .sources{{margin-top:12px;padding:16px}}
    .sources ul{{margin:8px 0 0;padding-left:18px}}
    .sources a{{color:#087b86}}
    @media(max-width:1160px){{.fai-nav{{padding-left:14px;padding-right:14px}}main{{margin:12px}}}}
    @media(max-width:720px){{.metrics,.grid{{grid-template-columns:1fr}}.hero{{padding:20px}}}}
  </style>
</head>
<body>
  <nav class="fai-nav" aria-label="Navigasi Fisheries Intelligence">
    <a class="fai-search" href="/">Mesin Pencari</a>
    <a class="fai-dashboard" href="/dashboard">Dashboard Data Visual</a>
  </nav>
  <main>
    <section class="hero">
      <h1>Dashboard Fisheries Intelligence</h1>
      <p>{html.escape(str(report.get("ai_summary", "Ringkasan data belum tersedia.")))}</p>
    </section>
    <section class="metrics">{metric_cards}</section>
    <section class="grid">
      <div>{''.join(series_cards)}</div>
      <aside>
        <section class="panel">
          <h2>Komposisi katalog</h2>
          <div class="categories">{category_items or '<div class="category"><span>Belum tersedia</span><b>0</b></div>'}</div>
        </section>
        <section class="sources">
          <strong>Sumber resmi</strong>
          <ul>{source_links or '<li>Belum ada URL sumber.</li>'}</ul>
        </section>
      </aside>
    </section>
  </main>
</body>
</html>"""
    return HTMLResponse(report_html)


@app.get("/p/dashboard-fisheries-intelligence.html", response_class=HTMLResponse)
def public_dashboard_alias():
    return public_dashboard()


@app.get("/assets/bang-ikan-fishing-emblem.png")
def bang_ikan_emblem():
    return FileResponse(
        os.path.join(
            os.path.dirname(__file__),
            "assets",
            "bang-ikan-fishing-emblem.png",
        ),
        media_type="image/png",
    )


@app.get("/assets/fisheries-header.svg")
def fisheries_header():
    return FileResponse(
        os.path.join(
            os.path.dirname(__file__),
            "assets",
            "fisheries-header.svg",
        ),
        media_type="image/svg+xml",
    )


WIDGET_HTML = r"""<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Fisheries AI Indonesia</title>
  <style>
    :root { color-scheme: light; --blue:#0b5c76; --cyan:#dff3f7; --ink:#17313a; --line:#b8d5dc; }
    * { box-sizing:border-box }
    body { margin:0; font-family:Arial,sans-serif; background:#eef7f9; color:var(--ink) }
    .fai-widget { max-width:760px; margin:0 auto; background:#fff; border:1px solid var(--line); border-radius:14px; overflow:hidden }
    .fai-header { position:relative; min-height:150px; overflow:hidden; padding:24px 230px 24px 22px; background:linear-gradient(135deg,#062f4a 0%,#087b91 58%,#10a09a 100%); color:#fff }
    .fai-header h1 { margin:0 0 7px; font-size:24px }
    .fai-header p { max-width:390px; margin:0; opacity:.94; font-size:13px; line-height:1.5 }
    .fai-visual { position:absolute; right:10px; top:4px; width:210px; height:142px }
    .fai-fish { animation:faiFloat 5s ease-in-out infinite }
    .fai-wave { opacity:.72 }
    .fai-bubble { animation:faiBubble 3.2s ease-in-out infinite }
    @keyframes faiFloat { 0%,100%{transform:translateY(0)} 50%{transform:translateY(-7px)} }
    @keyframes faiBubble { 0%,100%{opacity:.45;transform:translateY(3px)} 50%{opacity:1;transform:translateY(-8px)} }
    .fai-form { display:grid; gap:10px; padding:16px }
    .fai-controls { display:grid; grid-template-columns:1fr 1fr; gap:8px }
    textarea,select,button { width:100%; border-radius:8px; border:1px solid var(--line); font:inherit }
    textarea { min-height:82px; resize:vertical; padding:11px }
    select { height:40px; padding:8px }
    button { height:42px; border:0; background:var(--blue); color:#fff; font-weight:700; cursor:pointer }
    button:disabled { opacity:.65; cursor:wait }
    .fai-result { display:none; margin:0 16px 16px; padding:14px; border-radius:10px; background:var(--cyan); line-height:1.55 }
    .fai-result h2 { font-size:16px; margin:0 0 8px }
    .fai-result h3 { font-size:14px; margin:12px 0 5px }
    .fai-result a { color:#075f78; overflow-wrap:anywhere }
    .fai-error { display:none; margin:0 16px 16px; padding:12px; border-left:4px solid #a33; background:#fff1f1 }
    .fai-loading { display:none; margin:0 16px 16px; color:#315d68 }
    .fai-data-source { font-size:12px; margin-top:12px; opacity:.8 }
    .fai-community { margin:16px; border-top:1px solid var(--line); padding:16px 0 4px }
    .fai-community-head { display:flex; align-items:center; gap:12px; margin:0 16px 12px }
    .fai-community-head img { width:82px; height:82px; border-radius:50%; object-fit:cover; border:3px solid var(--cyan) }
    .fai-community-head h2 { margin:0 0 3px; font-size:17px }
    .fai-community-head p { margin:0; font-size:12px; color:#5a7280 }
    .fai-forum-form { display:grid; gap:8px; margin:0 16px 14px }
    .fai-forum-form input, .fai-forum-form textarea { width:100%; border:1px solid var(--line); border-radius:8px; padding:9px; font:inherit }
    .fai-forum-form input { height:40px }
    .fai-forum-form textarea { min-height:70px; resize:vertical }
    .fai-rules { margin:0 16px 12px; padding:10px 12px; border-radius:8px; background:#eef7f9; font-size:12px }
    .fai-thread { margin:0 16px 10px; border:1px solid var(--line); border-radius:10px; padding:12px }
    .fai-thread h3 { margin:0 0 5px; font-size:14px }
    .fai-thread-meta { font-size:11px; color:#607785 }
    .fai-thread-body { margin:8px 0; white-space:pre-wrap; line-height:1.45 }
    .fai-reply { margin:7px 0 0 10px; padding:8px 10px; border-left:3px solid #78bac3; background:#f7fbfc }
    .fai-reply-form { display:grid; grid-template-columns:130px 1fr auto; gap:6px; margin-top:8px }
    .fai-reply-form input, .fai-reply-form button { height:38px }
    .fai-reply-form input { border:1px solid var(--line); border-radius:7px; padding:8px }
    @media(max-width:560px){
      .fai-controls,.fai-reply-form{grid-template-columns:1fr}
      .fai-header{min-height:210px;padding:20px 18px 155px}
      .fai-header h1{font-size:21px}
      .fai-visual{right:50%;top:auto;bottom:-2px;transform:translateX(50%)}
    }
  </style>
</head>
<body>
  <main class="fai-widget">
    <header class="fai-header">
      <h1>Fisheries AI Indonesia</h1>
      <p>Pencarian data perikanan, regulasi, penelitian, dan sumber resmi.</p>
      <svg class="fai-visual" viewBox="0 0 210 142" role="img" aria-label="Ilustrasi ikan laut dan gelombang perikanan">
        <circle class="fai-bubble" cx="178" cy="24" r="4" fill="#dff9f4" opacity=".7"/>
        <circle class="fai-bubble" cx="194" cy="48" r="2.5" fill="#dff9f4" opacity=".8"/>
        <path class="fai-wave" d="M4 122c32-17 58 17 91-2s59-13 111 3v19H4z" fill="#83d7ce"/>
        <path d="M12 132c29-12 58 10 88-3s63-8 104 3" fill="none" stroke="#daf7f3" stroke-width="3" opacity=".9"/>
        <g class="fai-fish">
          <path d="M38 67c23-30 72-31 112 3-31 38-83 42-112 7z" fill="#e8f9f7"/>
          <path d="M143 69l48-28-13 31 13 31z" fill="#f4c95f"/>
          <path d="M85 45l22 23-34 10z" fill="#45bfae"/>
          <path d="M44 71c28-11 69-10 104 1" fill="none" stroke="#178ca0" stroke-width="3"/>
          <circle cx="63" cy="62" r="6" fill="#062f4a"/>
          <circle cx="61" cy="60" r="1.5" fill="#fff"/>
          <path d="M40 81c13 4 23 4 34 1" fill="none" stroke="#062f4a" stroke-width="3" stroke-linecap="round"/>
          <path d="M107 43l12-13 8 14" fill="#eabf55"/>
          <path d="M92 105l20-21 17 22" fill="#45bfae"/>
        </g>
        <g fill="#eafaf8">
          <path d="M18 24c8-8 16-8 23 0-8 5-15 5-23 0z"/>
          <path d="M169 112c7-7 14-7 21 0-7 5-14 5-21 0z"/>
        </g>
      </svg>
    </header>
    <form id="fai-form" class="fai-form">
      <textarea id="fai-question" maxlength="1000" required placeholder="Contoh: Bagaimana data produksi perikanan tangkap Jawa Barat dan dasar hukumnya?"></textarea>
      <div class="fai-controls">
        <select id="fai-region" aria-label="Wilayah">
          <option value="indonesia">Nasional Indonesia</option>
          <option value="jawa_barat">Provinsi Jawa Barat</option>
          <option value="kabupaten_kota_jawa_barat">Kabupaten/Kota Jawa Barat</option>
          <option value="international">Internasional</option>
        </select>
        <button id="fai-submit" type="submit">Cari dengan AI</button>
      </div>
    </form>
    <div id="fai-loading" class="fai-loading">Mencari data dan menyusun jawaban...</div>
    <div id="fai-error" class="fai-error" role="alert"></div>
    <section id="fai-result" class="fai-result" aria-live="polite"></section>
    <section class="fai-community" aria-label="Forum diskusi Fisheries AI">
      <div class="fai-community-head">
        <img src="/assets/bang-ikan-fishing-emblem.png" alt="Bang Ikan Fishing Emblem">
        <div>
          <h2>Forum Diskusi Fisheries Intelligence</h2>
          <p>Bang Ikan — Administrator • Diskusi terhubung dengan database Docker.</p>
        </div>
      </div>
      <div style="margin:0 16px 12px">
        <a href="{{DISCORD_INVITE_URL}}" target="_blank" rel="noopener noreferrer"
           style="display:inline-block;padding:8px 12px;border-radius:8px;background:#5865F2;color:#fff;text-decoration:none;font-weight:700">
          Buka Diskusi Discord
        </a>
      </div>
      <div class="fai-rules">
        <strong>Aturan forum:</strong> gunakan sumber, hindari SARA, spam, dan klaim tanpa bukti.
        Bedakan data resmi, jurnal, dan metadata komunitas. Moderator dapat menyembunyikan konten menyesatkan.
      </div>
      <form id="fai-thread-form" class="fai-forum-form">
        <input id="fai-thread-author" maxlength="80" required placeholder="Nama Anda">
        <input id="fai-thread-title" maxlength="160" required placeholder="Judul diskusi">
        <textarea id="fai-thread-body" maxlength="3000" required placeholder="Tulis topik, pertanyaan, atau temuan dengan URL sumber..."></textarea>
        <button type="submit">Publikasikan Topik</button>
      </form>
      <div id="fai-forum-error" class="fai-error" role="alert"></div>
      <div id="fai-threads" aria-live="polite"></div>
    </section>
  </main>
  <script>
    const form = document.getElementById('fai-form');
    const question = document.getElementById('fai-question');
    const region = document.getElementById('fai-region');
    const submit = document.getElementById('fai-submit');
    const loading = document.getElementById('fai-loading');
    const errorBox = document.getElementById('fai-error');
    const resultBox = document.getElementById('fai-result');

    function addHeading(container, text) {
      const h = document.createElement('h3');
      h.textContent = text;
      container.appendChild(h);
    }

    function addText(container, text) {
      const p = document.createElement('p');
      p.textContent = text || 'Tidak tersedia.';
      container.appendChild(p);
    }

    form.addEventListener('submit', async event => {
      event.preventDefault();
      submit.disabled = true;
      loading.style.display = 'block';
      errorBox.style.display = 'none';
      resultBox.style.display = 'none';
      resultBox.replaceChildren();

      try {
        const response = await fetch('/search', {
          method:'POST',
          headers:{'Content-Type':'application/json'},
          body:JSON.stringify({
            question:question.value,
            region:region.value,
            data_types:['statistics','regulation','research','journal','dataset'],
            source_types:['government','research','journal','kaggle','international']
          })
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || 'Pencarian gagal.');
        const answer = data.answer || {};

        const title = document.createElement('h2');
        title.textContent = 'Hasil Pencarian AI';
        resultBox.appendChild(title);
        addHeading(resultBox, 'Ringkasan');
        addText(resultBox, answer.summary);
        addHeading(resultBox, 'Analisis');
        addText(resultBox, answer.analysis);
        addHeading(resultBox, 'Hubungan data');
        addText(resultBox, answer.correlation);
        addHeading(resultBox, 'Analisis kebijakan');
        addText(resultBox, answer.policy_analysis);
        addHeading(resultBox, 'Kesimpulan');
        addText(resultBox, answer.conclusion);
        addHeading(resultBox, 'Rekomendasi');
        addText(resultBox, answer.recommendation);

        if (Array.isArray(answer.sources) && answer.sources.length) {
          addHeading(resultBox, 'Sumber');
          const list = document.createElement('ul');
          answer.sources.forEach(source => {
            if (!source.url) return;
            const item = document.createElement('li');
            const link = document.createElement('a');
            link.href = source.url;
            link.target = '_blank';
            link.rel = 'noopener noreferrer';
            link.textContent = source.title || source.url;
            item.appendChild(link);
            list.appendChild(item);
          });
          resultBox.appendChild(list);
        }
        const quality = document.createElement('div');
        quality.className = 'fai-data-source';
        quality.textContent = 'Status data: ' + (data.status === 'success' ? 'tercukupi' : 'sebagian');
        resultBox.appendChild(quality);
        resultBox.style.display = 'block';
      } catch (error) {
        errorBox.textContent = error.message;
        errorBox.style.display = 'block';
      } finally {
        loading.style.display = 'none';
        submit.disabled = false;
      }
    });

    const threadsBox = document.getElementById('fai-threads');
    const threadForm = document.getElementById('fai-thread-form');
    const forumError = document.getElementById('fai-forum-error');

    function makeText(tag, className, text) {
      const element = document.createElement(tag);
      if (className) element.className = className;
      element.textContent = text || '';
      return element;
    }

    async function loadThreads() {
      try {
        const response = await fetch('/forum/threads');
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || 'Forum tidak dapat dimuat.');
        threadsBox.replaceChildren();
        (data.threads || []).forEach(thread => {
          const card = document.createElement('article');
          card.className = 'fai-thread';
          card.appendChild(makeText('h3', '', thread.title));
          card.appendChild(makeText(
            'div',
            'fai-thread-meta',
            'oleh ' + thread.author_name
          ));
          card.appendChild(makeText('div', 'fai-thread-body', thread.body));

          (thread.replies || []).forEach(reply => {
            const item = document.createElement('div');
            item.className = 'fai-reply';
            item.appendChild(makeText(
              'div',
              'fai-thread-meta',
              'Balasan oleh ' + reply.author_name
            ));
            item.appendChild(makeText('div', 'fai-thread-body', reply.body));
            card.appendChild(item);
          });

          const replyForm = document.createElement('form');
          replyForm.className = 'fai-reply-form';
          const author = document.createElement('input');
          author.required = true;
          author.maxLength = 80;
          author.placeholder = 'Nama Anda';
          const body = document.createElement('input');
          body.required = true;
          body.maxLength = 2000;
          body.placeholder = 'Tulis balasan';
          const button = document.createElement('button');
          button.type = 'submit';
          button.textContent = 'Balas';
          replyForm.append(author, body, button);
          replyForm.addEventListener('submit', async event => {
            event.preventDefault();
            button.disabled = true;
            try {
              const replyResponse = await fetch('/forum/threads/' + thread.thread_id + '/replies', {
                method: 'POST',
                headers: {'Content-Type':'application/json'},
                body: JSON.stringify({author_name: author.value, body: body.value})
              });
              const replyData = await replyResponse.json();
              if (!replyResponse.ok) throw new Error(replyData.detail || 'Balasan gagal disimpan.');
              author.value = '';
              body.value = '';
              await loadThreads();
            } catch (error) {
              forumError.textContent = error.message;
              forumError.style.display = 'block';
            } finally {
              button.disabled = false;
            }
          });
          card.appendChild(replyForm);
          threadsBox.appendChild(card);
        });
        if (!threadsBox.children.length) {
          threadsBox.appendChild(makeText(
            'div',
            'fai-data-source',
            'Belum ada topik. Jadilah yang pertama memulai diskusi.'
          ));
        }
        forumError.style.display = 'none';
      } catch (error) {
        forumError.textContent = error.message;
        forumError.style.display = 'block';
      }
    }

    threadForm.addEventListener('submit', async event => {
      event.preventDefault();
      const button = threadForm.querySelector('button');
      button.disabled = true;
      try {
        const response = await fetch('/forum/threads', {
          method: 'POST',
          headers: {'Content-Type':'application/json'},
          body: JSON.stringify({
            author_name: document.getElementById('fai-thread-author').value,
            title: document.getElementById('fai-thread-title').value,
            body: document.getElementById('fai-thread-body').value
          })
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || 'Topik gagal disimpan.');
        threadForm.reset();
        await loadThreads();
      } catch (error) {
        forumError.textContent = error.message;
        forumError.style.display = 'block';
      } finally {
        button.disabled = false;
      }
    });

    loadThreads();
  </script>
</body>
</html>"""
