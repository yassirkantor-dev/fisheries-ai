import argparse
import json
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CONTAINER_CODE = """
import json, os
from app.agent import discover_kaggle
result = discover_kaggle(
    query=os.environ["KAGGLE_SEARCH_QUERY"],
    limit=int(os.environ["KAGGLE_SEARCH_LIMIT"]),
)
print(json.dumps({
    "run_id": result["run_id"],
    "status": result["status"],
    "discovered": result["discovered"],
    "inserted": result["inserted"],
    "duplicates": result["duplicates"],
    "archive_file": result["archive_file"],
}))
"""


def main():
    parser = argparse.ArgumentParser(
        description="Search Kaggle public dataset metadata and archive it locally."
    )
    parser.add_argument("--query", default="fisheries")
    parser.add_argument("--limit", type=int, default=5)
    args = parser.parse_args()
    if not args.query.strip() or len(args.query) > 200:
        parser.error("--query must contain 1 to 200 characters")
    if not 1 <= args.limit <= 20:
        parser.error("--limit must be between 1 and 20")

    completed = subprocess.run(
        [
            "docker",
            "exec",
            "-e",
            "KAGGLE_SEARCH_QUERY=" + args.query,
            "-e",
            "KAGGLE_SEARCH_LIMIT=" + str(args.limit),
            "fisheries-statintel-api",
            "python",
            "-c",
            CONTAINER_CODE,
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    result = json.loads(completed.stdout.strip().splitlines()[-1])
    archive_path = ROOT / result["archive_file"]
    if not archive_path.is_file():
        raise RuntimeError(f"Local Kaggle archive not found: {archive_path}")
    result["saved_to"] = str(archive_path)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
