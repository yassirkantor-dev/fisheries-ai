import unittest
from unittest.mock import patch

from fastapi import HTTPException

from app import ifrks
from app.ifrks import IFRKSQuery, agent2_is_complete
from app import main


class IFRKSTests(unittest.TestCase):
    def test_public_query_skips_discovery_when_database_is_complete(self):
        payload = IFRKSQuery(question="Produksi perikanan Jawa Barat")
        context = {"observations": [{"year": 2024}], "approved_kaggle": []}
        completeness = {"complete": True, "reason": "database_match"}
        answer = {"summary": "Dari data tervalidasi."}

        with (
            patch("app.ifrks.agent2_validate", return_value=context),
            patch("app.ifrks.agent2_is_complete", return_value=completeness),
            patch("app.ifrks.agent1_research") as research,
            patch("app.ifrks.agent3_synthesize", return_value=answer),
        ):
            result = ifrks.run_public_ifrks_query(payload)

        research.assert_not_called()
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["agent_status"]["agent1"], "not_needed")

    def test_public_query_runs_kaggle_research_when_database_is_incomplete(self):
        payload = IFRKSQuery(question="Produksi perikanan budidaya")
        context = {"observations": [], "approved_kaggle": []}
        completeness = {"complete": False, "reason": "insufficient_evidence"}
        research_result = {"status": "completed", "kaggle": {"discovered": 2}}
        answer = {"summary": "Data belum cukup."}

        with (
            patch("app.ifrks.agent2_validate", side_effect=[context, context]),
            patch("app.ifrks.agent2_is_complete", side_effect=[completeness, completeness]),
            patch("app.ifrks.agent1_research", return_value=research_result) as research,
            patch("app.ifrks.agent3_synthesize", return_value=answer) as synthesize,
        ):
            result = ifrks.run_public_ifrks_query(payload)

        research.assert_called_once_with(payload)
        synthesize.assert_called_once_with(payload, context, completeness, research_result)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["agent_status"]["agent1"], "completed")

    def test_agent1_searches_kaggle_by_default(self):
        payload = IFRKSQuery(question="Dataset produksi perikanan")

        with (
            patch("app.ifrks.discover_web", return_value={"status": "completed"}),
            patch(
                "app.ifrks.discover_kaggle",
                return_value={"status": "completed", "discovered": 1},
            ) as kaggle,
        ):
            result = ifrks.agent1_research(payload)

        kaggle.assert_called_once_with(payload.question, limit=3)
        self.assertEqual(result["kaggle"]["discovered"], 1)

    def test_validator_rejects_incomplete_annual_period(self):
        payload = IFRKSQuery(
            question="Produksi tangkap Pangandaran",
            region="kabupaten_kota_jawa_barat",
            district="Pangandaran",
            period_start=2021,
            period_end=2025,
        )
        context = {
            "observations": [
                {"district": "Pangandaran", "region": "Jawa Barat", "year": 2023},
                {"district": "Pangandaran", "region": "Jawa Barat", "year": 2024},
                {"district": "Pangandaran", "region": "Jawa Barat", "year": 2025},
            ],
            "approved_kaggle": [],
        }

        result = agent2_is_complete(context, payload)

        self.assertFalse(result["complete"])
        self.assertEqual(result["missing_years"], [2021, 2022])

    @patch.dict("os.environ", {"AUTO_INGEST_TOKEN": "i" * 40})
    @patch("app.main.run_ifrks_query")
    def test_ifrks_endpoint_requires_token_and_forwards_query(self, run_query):
        run_query.return_value = {"status": "partial", "answer": {}}
        payload = IFRKSQuery(
            question="Dasar hukum perikanan Jawa Barat",
            region="jawa_barat",
            data_types=["regulation", "statistics"],
        )

        result = main.automatic_ifrks_query(
            payload,
            authorization="Bearer " + "i" * 40,
        )

        self.assertEqual(result["status"], "partial")
        run_query.assert_called_once_with(payload)

    @patch.dict("os.environ", {"AUTO_INGEST_TOKEN": "i" * 40})
    def test_ifrks_endpoint_rejects_missing_token(self):
        payload = IFRKSQuery(question="Produksi perikanan")

        with self.assertRaises(HTTPException) as raised:
            main.automatic_ifrks_query(payload, authorization="Bearer wrong")

        self.assertEqual(raised.exception.status_code, 401)


if __name__ == "__main__":
    unittest.main()
