
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent
DB = ROOT / "app" / "db.py"
MAIN = ROOT / "app" / "main.py"

db = DB.read_text(encoding="utf-8-sig")
main = MAIN.read_text(encoding="utf-8-sig")

# 1. Tambahkan transaction manager jika belum tersedia.
if "def transaction():" not in db:
    db += '''

from contextlib import contextmanager

@contextmanager
def transaction():
    with pool.connection() as conn:
        yield conn
'''

# 2. Pastikan import transaction.
if "from .db import q, x, transaction" not in main:
    main, count = re.subn(
        r"from \.db import q, x",
        "from .db import q, x, transaction",
        main,
        count=1
    )
    if count != 1:
        sys.exit("GAGAL: import db tidak ditemukan. Tidak ada perubahan.")

# 3. Temukan blok import dataset.
pattern = (
    r'@app\.post\("/datasets/\{did\}/import"\)'
    r'.*?'
    r'(?=@app\.get\("/datasets/\{did\}/records"\))'
)

match = re.search(pattern, main, re.S)
if not match:
    sys.exit("GAGAL: fungsi import_data tidak ditemukan.")

new_import = '''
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

'''

main = main[:match.start()] + new_import + main[match.end():]

# 4. Simpan hanya setelah semua pemeriksaan pola berhasil.
DB.write_text(db,encoding="utf-8")
MAIN.write_text(main,encoding="utf-8")

print("PATCH TRANSACTION BERHASIL")
