import json
import unittest
from unittest.mock import Mock, patch

from fastapi import HTTPException

from app import main, reporting
from app import public_report_proxy


class PublicReportingTests(unittest.TestCase):
    @patch("app.reporting.requests.post")
    def test_ai_summary_uses_verified_directions_and_calculated_values(self, post):
        post.return_value.json.return_value = {
            "message": {
                "content": json.dumps(
                    {
                        "long_term_direction": "up",
                        "latest_direction": "down",
                        "frequency": "annual",
                    }
                )
            }
        }
        analysis_input = {
            "long_term_direction": "up",
            "latest_direction": "down",
            "frequency": "annual",
            "time_series": [
                {
                    "key": "kim_per_capita",
                    "points": [
                        {"year": 2020, "value": 24.0},
                        {"year": 2025, "value": 26.0},
                        {"year": 2026, "value": 25.0},
                    ],
                }
            ],
        }

        result = reporting._ai_summary("test-model", "http://ollama", analysis_input)

        self.assertIn("naik", result)
        self.assertIn("turun 3,85%", result)
        self.assertIn("tahunan", result)

    @patch("app.reporting.requests.post")
    def test_ai_summary_rejects_directions_that_conflict_with_the_data(self, post):
        post.return_value.json.return_value = {
            "message": {
                "content": json.dumps(
                    {
                        "long_term_direction": "up",
                        "latest_direction": "up",
                        "frequency": "annual",
                    }
                )
            }
        }
        analysis_input = {
            "long_term_direction": "up",
            "latest_direction": "down",
            "frequency": "annual",
            "time_series": [
                {
                    "key": "kim_per_capita",
                    "points": [
                        {"year": 2020, "value": 24.0},
                        {"year": 2025, "value": 26.0},
                        {"year": 2026, "value": 25.0},
                    ],
                }
            ],
        }

        with self.assertRaisesRegex(RuntimeError, "tidak konsisten"):
            reporting._ai_summary("test-model", "http://ollama", analysis_input)

    @patch("app.reporting.q")
    def test_series_contains_only_supported_time_series_and_calculates_change(self, query):
        query.return_value = [
            (
                "Konsumsi Ikan Masyarakat (KIM) (kg/kapita/tahun)",
                2025,
                26.08,
                "kg/kapita/tahun",
            ),
            (
                "Konsumsi Ikan Masyarakat (KIM) (kg/kapita/tahun)",
                2026,
                24.57,
                "kg/kapita/tahun",
            ),
            ("Unexpected indicator", 2026, 99.0, None),
        ]

        result = reporting._series(12)

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["key"], "kim_per_capita")
        self.assertEqual(result[0]["latest_year"], 2026)
        self.assertEqual(result[0]["change_from_previous"], -1.51)
        self.assertEqual(result[0]["change_percent"], -5.79)

    @patch("app.reporting.q")
    def test_latest_report_returns_curated_aggregate_fields(self, query):
        query.return_value = [
            (
                4,
                "2026-12-29T00:00:00+00:00",
                "2026-12-28T00:00:00+00:00",
                "fisheries-analyst",
                ["https://bursaikan.kkp.go.id/statistik-perikanan/data/1"],
                {"time_series": [], "metrics": {"observations": 615}},
                "Ringkasan dari indikator tahunan.",
            )
        ]

        result = reporting.latest_public_report()

        self.assertEqual(result["report_id"], 4)
        self.assertEqual(result["data"]["metrics"]["observations"], 615)
        self.assertNotIn("records", result)
        self.assertNotIn("payload", result)

    @patch("app.main.latest_public_report", return_value=None)
    def test_public_report_endpoint_returns_not_found_until_first_generation(self, latest):
        with self.assertRaises(HTTPException) as raised:
            main.public_ai_report_latest()

        self.assertEqual(raised.exception.status_code, 404)
        latest.assert_called_once_with()

    def test_automation_report_generation_requires_dedicated_token(self):
        with patch.dict("os.environ", {"AUTO_INGEST_TOKEN": ""}):
            with self.assertRaises(HTTPException) as raised:
                main.automatic_public_report(authorization="Bearer invalid")

        self.assertEqual(raised.exception.status_code, 503)

    def test_public_report_refresh_is_restricted_to_data_roles(self):
        with self.assertRaises(HTTPException) as raised:
            main.refresh_public_report(user={"role": "user", "email": "reader"})

        self.assertEqual(raised.exception.status_code, 403)

    @patch("app.public_report_proxy.requests.get")
    def test_public_proxy_forwards_only_the_fixed_report_request(self, get):
        get.return_value.ok = True
        get.return_value.json.return_value = {"ai_summary": "Ringkasan agregat."}

        response = public_report_proxy.latest_report()

        self.assertEqual(
            get.call_args.args,
            (public_report_proxy.INTERNAL_REPORT_URL,),
        )
        self.assertEqual(get.call_args.kwargs, {"timeout": 8})
        self.assertIn(b"Ringkasan agregat.", response.body)
        self.assertEqual(response.headers["cache-control"], "no-store")

    def test_public_proxy_allows_only_the_blogger_origin(self):
        cors = next(
            middleware
            for middleware in public_report_proxy.app.user_middleware
            if middleware.cls.__name__ == "CORSMiddleware"
        )

        self.assertEqual(
            cors.kwargs["allow_origins"],
            ["https://fisheries-ai.blogspot.com"],
        )

    @patch("app.public_report_proxy.requests.post")
    def test_public_search_forwards_only_bounded_public_query(self, post):
        post.return_value.ok = True
        post.return_value.json.return_value = {
            "status": "success",
            "answer": {"summary": "Ringkasan publik."},
        }
        request = Mock()
        request.client = Mock(host="127.0.0.1")

        response = public_report_proxy.public_search(
            {
                "question": "Produksi perikanan Jawa Barat",
                "region": "jawa_barat",
                "period_start": 2021,
                "period_end": 2025,
            },
            request,
        )

        sent = post.call_args.kwargs["json"]
        self.assertEqual(sent["region"], "jawa_barat")
        self.assertEqual(sent["period_start"], 2021)
        self.assertEqual(sent["period_end"], 2025)
        self.assertLessEqual(len(sent["question"]), 1000)
        self.assertIn(b"Ringkasan publik.", response.body)

    def test_public_widget_is_embeddable_and_contains_search_form(self):
        response = public_report_proxy.search_widget()
        self.assertIn(b"Fisheries AI Indonesia", response.body)
        self.assertIn(b'id="fai-form"', response.body)
        self.assertIn(b"fetch('/search'", response.body)


if __name__ == "__main__":
    unittest.main()
