import os,requests,pandas as pd,streamlit as st
API=os.getenv("STATINTEL_API_URL","http://localhost:8787")
TOKEN=os.getenv("ADMIN_API_TOKEN","")
H={"Authorization":"Bearer "+TOKEN} if TOKEN else {}
st.set_page_config(page_title="Fisheries Intelligence",page_icon="🐟",layout="wide")
st.title("🐟 Fisheries Statistical Intelligence")
st.caption("Source discovery • Offline archive • AI research • Editable data")
def get(p,**kw):
 r=requests.get(API+p,headers=H,timeout=30,**kw);r.raise_for_status();return r.json()
def post(p,**kw):
 r=requests.post(API+p,headers=H,timeout=180,**kw);r.raise_for_status();return r.json()
try:
 s=get("/summary"); h=get("/health")
 a,b,c=st.columns(3);a.metric("Datasets",s["datasets"]);b.metric("Records",s["records"]);c.metric("Ollama","Online" if h["ollama"]["ok"] else "Offline")
except Exception as e: st.error(f"API/database belum siap: {e}");st.stop()
t1,t2,t3,t4=st.tabs(["Discovery","Dataset archive","Editable sheet","AI & audit"])
with t1:
 q=st.text_input("Kata kunci statistik","fisheries");n=st.slider("Hasil",1,50,15)
 if st.button("Cari World Bank"):
  try:
   z=post("/discovery/run",json={"query":q,"limit":n});st.success(f"Ditemukan {z['discovered']}");st.dataframe(pd.DataFrame(z["items"]),use_container_width=True)
  except Exception as e:st.error(str(e))
 portal=st.text_input("URL portal CKAN (opsional)")
 if st.button("Cari CKAN"):
  try:
   z=post("/discovery/ckan",params={"base_url":portal,"qtext":q,"limit":n});st.dataframe(pd.DataFrame(z["items"]),use_container_width=True)
  except Exception as e:st.error(str(e))
with t2:
 ds=get("/datasets")
 if ds:
  df=pd.DataFrame(ds,columns=["ID","Title","URL","Format","Validation","Rows","Retrieved"]);st.dataframe(df,use_container_width=True)
  did=st.selectbox("Dataset ID",df.ID.tolist())
  if st.button("Import dan arsipkan"):
   try:st.json(post(f"/datasets/{did}/import"))
   except Exception as e:st.error(str(e))
 else:st.info("Belum ada dataset. Jalankan discovery.")
with t3:
 ds=get("/datasets")
 if ds:
  did=st.selectbox("Pilih dataset", [r[0] for r in ds],key="editds")
  rows=get(f"/datasets/{did}/records")
  if rows:
   frame=pd.DataFrame([{"record_id":r[0],**r[2]} for r in rows]);edited=st.data_editor(frame,use_container_width=True,key="grid")
   st.caption("Simpan mengubah baris yang sudah ada. Penambahan baris baru perlu proses impor terverifikasi.")
   if st.button("Simpan perubahan"):
    changed=0
    for _,row in edited.iterrows():
     rid=int(row.record_id);payload={k:v for k,v in row.to_dict().items() if k!="record_id"}
     old=next((r[2] for r in rows if r[0]==rid),{})
     if payload!=old:
      requests.put(f"{API}/records/{rid}",headers=H,json={"payload":payload},timeout=30).raise_for_status();changed+=1
    st.success(f"{changed} baris diperbarui; audit tercatat.")
  else:st.info("Dataset belum diimpor.")
with t4:
 prompt=st.text_area("Instruksi AI","Jelaskan kualitas data, keterbatasan, dan analisis yang mungkin dilakukan. Jangan membuat angka.")
 ds=get("/datasets"); opts={f"{r[0]} - {r[1]}":r[0] for r in ds}
 choice=st.selectbox("Dataset",["Tanpa dataset"]+list(opts))
 if st.button("Analisis dengan Qwen"):
  try:
   args={"prompt":prompt}
   if choice!="Tanpa dataset":args["dataset_id"]=opts[choice]
   st.write(post("/ai/analyze",params=args)["analysis"])
  except Exception as e:st.error(str(e))
 st.subheader("Audit perubahan")
 st.dataframe(pd.DataFrame(get("/audit")),use_container_width=True)
