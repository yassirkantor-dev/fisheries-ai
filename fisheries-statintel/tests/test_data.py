import json
import unittest

from app.data import dataframe_from_json, quantitative_summary, record_payload


class ImportDataTests(unittest.TestCase):
    def test_world_bank_response_extracts_observation_rows(self):
        body = json.dumps(
            [
                {"page": 1, "pages": 1, "total": 1},
                [
                    {
                        "country": {"id": "IDN", "value": "Indonesia"},
                        "date": "2024",
                        "value": None,
                    }
                ],
            ]
        ).encode()
        frame = dataframe_from_json(body)
        self.assertEqual(len(frame), 1)
        self.assertEqual(frame.iloc[0]["date"], "2024")
        self.assertIsNone(frame.iloc[0]["value"])
        self.assertNotIn("page", frame.columns)

    def test_missing_values_are_saved_as_json_null_not_nan(self):
        encoded = json.dumps(record_payload({"missing": float("nan"), "count": 3}))
        self.assertEqual(json.loads(encoded), {"missing": None, "count": 3})

    def test_json_import_rejects_non_record_shapes(self):
        with self.assertRaises(ValueError):
            dataframe_from_json(b'{"not":"a list"}')
        with self.assertRaises(ValueError):
            dataframe_from_json(b'["not an object row"]')

    def test_world_bank_empty_response_is_distinguished_from_invalid_json(self):
        body = b'[{"page":0,"pages":0,"per_page":0,"total":0},null]'

        self.assertTrue(dataframe_from_json(body).empty)

    def test_quantitative_summary_ignores_missing_and_non_numeric_values(self):
        rows = [
            (
                10,
                {"value": 8, "date": "2022", "decimal": 0, "note": "high"},
                "OBSERVED",
            ),
            (
                11,
                {"value": None, "date": "2021", "decimal": 0, "note": "missing"},
                "MISSING",
            ),
            (
                12,
                {"value": 2, "date": "2020", "decimal": 0, "note": "low"},
                "OBSERVED",
            ),
        ]

        numeric, summary = quantitative_summary(rows, 0, 1)

        self.assertEqual(list(numeric.index), [2020, 2021, 2022])
        self.assertEqual(numeric.index.name, "date")
        self.assertEqual(list(numeric.columns), ["value"])
        self.assertEqual(summary.loc[0, "Data terisi"], 2)
        self.assertEqual(summary.loc[0, "Rata-rata"], 5)
        self.assertEqual(summary.loc[0, "Median"], 5)
        self.assertEqual(summary.loc[0, "Minimum"], 2)
        self.assertEqual(summary.loc[0, "Maksimum"], 8)

    def test_quantitative_summary_handles_datasets_without_numbers(self):
        numeric, summary = quantitative_summary(
            [(1, {"note": "no quantitative values"}, "OBSERVED")], 0, 1
        )

        self.assertTrue(numeric.empty)
        self.assertTrue(summary.empty)


if __name__ == "__main__":
    unittest.main()
