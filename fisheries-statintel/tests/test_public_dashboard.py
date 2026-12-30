import unittest
from unittest.mock import patch

from fastapi import HTTPException

from app import main


class PublicDashboardTests(unittest.TestCase):
    @patch("app.main.requests.get")
    def test_ai_status_reports_configured_model_availability(self, get):
        get.return_value.json.return_value = {
            "models": [{"name": main.MODEL}]
        }

        result = main.ai_status(user={"role": "user"})

        self.assertTrue(result["connected"])
        self.assertTrue(result["model_available"])
        self.assertEqual(result["model"], main.MODEL)
        get.assert_called_once_with(main.OLLAMA + "/api/tags", timeout=5)

    @patch("app.main.requests.get")
    def test_ai_status_reports_unavailable_ollama_explicitly(self, get):
        get.side_effect = main.requests.ConnectionError("offline")

        result = main.ai_status(user={"role": "user"})

        self.assertFalse(result["connected"])
        self.assertFalse(result["model_available"])
        self.assertTrue(result["error"])

    @patch("app.main.requests.get")
    def test_ai_status_reports_when_configured_model_is_not_installed(self, get):
        get.return_value.json.return_value = {"models": [{"name": "another-model"}]}

        result = main.ai_status(user={"role": "user"})

        self.assertTrue(result["connected"])
        self.assertFalse(result["model_available"])
        self.assertEqual(result["available_models"], ["another-model"])

    def test_world_bank_import_requests_all_observation_pages(self):
        self.assertEqual(
            main._source_request_params(
                "https://api.worldbank.org/v2/country/IDN/indicator/ER.FSH.PROD.MT?format=json",
                "json",
            ),
            {"per_page": 1000},
        )
        self.assertEqual(
            main._source_request_params("https://data.example.test/file.json", "json"),
            {},
        )

    @patch.dict("os.environ", {"AUTO_INGEST_TOKEN": ""})
    def test_auto_ingest_requires_a_configured_dedicated_token(self):
        with self.assertRaises(HTTPException) as raised:
            main._require_auto_ingest_token("Bearer anything")

        self.assertEqual(raised.exception.status_code, 503)

    @patch.dict("os.environ", {"AUTO_INGEST_TOKEN": "a" * 40})
    def test_auto_ingest_rejects_an_invalid_token(self):
        with self.assertRaises(HTTPException) as raised:
            main._require_auto_ingest_token("Bearer wrong")

        self.assertEqual(raised.exception.status_code, 401)

    @patch.dict("os.environ", {"AUTO_INGEST_TOKEN": "a" * 40})
    @patch("app.main._discover_and_import")
    def test_auto_ingest_accepts_the_dedicated_token(self, discover):
        discover.return_value = {"imported": 1}

        result = main.automatic_world_bank_import(
            main.AutomaticDiscovery(query="capture fisheries", limit=3),
            authorization="Bearer " + "a" * 40,
        )

        self.assertEqual(result, {"imported": 1})
        discover.assert_called_once_with(
            "capture fisheries",
            3,
            {"role": "crue", "email": "automation:worldbank"},
        )

    @patch("app.main.import_data")
    @patch("app.main.q")
    @patch("app.main.discover_world_bank")
    def test_auto_import_uses_only_trusted_world_bank_and_reports_stored_data(
        self, discover, query, importer
    ):
        discover.return_value = {
            "run_id": 41,
            "discovered": 2,
            "inserted": 1,
            "items": [
                {"dataset_id": 8, "title": "Capture data"},
                {"dataset_id": 9, "title": "External source"},
            ],
        }
        query.side_effect = [
            [("https://api.worldbank.org/data.json", "json", "PENDING")],
            [("https://other.example.test/data.json", "json", "PENDING")],
        ]
        importer.return_value = {"status": "VALIDATED", "records": 66}

        result = main._discover_and_import(
            "capture fisheries", 2, {"role": "crue", "email": "crew@example.test"}
        )

        self.assertEqual(result["imported"], 1)
        self.assertEqual(result["imports"][0]["records"], 66)
        self.assertEqual(result["imports"][1]["status"], "SKIPPED_UNTRUSTED_SOURCE")
        importer.assert_called_once_with(
            8, {"role": "crue", "email": "crew@example.test"}
        )

    @patch("app.main.q")
    def test_public_records_hide_unvalidated_datasets(self, query):
        query.return_value = []

        with self.assertRaises(HTTPException) as raised:
            main.public_records(7, 100)

        self.assertEqual(raised.exception.status_code, 404)
        self.assertEqual(query.call_count, 1)
        self.assertIn("VALIDATED_WITH_WARNINGS", query.call_args.args[0])

    @patch("app.main.q")
    def test_public_records_are_read_only_and_limit_is_forwarded(self, query):
        query.side_effect = [[(1,)], [(3, {"value": 12}, "OBSERVED")]]

        result = main.public_records(7, 250)

        self.assertEqual(result, [(3, {"value": 12}, "OBSERVED")])
        self.assertIn("VALIDATED", query.call_args.args[0])
        self.assertEqual(query.call_args.args[1], (7, 250))

    @patch("app.main.q")
    def test_public_observations_only_include_validated_sources(self, query):
        query.return_value = [("KKP", "capture", 2024, 420.0)]

        result = main.public_observations(category="capture", limit=250)

        self.assertEqual(result, [("KKP", "capture", 2024, 420.0)])
        self.assertIn("VALIDATED_WITH_WARNINGS", query.call_args.args[0])
        self.assertEqual(query.call_args.args[1], ("capture", 250))

    @patch.dict("os.environ", {"AUTO_INGEST_TOKEN": "k" * 40})
    @patch("app.main._import_kkp_dataset")
    @patch("app.main.discover_kkp")
    def test_kkp_automation_uses_dedicated_token_and_imports_discovered_items(
        self, discover, importer
    ):
        discover.return_value = {
            "discovered": 1,
            "failed_items": [],
            "items": [{
                "dataset_id": 45,
                "source_url": "https://bursaikan.kkp.go.id/statistik-perikanan/data/5",
                "metadata": {"item_id": 5},
            }],
        }
        importer.return_value = {
            "dataset_id": 45,
            "status": "VALIDATED",
            "observations": 20,
        }

        result = main.automatic_kkp_import(
            limit=10,
            authorization="Bearer " + "k" * 40,
        )

        self.assertEqual(result["status"], "SUCCEEDED")
        self.assertEqual(result["imported"], 1)
        importer.assert_called_once_with(
            45,
            "https://bursaikan.kkp.go.id/statistik-perikanan/data/5",
            {"item_id": 5},
            {"role": "crue", "email": "automation:kkp"},
        )

    @patch("app.main.fetch_kkp_dataset")
    def test_kkp_import_rejects_untrusted_dataset_url(self, fetch):
        with self.assertRaises(ValueError):
            main._import_kkp_dataset(
                45,
                "https://not-kkp.example.test/data/5",
                {"item_id": 5},
                {"email": "crew@example.test"},
            )
        fetch.assert_not_called()

    @patch("app.main._discover_and_import")
    @patch("app.main._discord_account")
    def test_discord_search_is_restricted_to_crew_roles(self, discord_account, search):
        discord_account.return_value = {
            "role": "user",
            "email": "user@example.test",
        }

        with self.assertRaises(HTTPException) as raised:
            main.discord_search(
                main.DiscordSearch(discord_user_id="123", query="capture fisheries"),
                authorization="Bearer service",
            )

        self.assertEqual(raised.exception.status_code, 403)
        search.assert_not_called()

    @patch("app.main._discover_and_import")
    @patch("app.main._discord_account")
    def test_discord_search_invokes_discovery_for_crew(self, discord_account, search):
        discord_account.return_value = {
            "role": "crue",
            "email": "crew@example.test",
        }
        search.return_value = {"discovered": 1, "imported": 1}

        result = main.discord_search(
            main.DiscordSearch(discord_user_id="123", query="capture fisheries"),
            authorization="Bearer service",
        )

        self.assertEqual(result, {"discovered": 1, "imported": 1})
        search.assert_called_once_with(
            "capture fisheries", 5, {"role": "crue", "email": "crew@example.test"}
        )

    @patch("app.main.q")
    @patch("app.main._discord_account")
    def test_discord_capture_returns_yearly_quantitative_table(self, account, query):
        account.return_value = {"role": "user", "email": "user@example.test"}
        query.side_effect = [
            [(3, "Capture fisheries production", "World Bank", "https://example.test", 66)],
            [("2024", 1400.0), ("2023", 1200.0)],
        ]

        result = main.discord_capture(
            main.DiscordIdentity(discord_user_id="123"),
            authorization="Bearer service",
        )

        self.assertEqual(result["dataset_id"], 3)
        self.assertEqual(
            result["observations"],
            [{"year": 2023, "value": 1200.0}, {"year": 2024, "value": 1400.0}],
        )


if __name__ == "__main__":
    unittest.main()
