import hashlib
import io
import json
from pathlib import Path

import pandas as pd


SUPPORTED_SUFFIXES = {".csv", ".json", ".xlsx"}
MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_FILES = 30
MAX_SAMPLE_ROWS = 50


def _dataframe_from_file(path, content):
    suffix = path.suffix.lower()
    if suffix == ".csv":
        return pd.read_csv(
            io.BytesIO(content),
            encoding="utf-8-sig",
            nrows=MAX_SAMPLE_ROWS,
        )
    if suffix == ".xlsx":
        return pd.read_excel(
            io.BytesIO(content),
            nrows=MAX_SAMPLE_ROWS,
        )

    payload = json.loads(content.decode("utf-8-sig"))
    if isinstance(payload, dict):
        for key in ("rows", "data", "results", "items"):
            if isinstance(payload.get(key), list):
                payload = payload[key]
                break
        else:
            payload = [payload]
    elif not isinstance(payload, list):
        payload = [payload]

    if payload and not all(isinstance(row, dict) for row in payload):
        payload = [{"value": row} for row in payload]
    return pd.json_normalize(payload[:MAX_SAMPLE_ROWS])


def collect_local_files(download_dir, incoming_dir):
    roots = (
        ("data_raw", Path(download_dir)),
        ("incoming", Path(incoming_dir)),
    )
    candidates = []
    skipped_files = []

    for source, root in roots:
        if not root.is_dir():
            raise FileNotFoundError(
                f"Configured {source} directory is unavailable."
            )
        resolved_root = root.resolve()
        for path in root.rglob("*"):
            if not path.is_file():
                continue
            relative_path = path.relative_to(root).as_posix()
            if path.is_symlink():
                skipped_files.append({
                    "source": source,
                    "file": relative_path,
                    "reason": "symbolic links are not read",
                })
                continue
            try:
                path.resolve().relative_to(resolved_root)
            except ValueError:
                skipped_files.append({
                    "source": source,
                    "file": relative_path,
                    "reason": "file resolves outside its configured folder",
                })
                continue
            if path.suffix.lower() not in SUPPORTED_SUFFIXES:
                skipped_files.append({
                    "source": source,
                    "file": relative_path,
                    "reason": "unsupported file format",
                })
                continue
            candidates.append((source, root, path, relative_path))

    candidates.sort(key=lambda item: (item[0], item[3].lower()))
    truncated_files = max(0, len(candidates) - MAX_FILES)
    files = []
    errors = []

    for source, _, path, relative_path in candidates[:MAX_FILES]:
        try:
            size = path.stat().st_size
            if size > MAX_FILE_BYTES:
                skipped_files.append({
                    "source": source,
                    "file": relative_path,
                    "reason": "file exceeds the 5 MiB limit",
                })
                continue
            content = path.read_bytes()
            frame = _dataframe_from_file(path, content)
            rows = json.loads(
                frame.to_json(
                    orient="records",
                    date_format="iso",
                    force_ascii=False,
                )
            )
        except (OSError, UnicodeError, ValueError, ImportError) as exc:
            errors.append({
                "source": source,
                "file": relative_path,
                "error_type": type(exc).__name__,
            })
            continue

        files.append({
            "source": source,
            "file": relative_path,
            "format": path.suffix.lower().lstrip("."),
            "size_bytes": len(content),
            "sha256": hashlib.sha256(content).hexdigest(),
            "columns": [str(column) for column in frame.columns],
            "sample_rows": rows,
            "sample_rows_count": len(rows),
            "sample_only": True,
        })

    return {
        "files": files,
        "file_count": len(files),
        "skipped_files": skipped_files,
        "file_errors": errors,
        "truncated_files": truncated_files,
    }
