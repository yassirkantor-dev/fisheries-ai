const fs = require("fs");
const path = require("path");
const cp = require("child_process");

const root = path.resolve(__dirname, "..");
const dataPath = path.resolve(root, "..", "docs", "data.js");
const migrationPath = path.resolve(root, "sql", "010_jabar_capture_regional.sql");

let source = fs.readFileSync(dataPath, "utf8");
source = source
  .replace(/^window\.FISHERIES_DATA\s*=\s*/, "")
  .replace(/;\s*$/, "");
const data = JSON.parse(source);

function sqlString(value) {
  return "'" + String(value == null ? "" : value).replace(/'/g, "''") + "'";
}

let sql = "BEGIN;\n";
sql += "INSERT INTO statintel.sources(source_name,source_type,base_url,enabled) VALUES ('BPS Jawa Barat','official','https://jabar.bps.go.id/',true) ON CONFLICT(source_name,base_url) DO UPDATE SET enabled=true;\n";
sql += "INSERT INTO statintel.sources(source_name,source_type,base_url,enabled) VALUES ('KKP Fisheries Statistics','official','https://bursaikan.kkp.go.id/statistik-perikanan',true) ON CONFLICT(source_name,base_url) DO UPDATE SET enabled=true;\n";
sql += "INSERT INTO statintel.datasets(source_id,external_id,title,description,source_url,format,license,publisher,validation_status,metadata) SELECT source_id,'jabar-capture-2021','Produksi Perikanan Tangkap Kabupaten/Kota Jawa Barat 2021','Snapshot resmi produksi laut dan perairan umum daratan per kabupaten/kota Jawa Barat tahun 2021.','https://jabar.bps.go.id/snapshot-jabar-capture-2021','json','Official BPS snapshot','BPS Jawa Barat','VALIDATED','{\"adapter\":\"regional_snapshot\",\"year\":2021}'::jsonb FROM statintel.sources WHERE source_name='BPS Jawa Barat' AND base_url='https://jabar.bps.go.id/' ON CONFLICT(source_url) DO UPDATE SET validation_status='VALIDATED',metadata=EXCLUDED.metadata;\n";
sql += "INSERT INTO statintel.datasets(source_id,external_id,title,description,source_url,format,license,publisher,validation_status,metadata) SELECT source_id,'jabar-fishers-2019-2024','Jumlah Nelayan Laut Jawa Barat 2019–2024','Jumlah nelayan laut Jawa Barat per tahun pada level provinsi. Data kabupaten/kota belum ditemukan pada sumber resmi yang tervalidasi.','https://bursaikan.kkp.go.id/statistik-perikanan/fishers-jabar-2019-2024','json','Official KKP data','KKP','VALIDATED','{\"adapter\":\"official_series\",\"coverage\":\"province\"}'::jsonb FROM statintel.sources WHERE source_name='KKP Fisheries Statistics' AND base_url='https://bursaikan.kkp.go.id/statistik-perikanan' ON CONFLICT(source_url) DO UPDATE SET validation_status='VALIDATED',metadata=EXCLUDED.metadata;\n";
sql += "INSERT INTO statintel.datasets(source_id,external_id,title,description,source_url,format,license,publisher,validation_status,metadata) SELECT source_id,'jabar-ntn-2019-2024','Nilai Tukar Nelayan Jawa Barat 2019–2024','Dataset placeholder. Pencarian Kaggle dan katalog KKP tidak menemukan data NTN kabupaten/kota atau nilai numerik provinsi yang dapat diverifikasi.','https://jabar.bps.go.id/id/statistics-table/1/MjM2IzI=/nilai-tukar-nelayan-jawa-barat-menurut-subsektor-perikanan--2020-2024.html','html','Official BPS table','BPS Jawa Barat','PENDING','{\"coverage\":\"regional_gap\",\"period\":\"2019-2024\",\"reason\":\"No verified regional NTN values found\"}'::jsonb FROM statintel.sources WHERE source_name='BPS Jawa Barat' AND base_url='https://jabar.bps.go.id/' ON CONFLICT(source_url) DO UPDATE SET validation_status='PENDING',metadata=EXCLUDED.metadata;\n";

for (const row of data.district || []) {
  const region = String(row.region_name || "");
  const regionCode = String(row.region_code || "");
  const marine = Number(row.marine_volume_ton);
  const inland = Number(row.inland_volume_ton);
  const metrics = [
    ["marine", "Produksi perikanan tangkap laut", marine],
    ["inland", "Produksi perikanan tangkap perairan umum daratan", inland],
    ["total", "Total produksi perikanan tangkap", marine + inland],
  ];
  for (const [kind, metric, value] of metrics) {
    if (!Number.isFinite(value)) continue;
    sql += "INSERT INTO statintel.observations(dataset_id,source,category,country,region,year,metric,value,unit,source_url,dimensions,natural_key) SELECT dataset_id,'BPS Jawa Barat','capture','Indonesia'," + sqlString(region) + ",2021," + sqlString(metric) + "," + value + ",'ton','https://jabar.bps.go.id/',jsonb_build_object('region_code'," + sqlString(regionCode) + ",'kind'," + sqlString(kind) + ",'year',2021)," + sqlString("jabar-capture-2021-" + regionCode + "-" + kind + "-2021") + " FROM statintel.datasets WHERE source_url='https://jabar.bps.go.id/snapshot-jabar-capture-2021' ON CONFLICT(dataset_id,natural_key) DO UPDATE SET value=EXCLUDED.value,updated_at=now();\n";
  }
}

for (const row of data.fishers || []) {
  const year = Number(row.observation_year);
  const value = Number(row.value);
  if (!Number.isFinite(year) || !Number.isFinite(value)) continue;
  sql += "INSERT INTO statintel.observations(dataset_id,source,category,country,region,year,metric,value,unit,source_url,dimensions,natural_key) SELECT dataset_id,'KKP','capture','Indonesia','JAWA BARAT'," + year + ",'Jumlah nelayan laut'," + value + ",'orang','https://bursaikan.kkp.go.id/statistik-perikanan',jsonb_build_object('coverage','province','observation_year'," + year + ")," + sqlString("jabar-fishers-province-" + year) + " FROM statintel.datasets WHERE source_url='https://bursaikan.kkp.go.id/statistik-perikanan/fishers-jabar-2019-2024' ON CONFLICT(dataset_id,natural_key) DO UPDATE SET value=EXCLUDED.value,updated_at=now();\n";
}

sql += "COMMIT;\n";
fs.writeFileSync(migrationPath, sql);

const targets = ["fisheries-postgres", "fisheries-postgres-backup"];
for (const container of targets) {
  const statements = sql
    .split(/;\n/)
    .map((statement) => statement.trim())
    .filter((statement) => statement && !/^BEGIN$|^COMMIT$/.test(statement));

  for (const statement of statements) {
    const result = cp.spawnSync(
      "docker",
      ["exec", "-i", container, "psql", "-v", "ON_ERROR_STOP=1", "-U", "fisheries", "-d", "fisheries"],
      { input: statement + ";\n", encoding: "utf8" },
    );

    if (result.status !== 0) {
      process.stderr.write(
        container + ": " + statement.slice(0, 260) + "\n" +
        (result.stderr || result.stdout),
      );
      process.exit(result.status || 1);
    }
  }
}

process.stdout.write(
  JSON.stringify({
    districts: (data.district || []).length,
    districtMetrics: (data.district || []).length * 3,
    fisherYears: (data.fishers || []).length,
    ntnStatus: "PENDING",
    migration: migrationPath,
  }, null, 2) + "\n"
);
