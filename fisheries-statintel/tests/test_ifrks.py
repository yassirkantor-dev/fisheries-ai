import unittest
from unittest.mock import patch

from fastapi import HTTPException

from app.ifrks import IFRKSQuery, agent2_is_complete
from app import main


class IFRKSTests(unittest.TestCase):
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
