import json

import pandas as pd


def dataframe_from_json(content):
    payload = json.loads(content.decode("utf-8-sig"))
    if (
        isinstance(payload, list)
        and len(payload) == 2
        and isinstance(payload[0], dict)
        and payload[0].get("page") == 0
        and payload[0].get("total") == 0
        and payload[1] is None
    ):
        return pd.DataFrame()
    if (
        isinstance(payload, list)
        and len(payload) == 2
        and isinstance(payload[0], dict)
        and ("page" in payload[0] or "message" in payload[0])
        and isinstance(payload[1], list)
    ):
        payload = payload[1]
    if not isinstance(payload, list) or any(not isinstance(row, dict) for row in payload):
        raise ValueError("JSON must contain a list of record objects")
    return pd.json_normalize(payload)


def json_safe(value):
    if value is None or value is pd.NA:
        return None
    if isinstance(value, dict):
        return {key: json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(item) for item in value]
    missing = pd.isna(value)
    if not hasattr(missing, "__iter__") and bool(missing):
        return None
    if hasattr(value, "item"):
        return json_safe(value.item())
    return value


def quantitative_summary(rows, row_index, payload_index):
    records = []
    for row in rows:
        payload = row[payload_index]
        item = payload.copy() if isinstance(payload, dict) else {"Data": payload}
        item["Baris"] = row[row_index]
        records.append(item)

    frame = pd.DataFrame(records)
    if frame.empty:
        return pd.DataFrame(), pd.DataFrame()

    def normalized_name(column):
        return "".join(character for character in column.lower() if character.isalnum())

    time_column = next(
        (
            column
            for column in frame.columns
            if normalized_name(column) in {"date", "year", "tahun", "time", "period"}
        ),
        None,
    )
    excluded = {
        "baris",
        "decimal",
        "id",
        "recordid",
        "datasetid",
        "rownumber",
    }
    if time_column is not None:
        excluded.add(time_column)
    payload_columns = [
        column for column in frame.columns if normalized_name(column) not in excluded
    ]
    numeric = frame[payload_columns].apply(pd.to_numeric, errors="coerce")
    numeric = numeric.loc[:, numeric.notna().any()]
    if numeric.empty:
        return numeric, pd.DataFrame()

    if time_column is not None:
        time_index = pd.to_numeric(frame[time_column], errors="coerce")
        if not time_index.notna().all():
            time_index = pd.to_datetime(frame[time_column], errors="coerce")
        if time_index.notna().any():
            numeric.index = time_index
            numeric = numeric.loc[numeric.index.notna()].sort_index()
            numeric.index.name = time_column
        else:
            numeric.index = frame["Baris"]
            numeric.index.name = "Baris"
    else:
        numeric.index = frame["Baris"]
        numeric.index.name = "Baris"

    stats = pd.DataFrame(
        {
            "Variabel": numeric.columns,
            "Data terisi": numeric.count().values,
            "Rata-rata": numeric.mean().values,
            "Median": numeric.median().values,
            "Minimum": numeric.min().values,
            "Maksimum": numeric.max().values,
        }
    )
    return numeric, stats


def record_payload(record):
    return {key: json_safe(value) for key, value in record.items()}
