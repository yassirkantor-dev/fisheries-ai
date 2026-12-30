
from pathlib import Path

p = Path("app/main.py")
s = p.read_text(encoding="utf-8")

old_import = "from .db import q, x, transaction"
new_import = old_import + "\nfrom .agent import discover_world_bank, discover_ckan"

if "from .agent import discover_world_bank, discover_ckan" not in s:
    if old_import not in s:
        raise SystemExit("GAGAL: import database tidak ditemukan.")
    s = s.replace(old_import, new_import, 1)

start_marker = 'def register(item,source="World Bank"):'
end_marker = '@app.post("/datasets/{did}/import")'

start = s.find(start_marker)
end = s.find(end_marker)

if start < 0 or end < 0 or end <= start:
    raise SystemExit("GAGAL: blok Discovery tidak ditemukan. File tidak diubah.")

replacement = '''@app.post("/discovery/run")
def discovery(body: Discovery, authorization: str = Header(default="")):
    guard(authorization)
    try:
        return discover_world_bank(query=body.query, limit=body.limit)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except requests.RequestException:
        raise HTTPException(status_code=502, detail="World Bank API unavailable")
    except Exception:
        raise HTTPException(status_code=500, detail="World Bank discovery failed; inspect agent_runs")


@app.post("/discovery/ckan")
def ckan(
    base_url: str,
    qtext: str = "fisheries",
    limit: int = 10,
    authorization: str = Header(default="")
):
    guard(authorization)
    try:
        return discover_ckan(base_url=base_url, query=qtext, limit=limit)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except requests.RequestException:
        raise HTTPException(status_code=502, detail="CKAN API unavailable")
    except Exception:
        raise HTTPException(status_code=500, detail="CKAN discovery failed; inspect agent_runs")


'''

s = s[:start] + replacement + s[end:]
p.write_text(s, encoding="utf-8")
print("INTEGRASI AGENT SELESAI")
