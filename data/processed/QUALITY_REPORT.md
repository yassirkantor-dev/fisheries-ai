# Laporan pemeriksaan awal data processed

- Total baris observasi: **182**
- Wilayah master: **28** (1 provinsi + 27 kabupaten/kota)
- Status official: **126**
- Status derived: **56**

## Cakupan per indikator dan tahun

| Indikator | Tahun | Baris |
|---|---:|---:|
| `capture_volume_ton` | 2021 | 28 |
| `capture_volume_ton` | 2024 | 1 |
| `fishers_count` | 2019 | 1 |
| `fishers_count` | 2020 | 1 |
| `fishers_count` | 2021 | 1 |
| `fishers_count` | 2022 | 1 |
| `fishers_count` | 2023 | 1 |
| `fishers_count` | 2024 | 1 |
| `implied_production_value_rp_kg` | 2021 | 1 |
| `implied_production_value_rp_kg` | 2024 | 1 |
| `inland_capture_value` | 2021 | 28 |
| `inland_capture_value` | 2024 | 1 |
| `inland_capture_volume` | 2021 | 28 |
| `inland_capture_volume` | 2024 | 1 |
| `marine_capture_value` | 2021 | 28 |
| `marine_capture_value` | 2024 | 1 |
| `marine_capture_volume` | 2021 | 28 |
| `marine_capture_volume` | 2024 | 1 |
| `production_value_rp` | 2021 | 28 |
| `production_value_rp` | 2024 | 1 |

## Keterbatasan yang harus dijaga
- Data nelayan hanya agregat Provinsi Jawa Barat untuk 2019–2024; belum tersedia seri kabupaten/kota dalam paket ini.
- Produksi kabupaten/kota tersedia untuk 2021; seri provinsi tersedia untuk 2021 dan 2024. Jangan menginterpolasi atau menganggap tahun yang tidak ada bernilai nol.
- `release_date` kosong karena tanggal rilis spesifik belum dicatat/ diverifikasi. Tahun observasi tetap terpisah.
- Belum ada seri It, Ib, NTN, harga dasar penjual/pembeli, inflasi spesifik nelayan, kapal, atau biaya input. Indikator tersebut tidak dibuat-buat dan belum layak diproyeksikan.
- Nilai produksi adalah nilai nominal agregat, bukan pendapatan bersih rumah tangga nelayan.
- Nilai 0 pada tabel kabupaten/kota 2021 dipertahankan sebagai angka sumber; verifikasi legenda tabel sumber tetap diperlukan sebelum analisis substantif.
- Proyeksi dua tahun memerlukan sekurangnya tiga tahun observasi tahunan terverifikasi untuk setiap kombinasi indikator-wilayah. Dataset ini belum memenuhi syarat tersebut untuk semua indikator/wilayah.
