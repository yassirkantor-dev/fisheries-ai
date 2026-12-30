# Data processed – kamus data

`observations_long.csv` adalah data format panjang (long format), satu baris per indikator-wilayah-tahun-sumber. Kolom `release_date` sengaja kosong karena tanggal rilis spesifik belum diverifikasi; jangan mengisinya dengan tebakan.

| Kolom | Arti |
|---|---|
| dataset_code | Kode kumpulan data/sumber |
| source_name | Nama sumber yang tercatat |
| release_date | Tanggal publikasi rilis; kosong bila belum diverifikasi |
| observation_year | Tahun yang diukur, bukan tahun publikasi |
| metric_code | Kode indikator |
| region_code / region_name | Kode dan nama wilayah BPS |
| value | Nilai numerik |
| unit | Satuan kanonik |
| data_status | official atau derived |
| is_valid | Flag validasi awal format |
| notes | Catatan konversi/definisi |

## Kode indikator
- `fishers_count`: orang (nelayan perikanan tangkap di laut), provinsi.
- `marine_capture_volume`, `inland_capture_volume`: ton.
- `marine_capture_value`, `inland_capture_value`, `production_value_rp`: rupiah nominal.
- `capture_volume_ton`: ton, jumlah produksi laut dan perairan umum daratan.
- `implied_production_value_rp_kg`: rupiah/kg, nilai produksi dibagi volume; bukan harga jual aktual yang diterima nelayan.

`region_master.csv` memuat 1 provinsi dan 27 kabupaten/kota. Kode wilayah: 32 untuk Jawa Barat dan kode 32xx untuk kabupaten/kota.
