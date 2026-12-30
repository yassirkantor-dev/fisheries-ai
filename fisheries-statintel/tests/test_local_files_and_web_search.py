import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from fastapi import HTTPException

from app import agent, main
from app.local_files import collect_local_files


class LocalFileSnapshotTests(unittest.TestCase):
    def test_snapshot_reads_supported_files_and_skips_other_formats(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            downloads = root / "raw"
            incoming = root / "incoming"
            downloads.mkdir()
            incoming.mkdir()
            (downloads / "fish.csv").write_text(
                "year,catch_tons\n2024,12\n",
                encoding="utf-8",
            )
            (incoming / "prices.json").write_text(
                json.dumps({"rows": [{"year": 2025, "price": 7}]}),
                encoding="utf-8",
            )
            (incoming / "test_mount.txt").write_text(
                "not a dataset",
                encoding="utf-8",
            )

            result = collect_local_files(downloads, incoming)

        self.assertEqual(result["file_count"], 2)
        csv_file = next(file for file in result["files"] if file["file"] == "fish.csv")
        self.assertEqual(csv_file["sample_rows"], [{"year": 2024, "catch_tons": 12}])
        self.assertTrue(csv_file["sample_only"])
        self.assertEqual(len(csv_file["sha256"]), 64)
        self.assertEqual(
            result["skipped_files"],
            [{
                "source": "incoming",
                "file": "test_mount.txt",
                "reason": "unsupported file format",
            }],
        )

    def test_snapshot_fails_explicitly_if_a_source_folder_is_missing(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            missing = Path(temp_dir) / "missing"
            with self.assertRaises(FileNotFoundError):
                collect_local_files(missing, temp_dir)

    @patch.dict("os.environ", {"AUTO_INGEST_TOKEN": "a" * 40})
    @patch("app.main.finish_run")
    @patch("app.main.start_run", return_value=51)
    @patch("app.main.collect_local_files")
    def test_snapshot_endpoint_stores_manifest_without_sample_rows(
        self, collect, start_run, finish_run
    ):
        collect.return_value = {
            "files": [{
                "source": "data_raw",
                "file": "fish.csv",
                "sha256": "a" * 64,
                "sample_rows": [{"catch": 5}],
            }],
            "file_count": 1,
            "skipped_files": [],
            "file_errors": [],
            "truncated_files": 0,
        }

        result = main.automatic_local_file_snapshot(
            authorization="Bearer " + "a" * 40,
        )

        self.assertEqual(result["status"], "SUCCEEDED")
        self.assertEqual(result["files"][0]["sample_rows"], [{"catch": 5}])
        self.assertNotIn("sample_rows", finish_run.call_args.args[1]["files"][0])
        start_run.assert_called_once()

    @patch.dict("os.environ", {"AUTO_INGEST_TOKEN": "a" * 40})
    @patch("app.main.collect_local_files")
    def test_snapshot_endpoint_requires_the_automation_token(self, collect):
        with self.assertRaises(HTTPException) as raised:
            main.automatic_local_file_snapshot(authorization="Bearer wrong")

        self.assertEqual(raised.exception.status_code, 401)
        collect.assert_not_called()


class WebSearchTests(unittest.TestCase):
    @patch("app.agent.finish_run")
    @patch("app.agent.register_dataset")
    @patch("app.agent.register_source", return_value=9)
    @patch("app.agent.start_run", return_value=61)
    @patch("app.agent.requests.get")
    def test_discovery_stores_public_search_results_and_rejects_onion_urls(
        self, get, start_run, register_source, register_dataset, finish_run
    ):
        payloads = [
            {"results": [
                {"title": "Fishery report", "url": "https://example.org/report",
                 "content": "Public fisheries data"},
                {"title": "Hidden result", "url": "http://example.onion/page",
                 "content": "Not queried"},
            ]},
            {"results": [
                {"title": "FAOLEX law", "url": "https://www.fao.org/faolex/en/",
                 "content": "Legal registry"},
            ]},
            {"results": [
                {"title": "BPS NTN", "url": "https://www.bps.go.id/ntn",
                 "content": "Official fisher terms of trade"},
            ]},
        ]
        get.side_effect = [
            Mock(json=Mock(return_value=payload)) for payload in payloads
        ]
        register_dataset.side_effect = [
            (101, True),
            (102, True),
            (103, True),
        ]

        result = agent.discover_web(
            "fishery policy",
            limit=1,
            scopes=["law", "indonesia"],
        )

        self.assertEqual(result["discovered"], 3)
        self.assertEqual(result["inserted"], 3)
        self.assertEqual(len(result["searches"]), 3)
        self.assertTrue(all("onion" not in item["source_url"] for item in result["items"]))
        self.assertEqual(
            result["items"][1]["metadata"]["search_category"],
            "law",
        )
        self.assertTrue(result["items"][1]["metadata"]["license_review_required"])
        self.assertEqual(
            result["items"][1]["metadata"]["search_run_id"],
            61,
        )
        self.assertEqual(get.call_count, 3)
        self.assertEqual(
            get.call_args_list[0].kwargs["params"]["engines"],
            "google,bing",
        )
        self.assertEqual(
            get.call_args_list[0].kwargs["params"]["safesearch"],
            2,
        )
        finish_run.assert_called_once()

    @patch.dict("os.environ", {"AUTO_INGEST_TOKEN": "b" * 40})
    @patch("app.main.discover_web")
    def test_web_search_endpoint_requires_token_and_forwards_query(self, discover):
        discover.return_value = {"status": "SUCCEEDED", "discovered": 4}

        result = main.automatic_web_search(
            main.AutomaticWebSearch(
                query="fisheries laws",
                limit=2,
                scopes=["law"],
            ),
            authorization="Bearer " + "b" * 40,
        )

        self.assertEqual(result, {"status": "SUCCEEDED", "discovered": 4})
        discover.assert_called_once_with(
            query="fisheries laws",
            limit=2,
            scopes=["law"],
        )

    def test_web_search_rejects_unknown_scope_without_searching(self):
        with patch("app.agent.requests.get") as get:
            with self.assertRaises(ValueError):
                agent.discover_web("fisheries", scopes=["private"])
        get.assert_not_called()

    def test_west_java_search_includes_all_27_local_governments(self):
        with patch("app.agent.finish_run"), \
             patch("app.agent.register_dataset", side_effect=lambda source_id, item: (1, True)), \
             patch("app.agent.register_source", return_value=9), \
             patch("app.agent.start_run", return_value=61), \
             patch("app.agent.requests.get") as get:
            get.return_value = Mock(json=Mock(return_value={"results": []}))

            agent.discover_web("perikanan", limit=1, scopes=["west_java"])

        west_java_query = get.call_args_list[1].kwargs["params"]["q"]
        self.assertIn('"Kabupaten Bandung"', west_java_query)
        self.assertIn('"Kota Tasikmalaya"', west_java_query)

    @patch("app.agent.finish_run")
    @patch("app.agent._refresh_web_search_dataset")
    @patch("app.agent.register_dataset", return_value=(42, False))
    @patch("app.agent.register_source", return_value=9)
    @patch("app.agent.start_run", return_value=62)
    @patch("app.agent.requests.get")
    def test_duplicate_search_result_refreshes_current_run_metadata(
        self, get, start_run, register_source, register_dataset,
        refresh_dataset, finish_run
    ):
        get.return_value = Mock(json=Mock(return_value={
            "results": [{
                "title": "Official fisheries statistics",
                "url": "https://data.example.org/fisheries",
                "content": "Updated statistics catalog",
            }],
        }))

        result = agent.discover_web(
            "fisheries statistics",
            limit=1,
            scopes=["indonesia"],
        )

        self.assertEqual(result["inserted"], 0)
        refresh_dataset.assert_called_once()
        self.assertEqual(refresh_dataset.call_args.args[1], 42)
        self.assertEqual(
            refresh_dataset.call_args.args[2]["metadata"]["search_run_id"],
            62,
        )


if __name__ == "__main__":
    unittest.main()
