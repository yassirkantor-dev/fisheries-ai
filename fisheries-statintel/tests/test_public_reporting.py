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

    def test_public_forum_thread_rejects_unapproved_member(self):
        body = main.PublicForumThread(
            title="Pertanyaan perikanan",
            author_name="Nama",
            body="Isi diskusi",
        )

        with self.assertRaises(HTTPException) as raised:
            main.public_forum_create_thread(
                body,
                user={"role": "user", "forum_approved": False},
            )

        self.assertEqual(raised.exception.status_code, 403)

    def test_public_forum_reply_rejects_unapproved_member(self):
        body = main.PublicForumReply(author_name="Nama", body="Balasan")

        with self.assertRaises(HTTPException) as raised:
            main.public_forum_create_reply(
                "d0b72f58-bf38-41c4-bfea-607759a7be24",
                body,
                user={"role": "user", "forum_approved": False},
            )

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

    def test_public_proxy_allows_configured_frontend_origins(self):
        cors = next(
            middleware
            for middleware in public_report_proxy.app.user_middleware
            if middleware.cls.__name__ == "CORSMiddleware"
        )

        origins = cors.kwargs["allow_origins"]
        self.assertIn("https://fisheries-ai.my.id", origins)
        self.assertNotIn("https://fisheries-ai.blogspot.com", origins)
        self.assertNotIn("*", origins)

    @patch("app.public_report_proxy.requests.post")
    def test_public_forum_proxy_forwards_the_member_access_token(self, post):
        post.return_value.json.return_value = {"status": "success"}
        request = Mock()
        request.client = Mock(host="127.0.0.1")
        request.headers = {"authorization": "Bearer member-token"}

        public_report_proxy.public_forum_create_thread(
            {
                "title": "Pertanyaan perikanan",
                "author_name": "Nama",
                "body": "Isi diskusi",
            },
            request,
        )

        self.assertEqual(
            post.call_args.kwargs["headers"],
            {"Authorization": "Bearer member-token"},
        )

    @patch("app.public_report_proxy.requests.get")
    def test_public_proxy_forwards_only_bounded_database_observation_filters(self, get):
        get.return_value.ok = True
        get.return_value.json.return_value = [[7, "Dataset", "KKP", "capture"]]

        response = public_report_proxy.public_observations(category="capture", limit=250)

        self.assertEqual(
            get.call_args.args,
            (public_report_proxy.INTERNAL_PUBLIC_DATA_URL + "/observations",),
        )
        self.assertEqual(
            get.call_args.kwargs,
            {"params": {"limit": 250, "category": "capture"}, "timeout": 10},
        )
        self.assertIn(b"Dataset", response.body)
        self.assertEqual(response.headers["cache-control"], "no-store")

    @patch("app.main.q")
    def test_public_site_content_is_published_and_filtered_by_type(self, query):
        query.return_value = [
            ("menu", "Statistik", "Produksi", "", "/#produksi", 20)
        ]

        result = main.public_site_content(content_type="menu", limit=30)

        self.assertEqual(
            query.call_args.args[0].split("ORDER BY")[0].count("is_published = TRUE"),
            1,
        )
        self.assertEqual(query.call_args.args[1], ("menu", 30))
        self.assertEqual(
            result,
            [{
                "content_type": "menu",
                "group_key": "Statistik",
                "title": "Produksi",
                "description": "",
                "href": "/#produksi",
                "sort_order": 20,
            }],
        )

    def test_public_site_content_rejects_unknown_content_type(self):
        with self.assertRaises(HTTPException) as raised:
            main.public_site_content(content_type="accounts")

        self.assertEqual(raised.exception.status_code, 400)

    @patch("app.public_report_proxy.requests.get")
    def test_public_proxy_forwards_bounded_site_content_filters(self, get):
        get.return_value.ok = True
        get.return_value.json.return_value = [{"title": "Produksi"}]

        response = public_report_proxy.public_site_content(
            content_type="menu",
            limit=60,
        )

        self.assertEqual(
            get.call_args.args,
            (public_report_proxy.INTERNAL_PUBLIC_DATA_URL + "/site-content",),
        )
        self.assertEqual(
            get.call_args.kwargs,
            {"params": {"limit": 60, "content_type": "menu"}, "timeout": 10},
        )
        self.assertIn(b"Produksi", response.body)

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
                "data_types": ["statistics", "dataset", "invalid"],
                "source_types": ["government", "kaggle", "invalid"],
            },
            request,
        )

        sent = post.call_args.kwargs["json"]
        self.assertEqual(sent["region"], "jawa_barat")
        self.assertEqual(sent["data_types"], ["statistics", "dataset"])
        self.assertEqual(sent["source_types"], ["government", "kaggle"])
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
