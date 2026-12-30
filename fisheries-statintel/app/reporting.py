import json

import requests

from .db import q, transaction
from .kkp import kkp_data_url


_KIM_URL = kkp_data_url(1)
_PROVINCE_URL = kkp_data_url(2)
_KIM_METRICS = {
    "Konsumsi Ikan Masyarakat (KIM) (kg/kapita/tahun)": {
        "key": "kim_per_capita",
        "label": "Konsumsi Ikan Masyarakat",
        "unit": "kg/kapita/tahun",
    },
    "Total Serapan Ikan Konsumsi (Ton)": {
        "key": "consumption_tons",
        "label": "Total serapan ikan konsumsi",
        "unit": "ton",
    },
    "Asupan Protein Ikan (gram/kapita/hari)": {
        "key": "fish_protein",
        "label": "Asupan protein ikan",
        "unit": "gram/kapita/hari",
    },
}


def _iso(value):
    return value.isoformat() if hasattr(value, "isoformat") else str(value)


def _dataset(url):
    rows = q(
        """SELECT dataset_id,title,publisher,source_url,retrieved_at
        FROM statintel.datasets
        WHERE source_url=%s
          AND validation_status IN ('VALIDATED','VALIDATED_WITH_WARNINGS')""",
        (url,),
    )
    if not rows:
        raise ValueError(f"Dataset KKP tervalidasi belum tersedia: {url}")
    return rows[0]


def _series(dataset_id):
    rows = q(
        """SELECT metric,year,value,unit
        FROM statintel.observations
        WHERE dataset_id=%s AND year IS NOT NULL
        ORDER BY metric,year""",
        (dataset_id,),
    )
    points_by_metric = {metric: [] for metric in _KIM_METRICS}
    for metric, year, value, unit in rows:
        if metric in points_by_metric:
            points_by_metric[metric].append(
                {"year": int(year), "value": float(value), "unit": unit}
            )

    series = []
    for source_metric, definition in _KIM_METRICS.items():
        points = points_by_metric[source_metric]
        if not points:
            continue
        points.sort(key=lambda point: point["year"])
        latest = points[-1]
        previous = points[-2] if len(points) > 1 else None
        change = (
            round(latest["value"] - previous["value"], 4)
            if previous
            else None
        )
        change_percent = (
            round(change / previous["value"] * 100, 2)
            if previous and previous["value"]
            else None
        )
        series.append(
            {
                **definition,
                "points": points,
                "latest_year": latest["year"],
                "latest_value": latest["value"],
                "change_from_previous": change,
                "change_percent": change_percent,
            }
        )
    if not series:
        raise ValueError("Dataset KIM belum memiliki deret waktu numerik.")
    return series


def _provinces(dataset_id):
    latest = q(
        """SELECT MAX(year) FROM statintel.observations
        WHERE dataset_id=%s AND region IS NOT NULL""",
        (dataset_id,),
    )[0][0]
    if latest is None:
        return []
    rows = q(
        """SELECT region,value,unit
        FROM statintel.observations
        WHERE dataset_id=%s AND region IS NOT NULL AND year=%s
        ORDER BY value DESC,region""",
        (dataset_id, latest),
    )
    return [
        {
            "region": region,
            "value": float(value),
            "unit": unit,
            "year": int(latest),
        }
        for region, value, unit in rows
    ]


def _category_counts():
    rows = q(
        """SELECT o.category,COUNT(*)
        FROM statintel.observations AS o
        JOIN statintel.datasets AS d USING (dataset_id)
        WHERE d.validation_status IN ('VALIDATED','VALIDATED_WITH_WARNINGS')
        GROUP BY o.category ORDER BY COUNT(*) DESC,o.category"""
    )
    return [{"category": category, "count": count} for category, count in rows]


def _ai_summary(model, ollama_url, analysis_input):
    expected = {
        "long_term_direction": analysis_input["long_term_direction"],
        "latest_direction": analysis_input["latest_direction"],
        "frequency": "annual",
    }
    prompt = (
        "Klasifikasikan arah perubahan hanya dari angka JSON. Return JSON dengan "
        "tepat tiga key: long_term_direction, latest_direction, frequency. "
        "Arah hanya boleh bernilai up, down, atau flat; frequency harus annual. "
        "Jangan tulis penjelasan, prediksi, satuan baru, atau fakta lain.\n\n"
        + json.dumps(analysis_input, ensure_ascii=False)
    )
    try:
        response = requests.post(
            ollama_url.rstrip("/") + "/api/chat",
            json={
                "model": model,
                "stream": False,
                "think": False,
                "format": "json",
                "messages": [
                    {
                        "role": "system",
                        "content": (
                            "Keluaran Anda dikonsumsi sebagai klasifikasi data "
                            "terstruktur, bukan prosa."
                        ),
                    },
                    {"role": "user", "content": prompt},
                ],
                "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 128},
            },
            timeout=180,
        )
        response.raise_for_status()
        answer = json.loads(response.json()["message"]["content"])
    except (requests.RequestException, KeyError, TypeError, ValueError) as exc:
        raise RuntimeError(
            "Ollama tidak menghasilkan klasifikasi analisis yang valid."
        ) from exc
    if answer != expected:
        raise RuntimeError(
            "Klasifikasi Ollama tidak konsisten dengan perubahan numerik; "
            "laporan tidak diterbitkan."
        )

    kim = next(item for item in analysis_input["time_series"] if item["key"] == "kim_per_capita")
    points = kim["points"]
    first, previous, latest = points[0], points[-2], points[-1]
    long_change = previous["value"] - first["value"]
    long_percent = long_change / first["value"] * 100 if first["value"] else 0
    recent_change = latest["value"] - previous["value"]
    recent_percent = (
        recent_change / previous["value"] * 100 if previous["value"] else 0
    )
    directions = {"up": "naik", "down": "turun", "flat": "relatif tetap"}
    format_value = lambda value: f"{value:.2f}".replace(".", ",")
    return (
        f"Analisis Ollama mengklasifikasikan tren KIM {first['year']}–"
        f"{previous['year']} sebagai {directions[answer['long_term_direction']]}: "
        f"{format_value(first['value'])} menjadi {format_value(previous['value'])} "
        f"({format_value(long_percent)}%). Nilai {latest['year']} "
        f"{format_value(latest['value'])} {directions[answer['latest_direction']]} "
        f"{format_value(abs(recent_percent))}% dari {previous['year']}. Seri sumber "
        "bersifat tahunan, bukan telemetri tangkapan real-time."
    )


def generate_public_report(model, ollama_url):
    kim_dataset = _dataset(_KIM_URL)
    province_dataset = _dataset(_PROVINCE_URL)
    series = _series(kim_dataset[0])
    provinces = _provinces(province_dataset[0])
    categories = _category_counts()
    summary = q(
        """SELECT
            (SELECT COUNT(*) FROM statintel.datasets
             WHERE validation_status IN ('VALIDATED','VALIDATED_WITH_WARNINGS')),
            (SELECT COUNT(*) FROM statintel.records AS r
             JOIN statintel.datasets AS d USING (dataset_id)
             WHERE d.validation_status IN ('VALIDATED','VALIDATED_WITH_WARNINGS')),
            (SELECT COUNT(*) FROM statintel.observations AS o
             JOIN statintel.datasets AS d USING (dataset_id)
             WHERE d.validation_status IN ('VALIDATED','VALIDATED_WITH_WARNINGS'))"""
    )[0]
    datasets = [
        {
            "title": dataset[1],
            "publisher": dataset[2],
            "source_url": dataset[3],
            "retrieved_at": _iso(dataset[4]),
        }
        for dataset in (kim_dataset, province_dataset)
    ]
    report_data = {
        "metrics": {
            "validated_datasets": int(summary[0]),
            "records": int(summary[1]),
            "observations": int(summary[2]),
        },
        "time_series": series,
        "provinces": provinces,
        "province_year": provinces[0]["year"] if provinces else None,
        "categories": categories,
        "datasets": datasets,
        "data_semantics": (
            "KKP menerbitkan seri konsumsi tahunan; pemeriksaan berkala hanya "
            "mendeteksi pembaruan sumber, bukan data tangkapan real-time."
        ),
    }
    analysis_input = {
        "time_series": [
            {
                "key": item["key"],
                "label": item["label"],
                "unit": item["unit"],
                "points": item["points"],
            }
            for item in series
        ],
    }
    kim_points = next(
        (item["points"] for item in series if item["key"] == "kim_per_capita"),
        [],
    )
    if len(kim_points) < 2:
        raise ValueError("Deret KIM memerlukan minimal dua titik waktu.")
    first, previous, latest = (
        kim_points[0],
        kim_points[-2],
        kim_points[-1],
    )
    analysis_input["long_term_direction"] = (
        "up" if previous["value"] > first["value"]
        else "down" if previous["value"] < first["value"]
        else "flat"
    )
    analysis_input["latest_direction"] = (
        "up" if latest["value"] > previous["value"]
        else "down" if latest["value"] < previous["value"]
        else "flat"
    )
    analysis_input["frequency"] = "annual"
    ai_summary = _ai_summary(model, ollama_url, analysis_input)
    retrieved_at = max(
        (kim_dataset[4], province_dataset[4]),
        key=lambda value: value,
    )
    source_urls = [_KIM_URL, _PROVINCE_URL]
    with transaction() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO statintel.public_ai_reports
                (source_updated_at,model,source_urls,report_data,ai_summary)
                VALUES (%s,%s,%s::jsonb,%s::jsonb,%s)
                RETURNING report_id,generated_at""",
                (
                    retrieved_at,
                    model,
                    json.dumps(source_urls),
                    json.dumps(report_data, ensure_ascii=False),
                    ai_summary,
                ),
            )
            report_id, generated_at = cur.fetchone()
    return {
        "report_id": report_id,
        "generated_at": _iso(generated_at),
        "source_updated_at": _iso(retrieved_at),
        "model": model,
        "source_urls": source_urls,
        "data": report_data,
        "ai_summary": ai_summary,
    }


def latest_public_report():
    rows = q(
        """SELECT report_id,generated_at,source_updated_at,model,
                  source_urls,report_data,ai_summary
        FROM statintel.public_ai_reports
        ORDER BY generated_at DESC,report_id DESC LIMIT 1"""
    )
    if not rows:
        return None
    report_id, generated_at, source_updated_at, model, source_urls, data, summary = rows[0]
    return {
        "report_id": report_id,
        "generated_at": _iso(generated_at),
        "source_updated_at": _iso(source_updated_at),
        "model": model,
        "source_urls": source_urls,
        "data": data,
        "ai_summary": summary,
    }
