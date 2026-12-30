import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from app import agent, main
from fastapi import HTTPException


class KaggleDiscoveryTests(unittest.TestCase):
    @patch("app.agent.finish_run")
    @patch("app.agent.register_dataset")
    @patch("app.agent.register_source")
    @patch("app.agent.start_run")
    @patch("app.agent.requests.get")
    def test_discovery_stores_public_dataset_metadata_and_license(
        self, get, start_run, register_source, register_dataset, finish_run
    ):
        start_run.return_value = 41
        register_source.return_value = 7
        register_dataset.side_effect = [(10, True), (11, False)]
        response = Mock()
        response.json.return_value = [
            {
                "ref": "owner/fish-data",
                "title": "Global Fish Data",
                "subtitle": "Open catch data",
                "ownerName": "Research Group",
                "ownerRef": "research-group",
                "licenseName": "CC0: Public Domain",
                "totalBytes": 2048,
                "lastUpdated": "2026-01-02T00:00:00Z",
                "downloadCount": 13,
                "currentVersionNumber": 3,
                "isPrivate": False,
            },
            {
                "ref": "owner/private-data",
                "title": "Private dataset",
                "isPrivate": True,
            },
            {
                "ref": "https://untrusted.example/data",
                "title": "Invalid reference",
                "isPrivate": False,
            },
            {
                "ref": "owner/second-dataset",
                "titleNullable": "Second Dataset",
                "licenseNameNullable": "Other (specified in description)",
                "isPrivate": False,
            },
        ]
        get.return_value = response

        with tempfile.TemporaryDirectory() as archive_dir:
            with patch.object(agent, "KAGGLE_RESULTS_DIR", Path(archive_dir)):
                result = agent.discover_kaggle("world fisheries", 2)
            archive_path = Path(archive_dir) / Path(result["archive_file"]).name
            archived = json.loads(archive_path.read_text(encoding="utf-8"))

        self.assertEqual(result["status"], "SUCCEEDED")
        self.assertEqual(result["discovered"], 2)
        self.assertEqual(result["inserted"], 1)
        self.assertEqual(result["duplicates"], 1)
        self.assertEqual(
            result["archive_file"].split("/")[0:2],
            ["kaggle", "results"],
        )
        self.assertEqual(archived["query"], "world fisheries")
        self.assertEqual(archived["run_id"], 41)
        self.assertEqual(archived["items"], result["items"])
        self.assertEqual(
            get.call_args.args,
            ("https://www.kaggle.com/api/v1/datasets/list",),
        )
        self.assertEqual(
            get.call_args.kwargs["params"],
            {"search": "world fisheries", "page": 1},
        )
        first = register_dataset.call_args_list[0].args[1]
        self.assertEqual(
            first["source_url"],
            "https://www.kaggle.com/datasets/owner/fish-data",
        )
        self.assertEqual(first["license"], "CC0: Public Domain")
        self.assertTrue(first["metadata"]["license_review_required"])
        finish_run.assert_called_once_with(
            41,
            {
                "status": "SUCCEEDED",
                "discovered": 2,
                "inserted": 1,
                "duplicates": 1,
                "items": result["items"],
                "archive_file": result["archive_file"],
            },
        )

    @patch("app.agent.fail_run")
    @patch("app.agent.start_run", return_value=42)
    @patch("app.agent.requests.get")
    def test_discovery_fails_explicitly_when_kaggle_payload_is_invalid(
        self, get, start_run, fail_run
    ):
        response = Mock()
        response.json.return_value = {"error": "unexpected shape"}
        get.return_value = response

        with self.assertRaises(RuntimeError):
            agent.discover_kaggle("fish")

        fail_run.assert_called_once()

    def test_discovery_rejects_empty_query_before_request(self):
        with patch("app.agent.requests.get") as get:
            with self.assertRaises(ValueError):
                agent.discover_kaggle("   ")
        get.assert_not_called()

    @patch.dict("os.environ", {"AUTO_INGEST_TOKEN": "k" * 40})
    @patch("app.main.discover_kaggle")
    def test_automation_endpoint_requires_token_and_forwards_search(
        self, discover
    ):
        discover.return_value = {"status": "SUCCEEDED", "discovered": 2}

        result = main.automatic_kaggle_discovery(
            main.AutomaticDiscovery(query="world fisheries", limit=2),
            authorization="Bearer " + "k" * 40,
        )

        self.assertEqual(result, {"status": "SUCCEEDED", "discovered": 2})
        discover.assert_called_once_with(query="world fisheries", limit=2)

    @patch.dict("os.environ", {"AUTO_INGEST_TOKEN": "k" * 40})
    @patch("app.main.discover_kaggle")
    def test_automation_endpoint_rejects_invalid_token(self, discover):
        with self.assertRaises(HTTPException) as raised:
            main.automatic_kaggle_discovery(
                main.AutomaticDiscovery(query="fisheries"),
                authorization="Bearer wrong",
            )

        self.assertEqual(raised.exception.status_code, 401)
        discover.assert_not_called()


if __name__ == "__main__":
    unittest.main()
