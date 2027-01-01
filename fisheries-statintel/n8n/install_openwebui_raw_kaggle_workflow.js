const fs = require("fs");
const path = require("path");
const cp = require("child_process");

const workflowPath = path.resolve(
  __dirname,
  "openwebui_raw_kaggle_ollama_workflow.json",
);
const workflow = JSON.parse(fs.readFileSync(workflowPath, "utf8"));
const workflowId = "USPj9eqP9NOqFf7m";

function sqlString(value) {
  return "'" + String(value == null ? "" : value).replace(/'/g, "''") + "'";
}

function jsonString(value) {
  return sqlString(JSON.stringify(value));
}

const sql = [
  "BEGIN;",
  [
    "UPDATE workflow_entity SET",
    "name=" + sqlString(workflow.name) + ",",
    "active=true,",
    "nodes=" + jsonString(workflow.nodes) + "::json,",
    "connections=" + jsonString(workflow.connections) + "::json,",
    "settings=" + jsonString(workflow.settings) + "::json,",
    "description=" + sqlString("OpenWebUI -> n8n -> PostgreSQL raw/validated -> Ollama -> OpenWebUI") + ",",
    "\"versionCounter\"=\"versionCounter\"+1,",
    "\"updatedAt\"=now()",
    "WHERE id=" + sqlString(workflowId) + ";",
  ].join(" "),
  [
    "INSERT INTO webhook_entity",
    "(\"webhookPath\",method,node,\"webhookId\",\"pathLength\",\"workflowId\")",
    "VALUES",
    "(" + sqlString("fisheries-ai-agent") + ",",
    sqlString("POST") + ",",
    sqlString("OpenWebUI Input") + ",",
    sqlString("fisheries-ai-agent") + ",",
    "1," + sqlString(workflowId) + ")",
    "ON CONFLICT (\"webhookPath\",method) DO UPDATE SET",
    "node=EXCLUDED.node,\"webhookId\"=EXCLUDED.\"webhookId\",",
    "\"pathLength\"=EXCLUDED.\"pathLength\",\"workflowId\"=EXCLUDED.\"workflowId\";",
  ].join(" "),
  "COMMIT;",
].join("\n");

const result = cp.spawnSync(
  "docker",
  [
    "exec",
    "-i",
    "fisheries-postgres-backup",
    "psql",
    "-v",
    "ON_ERROR_STOP=1",
    "-U",
    "fisheries",
    "-d",
    "fisheries",
  ],
  { input: sql, encoding: "utf8" },
);

if (result.status !== 0) {
  process.stderr.write(result.stderr || result.stdout);
  process.exit(result.status || 1);
}

const restart = cp.spawnSync(
  "docker",
  ["restart", "fisheries-n8n"],
  { encoding: "utf8" },
);

if (restart.status !== 0) {
  process.stderr.write(restart.stderr || restart.stdout);
  process.exit(restart.status || 1);
}

process.stdout.write(
  JSON.stringify({
    workflow_id: workflowId,
    webhook_path: "fisheries-ai-agent",
    active: true,
  }, null, 2) + "\n"
);
