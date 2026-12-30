import unittest
from unittest.mock import patch

from fastapi import HTTPException

from app import main


def candidate(**overrides):
    value = {
        "dataset_slug": "research/fish-catch",
        "owner_name": "research",
        "title": "Fish catch by year",
        "description": "Catch volume by region and year",
        "license_name": "CC-BY 4.0",
        "source_url": "https://www.kaggle.com/datasets/research/fish-catch",
        "version_number": "2",
        "search_query": "fisheries",
        "checksum_sha256": "a" * 64,
        "checksum_scope": "dataset_file",
        "source_file_name": "catch.csv",
        "row_count": 2,
        "columns": [
            {"name": "region", "inferred_data_type": "string", "is_region_field": True},
            {"name": "year", "inferred_data_type": "integer", "is_period_field": True},
            {"name": "catch_tonnes", "inferred_data_type": "number"},
        ],
        "data_rows": [
            {"region": "West Java", "year": 2022, "catch_tonnes": 12.5},
            {"region": "West Java", "year": 2023, "catch_tonnes": 13.0},
        ],
        "analysis_summary": {"row_count": 2, "gpu_devices_used": ["T4 0", "T4 1"]},
        "processing": {"engine": "pandas+torch-cuda"},
    }
    value.update(overrides)
    return main.KaggleProcessedCandidate(**value)


class KaggleProcessedTests(unittest.TestCase):
    def test_only_high_confidence_relevant_licensed_samples_are_accepted(self):
        reviewed = main.KaggleReviewDecision(
            relevant=True,
            score=0.91,
            reason="Fish catch values have region and year fields.",
            model="fisheries-analyst",
        )
        self.assertEqual(main._kaggle_review_status(candidate(), reviewed), "accepted")

        no_license = candidate(license_name="Other (specified in description)")
        self.assertEqual(
            main._kaggle_review_status(no_license, reviewed),
            "needs_review",
        )
        low_score = reviewed.model_copy(update={"score": 0.62})
        self.assertEqual(main._kaggle_review_status(candidate(), low_score), "needs_review")
        unrelated = reviewed.model_copy(update={"relevant": False, "score": 0.9})
        self.assertEqual(main._kaggle_review_status(candidate(), unrelated), "rejected")

    @patch.dict("os.environ", {"AUTO_INGEST_TOKEN": "k" * 40})
    def test_processed_ingest_requires_the_existing_automation_token(self):
        submission = main.KaggleProcessedSubmission(
            candidate=candidate(),
            review={
                "relevant": True,
                "score": 0.91,
                "reason": "Fisheries data with time and region fields.",
                "model": "fisheries-analyst",
            },
        )
        with self.assertRaises(HTTPException) as raised:
            main.automatic_kaggle_processed(submission, authorization="Bearer wrong")
        self.assertEqual(raised.exception.status_code, 401)

    @patch.dict("os.environ", {"AUTO_INGEST_TOKEN": "k" * 40})
    def test_processed_ingest_rejects_noncanonical_kaggle_urls(self):
        submission = main.KaggleProcessedSubmission(
            candidate=candidate(source_url="https://attacker.example/datasets/research/fish-catch"),
            review={
                "relevant": True,
                "score": 0.91,
                "reason": "Fisheries dataset.",
                "model": "fisheries-analyst",
            },
        )
        with self.assertRaises(HTTPException) as raised:
            main.automatic_kaggle_processed(
                submission,
                authorization="Bearer " + "k" * 40,
            )
        self.assertEqual(raised.exception.status_code, 400)


if __name__ == "__main__":
    unittest.main()
