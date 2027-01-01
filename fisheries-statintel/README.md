# Fisheries Statistical Intelligence

FastAPI, Streamlit, and Ollama application for fisheries data discovery and analysis. The API uses per-account authentication and three roles: `administrator`, `crue`, and `user`.

## Role access

- `user`: view dashboard and dataset information; run read-only AI analysis.
- `crue`: user access plus source discovery, importing, and editing records.
- `administrator`: crew access plus account-role administration, audit history, and agent-run monitoring.
- The internal dashboard requires sign-in. A separate public view at `/?view=public` uses the same database but exposes only dataset metadata and records whose status is `VALIDATED` or `VALIDATED_WITH_WARNINGS`; it never exposes account, audit, or administration data. Both views calculate quantitative summaries and charts from the selected dataset's current database rows.
- World Bank JSON imports request up to 1,000 observations so paginated responses are not silently truncated. Empty World Bank responses are recorded as `NO_DATA`, preserve prior observations, and remain excluded from the public view.
- New accounts always start as `user`. Email/password signup requires a 24-hour email verification link. Google and Discord sign-in require provider-verified email addresses.
- Passwords use scrypt hashes. API access tokens expire after one hour. Role changes are read from the database, so old tokens stop working after a role change.
- Linking Discord enables the bot to set the corresponding server role. When role IDs are not supplied, the bot creates the three zero-permission application roles as needed. The bot needs Manage Roles and its highest role must be above the managed roles. The app's `administrator` role does not grant Discord's server Administrator permission.
- Linked members can use `/ringkasan`, `/dataset`, `/tanya`, and `/tangkap` in Discord; `/monitor` is administrator-only. Read commands verify the linked Discord account against the app account.
- Discord also provides `/tangkap` for the Indonesia capture-fisheries trend and `/cari` for administrators/crew to discover Indonesian World Bank fisheries indicators and save validated observations to the shared database. `/cari` never imports arbitrary URLs.

## Configure locally

Run PowerShell in `G:\AI-Fisheries\fisheries-statintel`.

```powershell
Copy-Item .env.example .env
```

Keep the existing `.env` if it already contains the PostgreSQL settings; add the new keys from `.env.example` without replacing existing database credentials. Do not copy real credentials into source files or chat.

Set at least:

- `AUTH_SECRET_KEY`, `BOOTSTRAP_ADMIN_TOKEN`, and `SERVICE_API_TOKEN`: three different, randomly generated secrets, each at least 32 characters.
- `AUTH_DASHBOARD_URL`: the exact public dashboard URL.
- SMTP settings: use a provider/app password, not a regular Gmail password. Email/password signup stays unavailable until SMTP is configured.
- Google OAuth client ID/secret and callback URL if Google login is desired.
- Discord OAuth client ID/secret/callback URL. In the Discord Developer Portal, enable `identify` and `email` scopes.
- `DISCORD_BOT_TOKEN` and `DISCORD_GUILD_ID` for role synchronization. Role IDs are optional overrides; without them the integration creates zero-permission roles named `administrator`, `crue`, and `user`.
- `DISCORD_SERVICE_TOKEN`: a separate random secret for the bot's read-only API calls. Do not reuse the app bootstrap, n8n, or Discord bot token.
- `AUTO_INGEST_TOKEN`: a separate random secret (at least 32 characters) for scheduled KKP and World Bank collection; store it in n8n as an HTTP Header Auth credential, not in the workflow JSON.
- `CLOUDFLARE_TUNNEL_TOKEN` for public access.

If OAuth is configured for the separate internal dashboard/API, use only the callback hostname explicitly configured for that private service. The public apex Worker below exposes no account or authentication routes. `AUTH_DASHBOARD_URL` should match the exact hostname configured for the authenticated dashboard.

## Database migration and startup

The existing PostgreSQL and n8n services must be running, and their shared Docker network must exist:

```powershell
docker network ls
```

Apply the existing StatIntel schema and then the account/role migration. These are additive migrations; do not delete or recreate existing database volumes.

```powershell
Get-Content .\sql\001_statintel_schema.sql -Raw | docker exec -i fisheries-postgres psql -U fisheries -d fisheries
Get-Content .\sql\002_statintel_observations.sql -Raw | docker exec -i fisheries-postgres psql -U fisheries -d fisheries
Get-Content .\sql\002_auth_roles.sql -Raw | docker exec -i fisheries-postgres psql -U fisheries -d fisheries
Get-Content .\sql\003_ai_readonly_views.sql -Raw | docker exec -i fisheries-postgres psql -U fisheries -d fisheries
Get-Content .\sql\004_statintel_observations_view.sql -Raw | docker exec -i fisheries-postgres psql -U fisheries -d fisheries
Get-Content .\sql\005_public_ai_reports.sql -Raw | docker exec -i fisheries-postgres psql -U fisheries -d fisheries
Get-Content .\sql\008_public_site_content.sql -Raw | docker exec -i fisheries-statintel-api python -c "import os,sys,psycopg; conn=psycopg.connect(os.environ['DATABASE_URL'], autocommit=True); conn.execute(sys.stdin.read(), prepare=False); conn.close()"
Get-Content .\sql\009_forum_membership.sql -Raw | docker exec -i fisheries-postgres psql -U fisheries -d fisheries
Get-Content .\sql\010_jabar_capture_regional.sql -Raw | docker exec -i fisheries-postgres psql -U fisheries -d fisheries
Get-Content .\sql\011_kaggle_raw_search.sql -Raw | docker exec -i fisheries-postgres psql -U fisheries -d fisheries
docker compose -p fisheries-statintel up -d --build
```

All Kaggle search archives under `kaggle/results/kaggle_search_*.json` can be imported into both local database instances with:

```powershell
node .\kaggle\import_kaggle_raw_searches.js
```

This stores the complete JSON payload and normalized candidate fields in `statintel.kaggle_search_runs` and `statintel.kaggle_search_items`. Raw Kaggle candidates are metadata, not validated observations; IFRKS and Open WebUI expose them only as candidate evidence and require license/content review before promotion.

Migration `010_jabar_capture_regional.sql` imports the regional BPS Jawa Barat 2021 capture snapshot and the KKP 2019–2024 province-level fisher series. The NTN regional dataset remains PENDING until official numeric values are available for kabupaten/kota or subsector comparison. Rebuild the migration reproducibly with:

```powershell
node .\kaggle\import_jabar_capture.js
```

The public site-content migration seeds the fisheries navigation, topic cards, and legal references in PostgreSQL. The public API exposes only published rows through `/public/site-content`; apply the migration before deploying the API and same-origin Worker.

The forum membership migration adds applicant name, phone number, and administrator approval status to existing accounts. Apply it before deploying the forum API; only email-verified and admin-approved members can create threads, ads, or replies.

The dashboard is available locally at `http://localhost:8501`. API and dashboard host ports bind to loopback only. API documentation endpoints are disabled.

After migration `003`, set a unique database password interactively:

```powershell
docker exec -it fisheries-postgres psql -U fisheries -d fisheries
```

At the `psql` prompt, run `\password statintel_agent_ro`. Use that credential only in n8n's Postgres node. The role can read the curated `statintel.v_agent_*` views and cannot write to the database.

Start the Discord bot after configuring the bot token, server ID, and both Discord OAuth and bot service secrets:

```powershell
docker compose -p fisheries-statintel --profile discord up -d --build
```

Create the Discord server `fisheries-ai` in Discord, then invite the bot application from the Developer Portal with `bot` and `applications.commands` scopes. Grant only the permissions needed for slash commands and role synchronization. Keep the bot's highest role above the app roles. The integration creates the zero-permission `administrator`, `crue`, and `user` roles on first account linking when they do not already exist. Link a verified account from the dashboard before using linked-account commands.

Suggested channels: `#pengumuman`, `#dashboard-data`, `#pencarian-data`, and a private `#admin-monitor`. The bot returns compact embeds with quantitative summaries and tables; `/tangkap` renders a 10-year text bar chart for Indonesia capture-fisheries production.

The current Indonesian capture-fisheries series is the World Bank indicator `ER.FSH.CAPT.MT`, stored as dataset 3 with 66 year rows (1960–2025; the newest observation may have no value). Use `/tangkap` for its source-linked chart/table and `/cari capture fisheries` to repeat the indexed search and report whether matching datasets are already stored.

### Scheduled multi-source discovery and import

The workflow `n8n/statintel_daily_multisource_workflow.json` is configured for daily runs and remains inactive until imported, credentialed, and activated in n8n. It imports available KKP statistics into the canonical `statintel.observations` table, retains source JSON in `statintel.records`, continues the existing World Bank discovery/import flow, and generates a public AI report after KKP import. Imports are deduplicated and failed KKP endpoints are reported as partial failures without erasing earlier records.

1. Add `AUTO_INGEST_TOKEN` (a separate random secret of at least 32 characters) to the local `.env`, then recreate the API container.
2. Import the workflow JSON into n8n and configure an HTTP Header Auth credential with header `Authorization` and value `Bearer <AUTO_INGEST_TOKEN>`.
3. Assign that credential to all three HTTP Request nodes, then activate the workflow.

The KKP adapter reads the official Bursa Ikan JSON catalog and normalizes Indonesian decimal/grouping formats, categories, units when supplied, geography, year/period, and provenance. A verified capture/aquaculture JSON item omitted from the live catalog is also included. KKP trade items that currently return HTTP 500 are not ingested; the workflow reports them explicitly. The FAO portal routes tested so far return the web application HTML rather than a verified JSON API, so no FAO adapter is claimed or scheduled yet.

The final workflow node generates an Ollama summary from the stored KKP national-consumption and provincial time series. Only aggregate metrics, time-series points, public province indicators, source URLs, and the short AI summary are saved in `statintel.public_ai_reports`; raw record payloads, account details, and credentials are excluded from the Blogger report. Administrators/crew can also use **Ambil data KKP terbaru dan buat laporan** in the internal dashboard.

KKP consumption indicators are annual series. The daily workflow checks for source changes and refreshes the report, but this is not minute-by-minute catch telemetry. Blogger checks the latest report every five minutes after the dedicated report hostname is reachable.

The Discord `/cari` command uses linked account roles and does not rely on the scheduled-workflow token. Only `administrator` and `crue` can trigger searches/imports; regular users can view `/tangkap` and `/dataset`.

### Downloaded files and real-time public search

The Fisheries AI Agent reads supported CSV, JSON, and XLSX files from `G:\AI-Fisheries\data\raw` and `fisheries-statintel\incoming` through read-only container mounts. It sends bounded row samples and file checksums to the analysis step; it does not automatically promote local files into official database tables. The current intake test file is skipped because it is not a supported data format.

The local SearXNG service uses Google and Bing for live public-web search with strict safe-search and is available only on `http://127.0.0.1:8888`. DuckDuckGo currently fails TLS certificate hostname validation from this host, so certificate checks remain enabled and it is not queried. Onion/dark-web engines and private or paywalled sources are not queried. Search result metadata and snippets are saved to the StatIntel catalog/agent-run history, while full legal texts are not automatically downloaded. Prefer official legislation portals and FAOLEX links, verify publication dates and applicability, and cite the source URL.

Search runs include global, Southeast Asian, Indonesian, and West Java sources, with focused searches for legislation, journals, and potential/stock-assessment methods. The West Java query names all 18 Kabupaten and 9 Kota; local-government results still require issuer verification. Results are discovery metadata and short snippets, not validated data or legal advice. Search results are linked to a search-run ID and refreshed on duplicate URLs.

Run the additive source-catalog migration and import/activate the search workflow:

```powershell
docker cp .\sql\007_fisheries_search_sources.sql fisheries-statintel-api:/tmp/007_fisheries_search_sources.sql
docker exec fisheries-statintel-api python -c "import os,pathlib,psycopg; c=psycopg.connect(os.environ['DATABASE_URL']); c.execute(pathlib.Path('/tmp/007_fisheries_search_sources.sql').read_text(encoding='utf-8'), prepare=False); c.commit(); c.close()"
```

This migration is idempotent and adds a curated discovery catalog of 22 official, intergovernmental, academic-index, publisher, and community-catalog entries. The workflow file is [n8n/fisheries_search_agent_workflow.json](./n8n/fisheries_search_agent_workflow.json). Import it into n8n, assign the existing `Fisheries ReadOnly`, `Ollama Local`, and `StatIntel Automation API` credentials, create the dedicated webhook Header Auth credential with header `Authorization` and value `Bearer <token>`, then activate it. Add [openwebui/fisheries_search_tool.py](./openwebui/fisheries_search_tool.py) under Open WebUI **Admin Panel → Workspace → Tools**, save it, set its `WEBHOOK_URL` and `AUTH_TOKEN` Tool Valves to the internal webhook URL and the same token (without the `Bearer ` prefix), and enable the tool for the fisheries model. The tool POSTs `{"question":"...","scopes":["global","indonesia","west_java"]}` to `http://fisheries-n8n:5678/webhook/fisheries-search-agent`; keep this URL internal to the Docker network. Omit `scopes` to let the workflow select relevant additional legal, journal, ASEAN, or stock-assessment searches from the question. The hybrid workflow combines matching validated database observations and web-search evidence in one Qwen3.5 synthesis. It checks the database first and skips Kaggle when matching validated observations or reviewed Kaggle rows exist. If no database evidence matches, it searches the Kaggle catalog; discovery metadata is registered and archived in the database, but candidate listings remain unreviewed and are not treated as data rows. Actual Kaggle rows are stored only after the bounded Kaggle T4 intake review, license checks, and schema/sample validation.

The source catalog migration creates `statintel.v_agent_sources` and `statintel.v_agent_search_results` for the read-only agent role. NTN is a price-index concept, not a foreign-currency exchange rate; do not assume there is one harmonized global NTN. Compare country-specific official series and label proxies such as fish prices, input costs, fuel, inflation, and exchange rates separately.

The root Compose configuration disables saving successful, failed, manual, and in-progress execution payloads for the entire n8n instance so webhook authorization headers are not retained in execution data. Execution history will therefore have less input/output detail for every workflow.

Open WebUI's `CORS_ALLOW_ORIGIN` must include both `http://localhost:8080` and `http://127.0.0.1:8080` when using either local address, plus the public UI origin if used. The installer sets these origins and stores `WEBUI_SECRET_KEY` in the persistent data volume for new containers; it also checks existing containers for both settings before reporting success.

Set a local `SEARXNG_SECRET` service key in the root `.env`, then start SearXNG and rebuild the API:

```powershell
docker compose up -d searxng
docker compose -p fisheries-statintel up -d --build statintel-api
```

`SEARXNG_SECRET` is a private service-signing key, not a user login password. Keep the SearXNG port bound to loopback; do not publish it through Cloudflare.

### CKAN discovery and pinned container images

The authenticated CKAN discovery endpoint accepts only HTTP(S) URLs on their default ports whose DNS results are all public IP addresses. Requests connect to a resolved public IP while retaining the hostname for the HTTP Host header and TLS verification; redirects and environment-configured proxies are disabled. Private, local, and alternate-port CKAN hosts are intentionally rejected.

The root Compose file and the optional Cloudflare tunnel service pin third-party runtime images to verified registry digests. To update an image, review the vendor release and its registry digest, update the Compose reference, then validate it with `docker compose config`; do not replace digest pins with `latest`.

## Bootstrap the first administrator

1. Register an account through the dashboard using email/password, verify the mailbox, and sign in once; or sign in with a configured, verified Google/Discord account.
2. Promote that verified account exactly once with the bootstrap secret:

```powershell
$bootstrap = Read-Host "Bootstrap token"
$email = Read-Host "Verified account email"
Invoke-RestMethod -Method Post `
  -Uri "http://localhost:8787/auth/bootstrap-admin?email=$([uri]::EscapeDataString($email))" `
  -Headers @{ "X-Bootstrap-Token" = $bootstrap }
```

The endpoint closes itself once an active administrator exists. Remove `BOOTSTRAP_ADMIN_TOKEN` from the runtime environment after bootstrap. The administrator can then assign `crue` and `user` roles in the dashboard. Role changes are audited.

## Publish the apex site and same-origin public data

Use `https://fisheries-ai.my.id` as the primary site on Cloudflare Pages. Keep service UIs on subdomains under the same domain and create a named Cloudflare Tunnel for them:

| Public hostname | Tunnel service |
| --- | --- |
| `dashboard.fisheries-ai.my.id` | `http://fisheries-statintel-dashboard:8501` |
| `api.fisheries-ai.my.id` | `http://fisheries-statintel-public-report:8790` |
| `ai.fisheries-ai.my.id` | `http://fisheries-open-webui:8080` |
| `n8n.fisheries-ai.my.id` | `http://fisheries-n8n:5678` |

Do not route the apex hostname to the tunnel; Cloudflare Pages serves the site there. Route `api.fisheries-ai.my.id` to the dedicated public-report proxy, not directly to the database API. The proxy exposes curated public report, validated database summary/dataset/observation, search, and forum routes. Static pages use `docs/api-config.js` to call this API subdomain directly; CORS permits the apex origin.

The Cloudflare Worker in `cloudflare/public-api` is an optional same-origin API alias for `/public/*`, `/report/*`, `/forum/*`, `/search`, and `/health`; static pages do not depend on it. If using it, add GitHub Actions secrets `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN` (Workers Scripts and Routes permissions), then verify the patterns are present under Cloudflare Workers Routes. Without those routes, apex API paths return Pages content rather than JSON.

The public dashboard can be embedded by first-party pages with:

```html
<iframe
  src="https://dashboard.fisheries-ai.my.id/?view=public&amp;embed=true"
  title="Fisheries Statistical Intelligence public dashboard"
  width="100%"
  height="900"
  loading="lazy"
  style="border:0"
></iframe>
```

Public search checks validated database observations and reviewed Kaggle rows first. If evidence is incomplete, it searches the public web and Kaggle catalog, then rechecks the database; unreviewed Kaggle candidates are discovery metadata, not evidence or exposed data rows. Kaggle rows are available only after license, schema, and sample review.

If OAuth is configured for the separate internal dashboard/API, keep its callback hostname separate from the public site. Do not put a blanket Cloudflare Access login in front of public report routes. Instead enable Cloudflare rate limiting/WAF rules for login, registration, and verification endpoints. PostgreSQL, Ollama, and local host ports must not be exposed directly to the Internet.

### Telegram → n8n → read-only database → Ollama

1. Create a Telegram bot with BotFather. Add a Telegram API credential in n8n; do not put its token in the workflow JSON.
2. Set `N8N_HOST=n8n.fisheries-ai.my.id`, `N8N_PROTOCOL=https`, `N8N_EDITOR_BASE_URL=https://n8n.fisheries-ai.my.id/`, `N8N_WEBHOOK_URL=https://n8n.fisheries-ai.my.id/`, `N8N_PROXY_HOPS=1`, and `N8N_SECURE_COOKIE=true` in the root project's local `.env`, then recreate only n8n with `docker compose up -d n8n`.
3. Protect the n8n editor with Cloudflare Access. Add a bypass policy for the production `/webhook/*` path so Telegram can reach its webhook; keep the editor and all other n8n paths protected. The Telegram Trigger validates its Telegram webhook secret. Do not bypass `/`, `/rest/*`, or the editor.
4. Import `n8n/telegram_statintel_workflow.json`. On the Telegram Trigger, replace both allowed private chat/user ID placeholders. Assign the Telegram credential to the Trigger and Reply nodes. Assign the Postgres credential (`host=postgres`, `port=5432`, database `fisheries`, user `statintel_agent_ro`) to every Postgres node.
5. In n8n, activate the workflow after the trigger shows a valid public webhook. It only recognizes `/ringkasan`, `/dataset`, `/data <ID>`, and `/tanya <question>`. Free text is never interpreted as SQL; database calls use fixed SELECT statements against read-only views. The AI receives a limited sample from those views.
6. If n8n cannot reach Ollama, verify the existing Ollama service is reachable at `http://host.docker.internal:11434` from the n8n container and that the configured model is available.

After setting the tunnel token and hostname routes:

```powershell
docker compose -p fisheries-statintel --profile cloud --profile discord up -d --build
docker compose -p fisheries-statintel ps
```

If Discord has not been configured yet, omit `--profile discord`.

The project is prepared for Cloudflare, but it is not publicly live until the real domain, tunnel, OAuth clients, mail provider, and their secrets are configured.

## n8n and agent behavior

Import `n8n/statintel_daily_multisource_workflow.json` into n8n and assign the `AUTO_INGEST_TOKEN` Header Auth credential to both collection nodes. The n8n container and API must share the `ai-fisheries_default` Docker network. Telegram queries continue to use the restricted read-only database views; `statintel.v_agent_observations` exposes only observations from validated datasets.

The API's analysis prompt is [app/system_prompt.md](./app/system_prompt.md). It grounds responses in supplied dataset metadata and sample records, labels data status, and treats dataset text as untrusted content. Numeric analysis should still be independently validated; model answers are not source records.

The active Open WebUI n8n agent reads the same active StatIntel database as the API through the read-only `Fisheries ReadOnly` credential, then uses the local `fisheries-analyst:latest` Ollama alias (Qwen3.5 4.2B) for longer Indonesian reports. The prompt prioritizes validated observations, source URLs, dates, units, and explicit data gaps; incomplete model output is rejected rather than returned as a successful answer. Chat requests read stored records and do not launch Kaggle jobs.

### Open WebUI uploads in chat context

The local Open WebUI `main-slim` image needs a document extraction service for formats such as DOCX and PDF. The root Compose file provides a private Apache Tika 3.2.3 service on the shared `ai-fisheries_default` Docker network; it is not published to a host port. Start it with:

```powershell
docker compose -p ai-fisheries up -d tika
```

In Open WebUI, open **Settings → Documents**, set **Content Extraction Engine** to **Tika**, **Tika Server URL** to `http://tika:9998`, and **Tika Server Version** to **Tika 3.x**, then save. In a new chat, attach a supported file and ask a question about its contents; Open WebUI extracts the text and adds it to that chat's context. Uploading a file to a chat does not automatically add it to Workspace Knowledge or write it to the StatIntel database.

### Kaggle T4 → n8n → local database → Open WebUI

The bounded Kaggle processor is [kaggle/fisheries_kaggle_t4_ingest.ipynb](./kaggle/fisheries_kaggle_t4_ingest.ipynb). Import [n8n/kaggle_t4_intake_workflow.json](./n8n/kaggle_t4_intake_workflow.json) into the existing n8n instance, assign the existing `StatIntel Automation API` and `Ollama Local` credentials, then activate it. The intake uses the `kaggle-t4-intake` webhook; the API stores the archive and promotes data only after the local Ollama review, a supported public license, and schema/sample checks pass.

Before running the notebook, add Kaggle Secrets `FISHERIES_N8N_INGEST_URL` (the production webhook URL, ending in `/webhook/kaggle-t4-intake`) and `FISHERIES_N8N_INGEST_TOKEN` (the existing local `AUTO_INGEST_TOKEN`). Never paste either value into notebook code or chat. Kaggle processes at most two small public datasets, uses both T4 GPUs for numeric summaries, and transfers no more than 500 sample rows per candidate. The database view migration `sql/006_agent_kaggle_reviewed_views.sql` is applied to the active StatIntel database. Open WebUI reads approved samples from those views; it does not start a Kaggle job per chat.

Kaggle data remains community data, not official statistics. Datasets that fail review or license checks are archived as candidates but their rows are not exposed to the agent.

## Operational notes

- Cloudflare tunnel hostname settings, SMTP provider credentials, OAuth secrets, server/role IDs, and a real public domain are external setup requirements. Keep values in the local `.env`.
- A credential was previously found hard-coded in a Compose file. Revoke/rotate it with its provider even though the Compose configuration no longer includes it.
- Never run `docker compose down -v`, `docker volume prune`, or delete existing database volumes as part of this deployment.
