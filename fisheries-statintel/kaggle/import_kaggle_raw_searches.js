const fs = require("fs");
const path = require("path");
const cp = require("child_process");

const root = path.resolve(__dirname, "..");
const resultsDir = path.join(root, "kaggle", "results");
const migrationPath = path.join(root, "sql", "011_kaggle_raw_search.sql");
const containers = ["fisheries-postgres", "fisheries-postgres-backup"];

function sqlString(value) {
  return "'" + String(value == null ? "" : value).replace(/'/g, "''") + "'";
}

function jsonLiteral(value) {
  return sqlString(JSON.stringify(value == null ? null : value));
}

const migration = fs.readFileSync(migrationPath, "utf8");
const files = fs.readdirSync(resultsDir)
  .filter((name) => /^kaggle_search_.+\.json$/.test(name))
  .map((name) => path.join(resultsDir, name))
  .sort();

for (const container of containers) {
  let result = cp.spawnSync(
    "docker",
    ["exec", "-i", container, "psql", "-v", "ON_ERROR_STOP=1", "-U", "fisheries", "-d", "fisheries"],
    { input: migration, encoding: "utf8" },
  );
  if (result.status !== 0) {
    process.stderr.write(container + ": " + (result.stderr || result.stdout));
    process.exit(result.status || 1);
  }

  for (const filePath of files) {
    const payload = JSON.parse(fs.readFileSync(filePath, "utf8"));
    const archivePath = "kaggle/results/" + path.basename(filePath).replace(/\\/g, "/");
    const searchedAt = payload.created_at
      ? sqlString(payload.created_at)
      : "NULL";

    let statements = "BEGIN;\n";
    statements +=
      "INSERT INTO statintel.kaggle_search_runs " +
      "(run_id,query,searched_at,status,discovered,inserted_count,duplicate_count,archive_path,raw_payload) " +
      "VALUES (" +
      (payload.run_id == null ? "NULL" : String(payload.run_id)) + "," +
      sqlString(payload.query) + "," +
      searchedAt + "," +
      sqlString(payload.status) + "," +
      (String(Number(payload.discovered) || 0)) + "," +
      (String(Number(payload.inserted) || 0)) + "," +
      (String(Number(payload.duplicates) || 0)) + "," +
      sqlString(archivePath) + "," +
      jsonLiteral(payload) + "::jsonb) " +
      "ON CONFLICT (archive_path) DO UPDATE SET " +
      "run_id=EXCLUDED.run_id,query=EXCLUDED.query,searched_at=EXCLUDED.searched_at," +
      "status=EXCLUDED.status,discovered=EXCLUDED.discovered," +
      "inserted_count=EXCLUDED.inserted_count,duplicate_count=EXCLUDED.duplicate_count," +
      "raw_payload=EXCLUDED.raw_payload,updated_at=now();\n";

    for (const item of payload.items || []) {
      const datasetRef = item.id || item.dataset_ref || item.datasetRef || null;
      if (!datasetRef) continue;
      statements +=
        "INSERT INTO statintel.kaggle_search_items " +
        "(search_run_id,dataset_ref,title,description,license_name,publisher,source_url,raw_item) " +
        "SELECT search_run_id," +
        sqlString(datasetRef) + "," +
        sqlString(item.title) + "," +
        sqlString(item.description) + "," +
        sqlString(item.license) + "," +
        sqlString(item.publisher) + "," +
        sqlString(item.source_url) + "," +
        jsonLiteral(item) + "::jsonb " +
        "FROM statintel.kaggle_search_runs WHERE archive_path=" +
        sqlString(archivePath) +
        " ON CONFLICT (search_run_id,dataset_ref) DO UPDATE SET " +
        "title=EXCLUDED.title,description=EXCLUDED.description,license_name=EXCLUDED.license_name," +
        "publisher=EXCLUDED.publisher,source_url=EXCLUDED.source_url,raw_item=EXCLUDED.raw_item;\n";
    }
    statements += "COMMIT;\n";

    result = cp.spawnSync(
      "docker",
      ["exec", "-i", container, "psql", "-v", "ON_ERROR_STOP=1", "-U", "fisheries", "-d", "fisheries"],
      { input: statements, encoding: "utf8" },
    );
    if (result.status !== 0) {
      process.stderr.write(container + " " + path.basename(filePath) + ": " + (result.stderr || result.stdout));
      process.exit(result.status || 1);
    }
  }
}

process.stdout.write(
  JSON.stringify({
    files: files.length,
    containers: containers,
  }, null, 2) + "\n"
);
