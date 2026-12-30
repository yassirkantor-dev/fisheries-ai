# Kaggle integration policy

Kaggle is a supplementary research/training source, NOT the authority for official West Java statistics. Never overwrite `data/raw` official seed files with Kaggle downloads. Keep downloads under `data/raw/kaggle`; inspect licenses, publisher, source lineage, year coverage, units, geography, and update date before promoting anything.

Search metadata returned by the StatIntel Kaggle discovery endpoint is also archived locally under `fisheries-statintel/kaggle/results` and registered in the database. These JSON snapshots contain catalog metadata only; they are not copies of the Kaggle dataset files.

Run a local search and archive its result (requires the StatIntel API container to be running):

```powershell
py -3 .\fisheries-statintel\kaggle\search_to_local.py --query "fisheries Indonesia" --limit 5
```

The archive directory is mounted writable only in the StatIntel API container. Interactive Open WebUI/n8n questions read the catalog already saved in the database rather than calling Kaggle on every chat turn.

## Install and authenticate (PowerShell)

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip kaggle pandas pyarrow scikit-learn statsmodels
.\.venv\Scripts\kaggle.exe auth login
```

The official Kaggle CLI supports browser-based `kaggle auth login`. Alternatively use a token from Kaggle account API settings. Never paste API tokens into chat, scripts, Git, or the project README.

## Search public datasets

```powershell
.\.venv\Scripts\kaggle.exe datasets list -s "fisheries Indonesia"
.\.venv\Scripts\kaggle.exe datasets list -s "capture fishery production"
```

Review the dataset page and license first. Download only after selecting a dataset slug:

```powershell
$slug = 'OWNER/DATASET-SLUG'
.\.venv\Scripts\kaggle.exe datasets download $slug -p .\data\raw\kaggle\$($slug.Replace('/','_')) --unzip
```

Do not assume a dataset found by keyword is Jawa Barat-specific or officially verified. Preserve its dataset URL/slug, license, download date, file name, and source owner in your own manifest before using it.

## Kaggle T4 to local StatIntel pipeline

The bounded Kaggle notebook is [fisheries_kaggle_t4_ingest.ipynb](../fisheries-statintel/kaggle/fisheries_kaggle_t4_ingest.ipynb). Import [the n8n intake workflow](../fisheries-statintel/n8n/kaggle_t4_intake_workflow.json), assign the existing `StatIntel Automation API` and `Ollama Local` credentials, and activate it before starting a Kaggle run.

Add these Kaggle Secrets; do not put credentials in notebook code:

- `FISHERIES_N8N_INGEST_URL`: the public HTTPS n8n production webhook URL ending in `/webhook/kaggle-t4-intake`.
- `FISHERIES_N8N_INGEST_TOKEN`: the existing local `AUTO_INGEST_TOKEN`. Keep its value private.

The notebook requires two Kaggle T4 GPUs, checks licenses and size limits, processes numeric CSV data with CUDA, and submits at most two candidates with a maximum 500-row sample. n8n asks the local Ollama model to review relevance before the API stores the candidate and promotes accepted samples to the read-only agent views. A sample is not a full dataset or official BPS/KKP data. Open WebUI reads already-stored database results and does not launch Kaggle jobs during chat.
