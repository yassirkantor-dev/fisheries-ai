import os, json, hashlib
from pathlib import Path
from datetime import datetime, timezone
import requests, pandas as pd
from fastapi import FastAPI, HTTPException, Header
from pydantic import BaseModel
from .db import q, x, transaction

app=FastAPI(title="Fisheries Statistical Intelligence API",version="0.1")
TOKEN=os.getenv("ADMIN_API_TOKEN","")
ARCHIVE=Path(os.getenv("ARCHIVE_DIR","/app/archive")); ARCHIVE.mkdir(parents=True,exist_ok=True)
OLLAMA=os.getenv("OLLAMA_BASE_URL","http://host.docker.internal:11434").rstrip("/")
MODEL=os.getenv("OLLAMA_MODEL","qwen2.5:7b")
def guard(h):
    if not TOKEN or h != "Bearer " + TOKEN:
        raise HTTPException(status_code=401, detail="Unauthorized")
class Discovery(BaseModel):
    query:str="fisheries"
    limit:int=15
class Edit(BaseModel):
    payload:dict
    actor:str="dashboard"

@app.get("/health")
def health():
    try:
        q("SELECT 1")
        db = True
    except Exception:
        db = False

    return {"ok": db}
@app.get("/summary")
def summary(authorization:str=Header(default="")):
    guard(authorization)
    return {"datasets":q("SELECT count(*) FROM statintel.datasets")[0][0],
            "records":q("SELECT count(*) FROM statintel.records")[0][0]}
@app.get("/datasets")
def datasets(authorization:str=Header(default="")):
    guard(authorization)
    return q("SELECT dataset_id,title,source_url,format,validation_status,record_count,retrieved_at FROM statintel.datasets ORDER BY retrieved_at DESC LIMIT 500")
def register(item,source="World Bank"):
    sid=q("""INSERT INTO statintel.sources(source_name,source_type,base_url) VALUES(%s,'API',%s)
      ON CONFLICT(source_name,base_url) DO UPDATE SET enabled=true RETURNING source_id""",(source,item["source_url"]))[0][0]
    exists=q("SELECT dataset_id FROM statintel.datasets WHERE source_url=%s",(item["source_url"],))
    if exists: return exists[0][0]
    return q("""INSERT INTO statintel.datasets(source_id,external_id,title,description,source_url,format,publisher,metadata)
      VALUES(%s,%s,%s,%s,%s,%s,%s,%s::jsonb) RETURNING dataset_id""",
      (sid,item.get("id"),item["title"],item.get("description"),item["source_url"],item.get("format"),source,json.dumps(item.get("metadata",{}))))[0][0]
@app.post("/discovery/run")
def discovery(body:Discovery, authorization:str=Header(default="")):
    guard(authorization)
    r=requests.get("https://api.worldbank.org/v2/indicator",params={"format":"json","per_page":100},timeout=30); r.raise_for_status()
    vals=r.json()[1] if len(r.json())>1 and r.json()[1] else []
    hits=[]
    for v in vals:
        if body.query.lower() in (v.get("name") or "").lower():
            item={"id":v.get("id"),"title":v.get("name"),"description":v.get("sourceNote"),
             "source_url":f"https://api.worldbank.org/v2/country/IDN/indicator/{v.get('id')}?format=json","format":"json",
             "metadata":{"unit":v.get("unit"),"topics":v.get("topics",[])}}
            did=register(item); hits.append({"dataset_id":did,**item})
            if len(hits)>=body.limit: break
    return {"discovered":len(hits),"items":hits}
@app.post("/discovery/ckan")
def ckan(base_url:str,qtext:str="fisheries",limit:int=10,authorization:str=Header(default="")):
    guard(authorization)
    url=base_url.rstrip("/")+"/api/3/action/package_search"
    data=requests.get(url,params={"q":qtext,"rows":limit},timeout=30).json()
    if not data.get("success"): raise HTTPException(502,"CKAN API unsuccessful")
    hits=[]
    for p in data["result"]["results"]:
        for res in (p.get("resources") or [])[:2]:
            if not res.get("url"): continue
            item={"id":p.get("id"),"title":p.get("title") or p.get("name"),"description":p.get("notes"),
             "source_url":res["url"],"format":(res.get("format") or "").lower(),"metadata":{"license":p.get("license_title")}}
            did=register(item,base_url); hits.append({"dataset_id":did,**item})
    return {"discovered":len(hits),"items":hits[:limit]}

@app.post("/datasets/{did}/import")
def import_data(did:int,authorization:str=Header(default="")):
    guard(authorization)

    rows=q(
        "SELECT source_url,format FROM statintel.datasets WHERE dataset_id=%s",
        (did,)
    )
    if not rows:
        raise HTTPException(404,"Dataset not found")

    url,fmt=rows[0]
    resp=requests.get(url,timeout=60)
    resp.raise_for_status()
    content=resp.content

    checksum=hashlib.sha256(content).hexdigest()
    ext=(fmt or url.split("?")[0].split(".")[-1]).lower()
    ext=ext if ext in ("csv","xlsx","xls","json") else "bin"

    folder=ARCHIVE/str(did)
    folder.mkdir(parents=True,exist_ok=True)
    path=folder/f"raw_{checksum[:16]}.{ext}"
    path.write_bytes(content)

    if ext=="csv":
        df=pd.read_csv(path).fillna("")
    elif ext in ("xlsx","xls"):
        df=pd.read_excel(path).fillna("")
    elif ext=="json":
        obj=json.loads(content.decode("utf-8-sig"))
        if not isinstance(obj,list):
            raise HTTPException(415,"Unsupported JSON structure")
        df=pd.json_normalize(obj).fillna("")
    else:
        with transaction() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """UPDATE statintel.datasets
                    SET checksum=%s,archive_path=%s,
                    validation_status='ARCHIVED_ONLY',
                    retrieved_at=now()
                    WHERE dataset_id=%s""",
                    (checksum,str(path),did)
                )
        return {"status":"ARCHIVED_ONLY","checksum":checksum}

    if df.empty:
        raise HTTPException(422,"Empty dataset; old records preserved")

    duplicate_count=int(df.duplicated().sum())
    status="VALIDATED_WITH_WARNINGS" if duplicate_count else "VALIDATED"

    with transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT dataset_id FROM statintel.datasets
                WHERE dataset_id=%s FOR UPDATE""",
                (did,)
            )
            if not cur.fetchone():
                raise HTTPException(404,"Dataset not found")

            cur.execute(
                "DELETE FROM statintel.records WHERE dataset_id=%s",
                (did,)
            )

            cur.executemany(
                """INSERT INTO statintel.records
                (dataset_id,row_number,payload,data_status)
                VALUES(%s,%s,%s::jsonb,'OBSERVED')""",
                [
                    (
                        did,
                        int(i)+1,
                        json.dumps(row.to_dict(),default=str)
                    )
                    for i,row in df.iterrows()
                ]
            )

            cur.execute(
                """UPDATE statintel.datasets
                SET checksum=%s,archive_path=%s,
                validation_status=%s,record_count=%s,
                retrieved_at=now()
                WHERE dataset_id=%s""",
                (checksum,str(path),status,len(df),did)
            )

    return {
        "status":status,
        "records":len(df),
        "duplicate_rows":duplicate_count,
        "path":str(path),
        "checksum":checksum
    }

@app.get("/datasets/{did}/records")
def records(did:int,limit:int=300,authorization:str=Header(default="")):
    guard(authorization)
    return q("SELECT record_id,row_number,payload,data_status FROM statintel.records WHERE dataset_id=%s ORDER BY row_number LIMIT %s",(did,min(limit,1000)))
@app.put("/records/{rid}")
def edit(rid:int,b:Edit,authorization:str=Header(default="")):
    guard(authorization); old=q("SELECT payload FROM statintel.records WHERE record_id=%s",(rid,))
    if not old: raise HTTPException(404,"Record not found")
    before=old[0][0]
    x("UPDATE statintel.records SET payload=%s::jsonb,updated_at=now() WHERE record_id=%s",(json.dumps(b.payload,default=str),rid))
    x("INSERT INTO statintel.audit_log(table_name,record_id,action,before_value,after_value,actor) VALUES('records',%s,'UPDATE',%s::jsonb,%s::jsonb,%s)",
      (rid,json.dumps(before,default=str),json.dumps(b.payload,default=str),b.actor))
    return {"updated":True,"record_id":rid}
@app.get("/audit")
def audit(authorization:str=Header(default="")):
    guard(authorization)
    return q("SELECT audit_id,table_name,record_id,action,actor,changed_at FROM statintel.audit_log ORDER BY changed_at DESC LIMIT 200")
@app.post("/ai/analyze")
def ai(prompt:str,dataset_id:int|None=None,authorization:str=Header(default="")):
    guard(authorization); context=""
    if dataset_id:
        meta=q("SELECT title,source_url,validation_status,record_count FROM statintel.datasets WHERE dataset_id=%s",(dataset_id,))
        sample=q("SELECT payload FROM statintel.records WHERE dataset_id=%s ORDER BY row_number LIMIT 15",(dataset_id,))
        context=str(meta)+"\n"+json.dumps([v[0] for v in sample],default=str)
    system="Anda analis statistik. Jangan mengarang angka atau sumber. Bedakan OBSERVED, DERIVED, ESTIMATED, AI_ENRICHED. Nyatakan ketidakpastian."
    r=requests.post(OLLAMA+"/api/chat",json={"model":MODEL,"stream":False,"messages":[{"role":"system","content":system},{"role":"user","content":context+"\n"+prompt}],"options":{"temperature":0.1,"num_ctx":4096}},timeout=180)
    r.raise_for_status()
    return {"analysis":r.json()["message"]["content"],"model":MODEL}
