import os
from pathlib import Path

import pandas as pd
import requests
import streamlit as st

from app.data import json_safe, quantitative_summary

API = os.getenv("STATINTEL_API_URL", "http://localhost:8787").rstrip("/")
FISHERIES_BANNER = Path(__file__).with_name("assets") / "fisheries-banner.svg"
st.set_page_config(
    page_title="Fisheries Intelligence",
    page_icon="🐟",
    layout="wide",
)


def api_request(method, path, *, token=None, **kwargs):
    headers = kwargs.pop("headers", {})
    if token:
        headers["Authorization"] = "Bearer " + token
    response = requests.request(
        method,
        API + path,
        headers=headers,
        timeout=180 if path == "/ai/analyze" else 30,
        **kwargs,
    )
    response.raise_for_status()
    if response.content:
        return response.json()
    return None


def show_quantitative_analysis(rows, *, row_index, payload_index):
    if not rows:
        return

    numeric, stats = quantitative_summary(rows, row_index, payload_index)
    if numeric.empty:
        st.info("Dataset ini belum memiliki kolom kuantitatif yang dapat diringkas.")
        return

    st.subheader("Informasi kuantitatif")
    st.dataframe(stats, use_container_width=True, hide_index=True)
    st.caption(f"Sumbu waktu: {numeric.index.name}. Nilai kosong tidak dihitung.")
    st.line_chart(numeric, use_container_width=True)


def save_login(result):
    st.session_state["access_token"] = result["access_token"]
    st.session_state["profile"] = result.get("user") or api_request(
        "GET", "/auth/me", token=result["access_token"]
    )


def render_public_dashboard():
    st.image(str(FISHERIES_BANNER), use_container_width=True)
    st.title("Fisheries Intelligence — Dashboard Publik")
    st.caption(
        "Ringkasan dan grafik hanya-baca dari dataset tervalidasi pada database."
    )
    if st.button("Muat ulang data"):
        st.rerun()

    try:
        summary = api_request("GET", "/public/summary")
        datasets = api_request("GET", "/public/datasets")
    except requests.RequestException as exc:
        st.error(f"Informasi publik tidak dapat dimuat: {exc}")
        return

    first, second, third = st.columns(3)
    first.metric("Dataset tervalidasi", summary["datasets"])
    second.metric("Baris data", summary["records"])
    third.metric("Observasi terstandardisasi", summary["observations"])
    st.subheader("Dataset tersedia")

    if not datasets:
        st.info(
            "Belum ada dataset tervalidasi. Administrator atau crew perlu mengimpor "
            "dataset dari dashboard internal terlebih dahulu."
        )
        return

    with st.expander("Katalog dataset tervalidasi"):
        st.dataframe(
            pd.DataFrame(
                datasets,
                columns=[
                    "ID",
                    "Judul",
                    "Penerbit",
                    "Sumber",
                    "Format",
                    "Validasi",
                    "Baris",
                    "Diperbarui",
                ],
            ),
            use_container_width=True,
            hide_index=True,
        )
    choices = {f"{item[0]} — {item[1]}": item[0] for item in datasets}
    selected = st.selectbox("Dataset untuk ditampilkan", list(choices))
    selected_id = choices[selected]
    selected_dataset = next(item for item in datasets if item[0] == selected_id)
    st.caption(f"Sumber data: {selected_dataset[3]}")
    try:
        rows = api_request(
            "GET",
            f"/public/datasets/{selected_id}/records",
            params={"limit": 500},
        )
    except requests.RequestException as exc:
        st.error(f"Data dataset tidak dapat dimuat: {exc}")
        return

    if rows:
        show_quantitative_analysis(rows, row_index=0, payload_index=1)
        with st.expander("Lihat data observasi"):
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            **(
                                row[1]
                                if isinstance(row[1], dict)
                                else {"Data": row[1]}
                            ),
                            "Baris": row[0],
                            "Status": row[2],
                        }
                        for row in rows
                    ]
                ),
                use_container_width=True,
                hide_index=True,
            )
    else:
        st.info("Dataset ini belum memiliki baris hasil impor.")

    try:
        observations = api_request(
            "GET",
            "/public/observations",
            params={"limit": 5000},
        )
    except requests.RequestException as exc:
        st.error(f"Observasi terstandardisasi tidak dapat dimuat: {exc}")
        return

    if observations:
        columns = [
            "Dataset ID",
            "Dataset",
            "Sumber",
            "Kategori",
            "Negara",
            "Wilayah",
            "Spesies",
            "Tahun",
            "Periode",
            "Indikator",
            "Nilai",
            "Satuan",
            "URL sumber",
            "Diperbarui",
        ]
        frame = pd.DataFrame(observations, columns=columns)
        st.subheader("Statistik perikanan terstandardisasi")
        categories = sorted(frame["Kategori"].dropna().unique())
        category = st.selectbox("Kategori data", categories, key="public_category")
        filtered = frame[frame["Kategori"] == category]
        datasets_by_title = {
            f"{row['Dataset ID']} — {row['Dataset']}": row["Dataset ID"]
            for _, row in filtered[["Dataset ID", "Dataset"]].drop_duplicates().iterrows()
        }
        selected_dataset = st.selectbox(
            "Sumber dataset",
            list(datasets_by_title),
            key="public_observation_dataset",
        )
        selected_id = datasets_by_title[selected_dataset]
        filtered = filtered[filtered["Dataset ID"] == selected_id]
        metrics = sorted(filtered["Indikator"].dropna().unique())
        if metrics:
            metric = st.selectbox(
                "Indikator",
                metrics,
                key="public_observation_metric",
            )
            metric_rows = filtered[filtered["Indikator"] == metric].copy()
            metric_rows["Nilai"] = pd.to_numeric(
                metric_rows["Nilai"], errors="coerce"
            )
            monthly = metric_rows[metric_rows["Periode"].notna()].copy()
            if not monthly.empty:
                month_order = [
                    "januari", "februari", "maret", "april", "mei", "juni",
                    "juli", "agustus", "september", "oktober", "november",
                    "desember", "tahunan",
                ]
                monthly["_order"] = monthly["Periode"].str.casefold().map(
                    {month: index for index, month in enumerate(month_order)}
                )
                monthly = monthly.sort_values("_order")
                st.bar_chart(monthly.set_index("Periode")["Nilai"])
            elif metric_rows["Wilayah"].notna().any():
                regional = metric_rows.dropna(subset=["Wilayah"])
                st.bar_chart(regional.set_index("Wilayah")["Nilai"])
            elif metric_rows["Tahun"].notna().any():
                annual = metric_rows.dropna(subset=["Tahun"]).sort_values("Tahun")
                st.line_chart(annual.set_index("Tahun")["Nilai"])
            st.dataframe(
                metric_rows.drop(columns=["_order"], errors="ignore"),
                use_container_width=True,
                hide_index=True,
            )


def handle_callback_query():
    query = st.query_params
    verification = query.get("verify_email")
    login_code = query.get("login_code")
    sync_status = query.get("discord_role_sync")
    if verification:
        try:
            api_request("POST", "/auth/verify-email", params={"token": verification})
            st.success("Email berhasil diverifikasi. Silakan masuk.")
        except requests.RequestException as exc:
            st.error(f"Verifikasi email gagal: {exc}")
        st.query_params.clear()
        return
    if login_code:
        try:
            result = api_request(
                "POST", "/auth/exchange", json={"code": login_code}
            )
            save_login(result)
            st.session_state["oauth_sync_status"] = sync_status
        except requests.RequestException as exc:
            st.error(f"Login OAuth gagal atau kode telah kedaluwarsa: {exc}")
        st.query_params.clear()
        return
    if sync_status:
        st.session_state["oauth_sync_status"] = sync_status
        st.query_params.clear()


if st.query_params.get("view") == "public":
    render_public_dashboard()
    st.stop()

handle_callback_query()
st.markdown(
    """
    <style>
    [data-testid="stAppViewContainer"] { background: #f3f8fb; }
    [data-testid="stHeader"] { background: transparent; }
    [data-testid="stSidebar"] { background: #edf5f8; }
    [data-testid="stMetric"] {
        background: #ffffff; border: 1px solid #dce9ef; padding: 16px;
        border-radius: 14px; box-shadow: 0 5px 16px rgba(8, 48, 77, .06);
    }
    [data-testid="stMetricLabel"] { color: #527084; }
    div.stButton > button, div.stLinkButton > a {
        border-radius: 10px; border: 1px solid #087f8c; color: #087f8c;
        font-weight: 650;
    }
    div.stButton > button[kind="primary"] {
        color: #ffffff; background: linear-gradient(110deg, #087f8c, #20a98d);
        border: 0;
    }
    div[data-testid="stTabs"] button[role="tab"] { font-weight: 650; }
    .agent-hero {
        padding: 22px 26px; border-radius: 18px; color: white;
        background: linear-gradient(120deg, #092f62, #087f8c, #20a98d);
        margin: 8px 0 20px;
    }
    .agent-hero h2 { color: white; margin: 0 0 6px; font-size: 26px; }
    .agent-hero p { color: #e8f7f8; margin: 0; }
    .agent-note {
        padding: 12px 15px; border-radius: 10px; background: #eaf5f8;
        border-left: 4px solid #20a98d; color: #28485d; margin: 8px 0 16px;
    }
    </style>
    """,
    unsafe_allow_html=True,
)
st.image(str(FISHERIES_BANNER), use_container_width=True)
st.markdown(
    """
    <div class="agent-hero">
      <h2>Fisheries Intelligence Workspace</h2>
      <p>Temukan sumber tepercaya, kelola data dengan jejak audit, lalu analisis
      menggunakan AI berbasis konteks dataset dan Ollama.</p>
    </div>
    """,
    unsafe_allow_html=True,
)

if "access_token" not in st.session_state:
    login_tab, register_tab, oauth_tab = st.tabs(
        ["Masuk", "Daftar dengan email", "Login Google / Discord"]
    )
    with login_tab:
        with st.form("login_form"):
            email = st.text_input("Email aktif")
            password = st.text_input("Password", type="password")
            login_clicked = st.form_submit_button("Masuk")
        if login_clicked:
            try:
                result = api_request(
                    "POST",
                    "/auth/login",
                    json={"email": email, "password": password},
                )
                save_login(result)
                st.rerun()
            except requests.RequestException as exc:
                st.error(f"Tidak dapat masuk: {exc}")

    with register_tab:
        with st.form("registration_form"):
            new_email = st.text_input("Email aktif sebagai username")
            new_password = st.text_input(
                "Password (minimal 12 karakter)", type="password"
            )
            confirm_password = st.text_input("Ulangi password", type="password")
            register_clicked = st.form_submit_button("Daftar")
        if register_clicked:
            if new_password != confirm_password:
                st.error("Password dan konfirmasi password berbeda.")
            else:
                try:
                    result = api_request(
                        "POST",
                        "/auth/register",
                        json={"email": new_email, "password": new_password},
                    )
                    st.success(result["message"])
                except requests.RequestException as exc:
                    st.error(f"Pendaftaran gagal: {exc}")

    with oauth_tab:
        st.write(
            "Pilih provider yang sudah dikonfigurasi. Email akun harus terverifikasi "
            "oleh Google atau Discord."
        )
        columns = st.columns(2)
        for column, provider, label in (
            (columns[0], "google", "Lanjutkan dengan Google"),
            (columns[1], "discord", "Lanjutkan dengan Discord"),
        ):
            with column:
                if st.button(label, key=f"oauth_{provider}"):
                    try:
                        result = api_request("GET", f"/auth/{provider}/start")
                        st.link_button("Buka halaman login provider", result["authorization_url"])
                    except requests.RequestException as exc:
                        st.error(f"Provider belum siap: {exc}")
    st.info("Akun baru mendapat role `user`. Verifikasi email diperlukan untuk login.")
    st.stop()

token = st.session_state["access_token"]
try:
    profile = api_request("GET", "/auth/me", token=token)
    st.session_state["profile"] = profile
except requests.RequestException as exc:
    st.session_state.pop("access_token", None)
    st.session_state.pop("profile", None)
    st.error(f"Sesi berakhir atau API tidak tersedia: {exc}")
    st.stop()

profile = st.session_state["profile"]
role = profile["role"]
headers = {"Authorization": "Bearer " + token}
with st.sidebar:
    st.write(f"**{profile['email']}**")
    st.caption(f"Role: {role}")
    if st.button("Keluar"):
        st.session_state.pop("access_token", None)
        st.session_state.pop("profile", None)
        st.rerun()

sync_status = st.session_state.pop("oauth_sync_status", None)
if sync_status == "failed":
    st.warning("Login berhasil, tetapi role Discord belum tersinkron. Hubungi administrator.")
elif sync_status == "not_configured":
    st.info("Login berhasil. Sinkronisasi role Discord menunggu konfigurasi bot/server.")

try:
    summary = api_request("GET", "/summary", token=token)
    datasets = api_request("GET", "/datasets", token=token)
except requests.RequestException as exc:
    st.error(f"Informasi dashboard tidak dapat dimuat: {exc}")
    st.stop()

first, second, third = st.columns(3)
first.metric("Dataset", summary["datasets"])
second.metric("Baris data", summary["records"])
third.metric("Observasi", summary["observations"])
st.subheader("Dataset tersedia")

if datasets:
    dataset_frame = pd.DataFrame(
        datasets,
        columns=["ID", "Judul", "Sumber", "Format", "Validasi", "Baris", "Diperbarui"],
    )
    st.dataframe(dataset_frame, use_container_width=True, hide_index=True)
    st.subheader("Distribusi status dataset")
    st.bar_chart(dataset_frame["Validasi"].fillna("Tidak diketahui").value_counts())
else:
    st.info("Belum ada dataset yang tersedia.")

with st.expander("Observasi terstandardisasi"):
    try:
        observation_rows = api_request(
            "GET",
            "/observations",
            token=token,
            params={"limit": 2000},
        )
        if observation_rows:
            st.dataframe(
                pd.DataFrame(
                    observation_rows,
                    columns=[
                        "Sumber", "Kategori", "Negara", "Wilayah", "Spesies",
                        "Tahun", "Periode", "Indikator", "Nilai", "Satuan",
                        "URL sumber", "Diperbarui",
                    ],
                ),
                use_container_width=True,
                hide_index=True,
            )
        else:
            st.info("Belum ada observasi terstandardisasi.")
    except requests.RequestException as exc:
        st.error(f"Observasi tidak dapat dimuat: {exc}")

if role in ("administrator", "crue"):
    discovery_tab, manage_tab = st.tabs(["Penemuan data", "Impor & pembaruan"])
    with discovery_tab:
        query = st.text_input("Kata kunci", "fisheries")
        limit = st.slider("Jumlah hasil", 1, 50, 15)
        if st.button("Cari World Bank"):
            try:
                result = api_request(
                    "POST",
                    "/discovery/run",
                    token=token,
                    json={"query": query, "limit": limit},
                )
                st.success(
                    f"Ditemukan {result['discovered']} dataset "
                    f"({result['inserted']} dataset baru)."
                )
                st.dataframe(pd.DataFrame(result["items"]), use_container_width=True)
            except requests.RequestException as exc:
                st.error(f"Discovery gagal: {exc}")

        if st.button("Cari katalog KKP"):
            try:
                result = api_request(
                    "POST",
                    "/discovery/kkp",
                    token=token,
                    params={"limit": 100},
                )
                st.success(
                    f"Ditemukan {result['discovered']} dataset KKP; "
                    f"{len(result['failed_items'])} item sumber gagal."
                )
                st.dataframe(pd.DataFrame(result["items"]), use_container_width=True)
                if result["failed_items"]:
                    st.warning(pd.DataFrame(result["failed_items"]).to_string(index=False))
            except requests.RequestException as exc:
                st.error(f"Discovery KKP gagal: {exc}")

        ckan_url = st.text_input("URL portal CKAN")
        if st.button("Cari CKAN"):
            try:
                result = api_request(
                    "POST",
                    "/discovery/ckan",
                    token=token,
                    params={"base_url": ckan_url, "qtext": query, "limit": limit},
                )
                st.dataframe(pd.DataFrame(result["items"]), use_container_width=True)
            except requests.RequestException as exc:
                st.error(f"Discovery CKAN gagal: {exc}")

    with manage_tab:
        if datasets:
            choices = {
                f"{item[0]} — {item[1]}": item[0]
                for item in datasets
            }
            choice = st.selectbox("Pilih dataset", list(choices))
            dataset_id = choices[choice]
            if st.button("Impor dan simpan dataset"):
                try:
                    st.json(
                        api_request(
                            "POST",
                            f"/datasets/{dataset_id}/import",
                            token=token,
                        )
                    )
                except requests.RequestException as exc:
                    st.error(f"Impor gagal: {exc}")

            try:
                rows = api_request(
                    "GET",
                    f"/datasets/{dataset_id}/records",
                    token=token,
                )
            except requests.RequestException as exc:
                rows = []
                st.error(f"Data tidak dapat dimuat: {exc}")
            if rows:
                frame = pd.DataFrame(
                    [{"record_id": row[0], **row[2]} for row in rows]
                )
                edited = st.data_editor(
                    frame,
                    use_container_width=True,
                    hide_index=True,
                    key="editable_records",
                )
                if st.button("Simpan perubahan"):
                    old_records = {row[0]: row[2] for row in rows}
                    changed = 0
                    try:
                        for item in edited.to_dict(orient="records"):
                            record_id = int(item.pop("record_id"))
                            normalized = {
                                key: json_safe(value) for key, value in item.items()
                            }
                            if normalized != old_records.get(record_id):
                                api_request(
                                    "PUT",
                                    f"/records/{record_id}",
                                    token=token,
                                    json={"payload": normalized},
                                )
                                changed += 1
                        st.success(f"{changed} baris diperbarui; audit tercatat.")
                    except requests.RequestException as exc:
                        st.error(f"Penyimpanan berhenti karena API gagal: {exc}")
        else:
            st.info("Jalankan discovery untuk menemukan dataset.")

if datasets:
    st.subheader("Informasi dataset")
    labels = {f"{item[0]} — {item[1]}": item[0] for item in datasets}
    selected = st.selectbox("Dataset untuk ditampilkan", list(labels), key="view_dataset")
    selected_id = labels[selected]
    try:
        shown_rows = api_request(
            "GET", f"/datasets/{selected_id}/records", token=token
        )
        if shown_rows:
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Baris": row[1],
                            "Status": row[3],
                            **row[2],
                        }
                        for row in shown_rows
                    ]
                ),
                use_container_width=True,
                hide_index=True,
            )
            show_quantitative_analysis(
                shown_rows, row_index=1, payload_index=2
            )
        else:
            st.info("Dataset belum memiliki baris hasil impor.")
    except requests.RequestException as exc:
        st.error(f"Data tidak dapat dimuat: {exc}")

with st.expander("Analisis AI"):
    try:
        ollama_status = api_request("GET", "/ai/status", token=token)
        if ollama_status["connected"] and ollama_status["model_available"]:
            st.success(f"Ollama terhubung · model `{ollama_status['model']}` siap.")
        elif ollama_status["connected"]:
            st.warning(
                f"Ollama terhubung, tetapi model `{ollama_status['model']}` belum tersedia. "
                f"Model terpasang: {', '.join(ollama_status['available_models']) or 'tidak ada'}."
            )
        else:
            st.error(ollama_status["error"])
    except requests.RequestException as exc:
        st.error(f"Status Ollama tidak dapat diperiksa: {exc}")

    st.markdown(
        '<div class="agent-note">AI hanya menganalisis metadata dan sampel baris '
        'dataset yang dipilih. Penemuan serta impor data tetap dikonfirmasi '
        'pengguna dan dibatasi oleh role akun.</div>',
        unsafe_allow_html=True,
    )
    if role in ("administrator", "crue"):
        st.subheader("Publikasi analisis agregat ke Blogger")
        st.caption(
            "Ambil ulang seri tahunan KKP (item 1 dan 2), simpan snapshot "
            "tervalidasi ke database, lalu buat ringkasan dengan Ollama. "
            "Feed publik hanya berisi agregat dan statistik, bukan baris data mentah."
        )
        if st.button(
            "Ambil data KKP terbaru dan buat laporan",
            key="refresh_public_ai_report",
        ):
            try:
                with st.spinner(
                    "Mengunduh data KKP, menyimpan snapshot, dan menganalisis dengan Ollama..."
                ):
                    result = api_request(
                        "POST",
                        "/admin/public-report/refresh",
                        token=token,
                    )
                report = result["report"]
                st.success(
                    f"Snapshot tersimpan dan laporan AI dibuat · "
                    f"report #{report['report_id']}."
                )
                st.write(report["ai_summary"])
                st.caption(
                    f"Data terakhir diambil: {report['source_updated_at']} · "
                    f"model: {report['model']}"
                )
            except requests.RequestException as exc:
                st.error(f"Pembaruan laporan publik gagal: {exc}")

        st.info(
            "Untuk pembaruan harian otomatis, aktifkan workflow n8n setelah "
            "mengatur token lokal dan hostname proxy laporan Blogger."
        )
    prompt = st.text_area(
        "Pertanyaan",
        "Jelaskan kualitas data, cakupan, keterbatasan, dan analisis yang dapat dilakukan.",
        max_chars=4000,
    )
    ai_options = {"Tanpa dataset": None}
    ai_options.update(
        {f"{item[0]} — {item[1]}": item[0] for item in datasets}
    )
    ai_choice = st.selectbox("Konteks dataset", list(ai_options), key="ai_dataset")
    if st.button("Analisis"):
        try:
            result = api_request(
                "POST",
                "/ai/analyze",
                token=token,
                params={
                    "prompt": prompt,
                    **(
                        {"dataset_id": ai_options[ai_choice]}
                        if ai_options[ai_choice] is not None
                        else {}
                    ),
                },
            )
            st.write(result["analysis"])
            st.caption(f"Model: {result['model']}")
        except requests.RequestException as exc:
            st.error(f"Analisis gagal: {exc}")

if not profile.get("discord_linked"):
    if st.button("Hubungkan akun Discord untuk sinkron role"):
        try:
            result = api_request(
                "GET",
                "/auth/discord/link/start",
                token=token,
            )
            st.link_button("Lanjutkan ke Discord", result["authorization_url"])
        except requests.RequestException as exc:
            st.error(f"Integrasi Discord belum siap: {exc}")
else:
    st.caption("Akun Discord tertaut.")

if role == "administrator":
    with st.expander("Administrasi akun dan pemantauan"):
        try:
            users = api_request("GET", "/admin/users", token=token)
            runs = api_request("GET", "/admin/agent-runs", token=token)
            audit_rows = api_request("GET", "/audit", token=token)
            st.subheader("Akun")
            user_frame = pd.DataFrame(
                users,
                columns=[
                    "ID",
                    "Email",
                    "Role",
                    "Email terverifikasi",
                    "Aktif",
                    "Discord tertaut",
                    "Terdaftar",
                ],
            )
            st.dataframe(user_frame, use_container_width=True, hide_index=True)
            if users:
                account_ids = [item[0] for item in users]
                selected_user = st.selectbox("ID akun", account_ids)
                new_role = st.selectbox(
                    "Role baru", ["user", "crue", "administrator"]
                )
                if st.button("Ubah role"):
                    try:
                        result = api_request(
                            "PUT",
                            f"/admin/users/{selected_user}/role",
                            token=token,
                            json={"role": new_role},
                        )
                        st.success(
                            f"Role tersimpan; sinkronisasi Discord: "
                            f"{result['discord_sync']}."
                        )
                    except requests.RequestException as exc:
                        st.error(f"Perubahan role/sinkronisasi gagal: {exc}")
            st.subheader("Eksekusi AI agent")
            st.dataframe(pd.DataFrame(runs), use_container_width=True)
            st.subheader("Audit perubahan")
            st.dataframe(pd.DataFrame(audit_rows), use_container_width=True)
        except requests.RequestException as exc:
            st.error(f"Data administrasi tidak dapat dimuat: {exc}")
