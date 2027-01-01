BEGIN;

CREATE TABLE IF NOT EXISTS statintel.site_content (
    content_id BIGSERIAL PRIMARY KEY,
    content_type TEXT NOT NULL
        CHECK (content_type IN ('menu', 'topic', 'law')),
    group_key TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    href TEXT NOT NULL
        CHECK (href ~ '^(/|https?://)'),
    sort_order INTEGER NOT NULL DEFAULT 0,
    is_published BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (content_type, group_key, title)
);

CREATE INDEX IF NOT EXISTS idx_statintel_site_content_public
    ON statintel.site_content (content_type, group_key, sort_order)
    WHERE is_published = TRUE;

GRANT SELECT, INSERT, UPDATE, DELETE
    ON statintel.site_content TO fisheries;
GRANT USAGE, SELECT
    ON SEQUENCE statintel.site_content_content_id_seq TO fisheries;

INSERT INTO statintel.site_content
    (content_type, group_key, title, description, href, sort_order)
VALUES
    ('menu', 'Statistik', 'Ringkasan statistik', '', '/#data', 10),
    ('menu', 'Statistik', 'Produksi', '', '/#produksi', 20),
    ('menu', 'Statistik', 'Nilai produksi', '', '/#nilai', 30),
    ('menu', 'Statistik', 'Nelayan', '', '/#nelayan', 40),
    ('menu', 'Statistik', 'Wilayah', '', '/#wilayah', 50),
    ('menu', 'Bidang perikanan', 'Perikanan tangkap', '', '/#topik-tangkap', 10),
    ('menu', 'Bidang perikanan', 'Budidaya', '', '/#topik-budidaya', 20),
    ('menu', 'Bidang perikanan', 'Pengolahan dan pemasaran', '', '/#topik-pengolahan', 30),
    ('menu', 'Bidang perikanan', 'Konservasi', '', '/#topik-konservasi', 40),
    ('menu', 'Referensi', 'Data database', '', '/#database', 10),
    ('menu', 'Referensi', 'Dasar hukum', '', '/#hukum', 20),
    ('menu', 'Referensi', 'Sumber resmi', '', '/#lainnya', 30),
    ('topic', 'Bidang perikanan', 'Perikanan tangkap',
     'Telusuri data dan informasi kegiatan penangkapan ikan. Periksa sumber, wilayah, periode, serta cakupan pencatatannya.',
     'https://kkp.go.id/', 10),
    ('topic', 'Bidang perikanan', 'Budidaya perikanan',
     'Informasi budidaya perikanan meliputi komoditas, lokasi, sarana, kesehatan ikan, dan praktik pengelolaan yang sesuai.',
     'https://kkp.go.id/djpb', 20),
    ('topic', 'Bidang perikanan', 'Pengolahan dan pemasaran',
     'Kenali informasi pengolahan hasil, mutu, keamanan pangan, distribusi, dan pemasaran produk perikanan.',
     'https://kkp.go.id/djpdspkp', 30),
    ('topic', 'Bidang perikanan', 'Konservasi sumber daya',
     'Rujukan konservasi membantu memahami perlindungan ekosistem, habitat, dan sumber daya ikan.',
     'https://kkp.go.id/djprl', 40),
    ('law', 'Undang-undang • 2004', 'UU No. 31 Tahun 2004 tentang Perikanan',
     'Kerangka umum pengelolaan sumber daya ikan, usaha perikanan, pengawasan, dan ketentuan terkait.',
     'https://peraturan.go.id/id/uu-no-31-tahun-2004', 10),
    ('law', 'Undang-undang • 2009', 'UU No. 45 Tahun 2009',
     'Perubahan atas UU No. 31 Tahun 2004; baca bersama undang-undang perikanan dan perubahan berikutnya.',
     'https://peraturan.go.id/id/uu-no-45-tahun-2009', 20),
    ('law', 'Undang-undang • 2016', 'UU No. 7 Tahun 2016',
     'Perlindungan dan pemberdayaan nelayan, pembudi daya ikan, dan petambak garam.',
     'https://peraturan.go.id/id/uu-no-7-tahun-2016', 30),
    ('law', 'Peraturan pemerintah • 2021', 'PP No. 27 Tahun 2021',
     'Mengatur penyelenggaraan bidang kelautan dan perikanan serta menjadi rujukan untuk aturan pelaksana sektor.',
     'https://peraturan.go.id/id/pp-no-27-tahun-2021', 40),
    ('law', 'Undang-undang • 2023', 'UU No. 6 Tahun 2023 tentang Cipta Kerja',
     'Menetapkan Perppu No. 2 Tahun 2022 menjadi undang-undang; periksa perubahan pasal dan aturan pelaksananya.',
     'https://peraturan.go.id/id/uu-no-6-tahun-2023', 50),
    ('law', 'Peraturan pemerintah • 2025', 'PP No. 28 Tahun 2025',
     'Penyelenggaraan perizinan berusaha berbasis risiko; peraturan ini mencabut PP No. 5 Tahun 2021.',
     'https://peraturan.go.id/id/pp-no-28-tahun-2025', 60)
ON CONFLICT (content_type, group_key, title) DO UPDATE SET
    description = EXCLUDED.description,
    href = EXCLUDED.href,
    sort_order = EXCLUDED.sort_order,
    is_published = TRUE,
    updated_at = now();

COMMIT;
