import json

import requests


class Tools:
    def fisheries_database_search(
        self,
        question: str,
        region: str = "indonesia",
        district: str | None = None,
        period_start: int | None = None,
        period_end: int | None = None,
    ) -> str:
        """
        Query validated PostgreSQL fisheries observations through IFRKS.

        Use thinking mode for incomplete database coverage and Kaggle metadata.
        """
        response = requests.post(
            "http://statintel-api:8787/public/ifrks/query",
            json={
                "question": question,
                "region": region,
                "district": district,
                "period_start": period_start,
                "period_end": period_end,
                "data_types": ["statistics", "research"],
                "source_types": ["government", "research", "kaggle"],
            },
            timeout=240,
        )
        response.raise_for_status()
        result = response.json()
        answer = result.get("answer") or {}
        summary = answer.get("summary") or {}
        conclusion = answer.get("conclusion") or {}
        quality = answer.get("data_quality") or result.get("data_quality") or {}

        lines = ["Analisis data perikanan:"]
        if isinstance(summary, dict):
            for key, value in summary.items():
                lines.append("- " + str(key).replace("_", " ") + " : " + str(value))
        elif summary:
            lines.append("- Ringkasan: " + str(summary))

        if isinstance(conclusion, dict):
            for value in conclusion.values():
                lines.append("- " + str(value))
        elif conclusion:
            lines.append("- Kesimpulan: " + str(conclusion))

        verification = (
            quality.get("verification")
            or quality.get("completeness")
            or quality.get("completeness_note")
        )
        if verification:
            lines.append("- Status verifikasi: " + str(verification))

        lines.append("")
        lines.append("Sumber:")
        for source in result.get("sources") or []:
            if isinstance(source, dict):
                name = (
                    source.get("name")
                    or source.get("source_name")
                    or source.get("title")
                    or "Sumber"
                )
                url = (
                    source.get("url")
                    or source.get("base_url")
                    or source.get("source_url")
                    or ""
                )
                lines.append("- " + name + (" : " + url if url else ""))

        return "\n".join(lines)
