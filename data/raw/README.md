# data/raw — AI Fisheries Intelligence Jawa Barat

Folder ini menyimpan salinan sumber/ekstrak awal yang menjadi landasan dataset olahan. File tidak boleh ditimpa oleh hasil transformasi atau proyeksi. Simpan setiap pembaruan rilis sebagai file versi baru dengan tanggal pengambilan atau identitas rilis.

## Isi

- `kkp_fisher_population_jabar_2019_2024.csv`: seri jumlah nelayan perikanan tangkap di laut tingkat Provinsi Jawa Barat, 2019–2024.
- `bps_capture_production_district_2021.csv`: produksi dan nilai produksi perikanan tangkap seluruh 27 kabupaten/kota, 2021. Volume dalam ton; nilai dalam ribu rupiah.
- `bps_capture_production_province_2021_original_units.csv`: angka provinsi 2021 dengan satuan tampilan sumber asli: ton dan ribu rupiah.
- `bps_capture_production_province_2021_2024_normalized.csv`: seri provinsi 2021 dan 2024 dengan konversi satuan ke kg dan rupiah. Ini adalah ekstrak yang dinormalisasi, bukan salinan mentah persis.
- `bps_region_master_jabar.csv`: kode dan nama 27 kabupaten/kota serta Provinsi Jawa Barat.
- `source_registry.csv`: katalog sumber, cakupan, periode observasi, satuan, dan catatan asal data.

## Aturan raw data

1. Jangan mengubah nilai sumber; simpan hasil pembersihan di `data/processed`.
2. Jangan menggabungkan angka sebelum menyamakan satuan. Contoh: ton ≠ kg; ribu rupiah ≠ rupiah.
3. Tahun observasi berbeda dari tahun rilis/publikasi. Kolom `release_year` dikosongkan jika belum diverifikasi.
4. Jangan menganggap tahun yang tidak ada sebagai nol.
5. Nilai nol pada file kabupaten/kota hanya dipertahankan ketika tanda dash pada sumber dijelaskan sebagai tidak ada/nol.
6. Seri NTN, It, Ib, harga produsen/konsumen dan inflasi belum dimasukkan karena belum tersedia sebagai seri sumber yang tervalidasi dalam paket ini.
7. Jangan mengisi data 2025 atau 2026 dengan estimasi di folder raw. Simpan estimasi terpisah pada tabel/folder proyeksi.

## Penamaan versi saat pembaruan

Gunakan pola `publisher_dataset_geografi_periode_release_YYYYMMDD.csv`, misalnya `bps_capture_production_jabar_2025_release_20270115.csv`. Jangan menimpa file rilis lama.

## Validasi sebelum masuk processed

- cek penerbit dan halaman sumber;
- simpan tanggal akses dan tahun rilis;
- cocokkan definisi indikator dan satuan;
- cek duplikasi kode wilayah-periode-indikator;
- periksa total kabupaten/kota terhadap agregat provinsi;
- catat revisi dan perubahan metodologi.
