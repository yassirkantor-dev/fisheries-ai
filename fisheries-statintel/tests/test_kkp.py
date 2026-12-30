import unittest
from decimal import Decimal

from app.kkp import (
    add_verified_kkp_items,
    normalize_kkp_response,
    parse_indonesian_number,
    parse_kkp_catalog,
)


class KkpAdapterTests(unittest.TestCase):
    def test_indonesian_number_formats(self):
        self.assertEqual(parse_indonesian_number("24,48"), Decimal("24.48"))
        self.assertEqual(parse_indonesian_number("1.234.567"), Decimal("1234567"))
        self.assertEqual(parse_indonesian_number("1.234,56"), Decimal("1234.56"))
        self.assertIsNone(parse_indonesian_number("-"))

    def test_catalog_extracts_unique_official_item_ids(self):
        html = """
        <table>
          <tr data-title="dataset" onclick="openMatrixDetail(5, 17)"></tr>
          <tr data-title="duplicate" onclick="openMatrixDetail(5, 17)"></tr>
          <tr onclick="openMatrixDetail(3, 10)"></tr>
        </table>
        """
        items = parse_kkp_catalog(html)
        self.assertEqual(
            [(item["subject_id"], item["item_id"]) for item in items],
            [(5, 17), (3, 10)],
        )

    def test_verified_capture_endpoint_is_included_if_catalog_omits_it(self):
        items = add_verified_kkp_items([])
        self.assertIn(5, [item["item_id"] for item in items])

    def test_normalizes_yearly_capture_rows_without_inventing_missing_values(self):
        payload = {
            "success": True,
            "item": {
                "id": 17,
                "judul": "Produksi Perikanan Tangkap",
                "subjek": "Perikanan Tangkap",
                "tahun": 2024,
            },
            "matrix_rows": [{
                "label": "Produksi (Ton)",
                "2022": "1.234,5",
                "2023": "-",
            }],
        }
        rows = normalize_kkp_response(
            payload,
            dataset_id=900,
            item_id=17,
            source_url="https://bursaikan.kkp.go.id/statistik-perikanan/data/17",
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["dataset_id"], 900)
        self.assertEqual(rows[0]["year"], 2022)
        self.assertEqual(rows[0]["value"], Decimal("1234.5"))
        self.assertEqual(rows[0]["unit"], "Ton")
        self.assertEqual(rows[0]["category"], "capture")

    def test_normalizes_provincial_processing_snapshot(self):
        payload = {
            "success": True,
            "item": {
                "id": 10,
                "judul": "Jumlah Unit Pengolahan Ikan Menurut Provinsi",
                "subjek": "Pelaku Usaha & UPI",
                "tahun": 2024,
            },
            "matrix_rows": [{
                "label": "JAWA TIMUR",
                "Jumlah Unit UPI Terdaftar": "298",
            }],
        }
        rows = normalize_kkp_response(
            payload,
            dataset_id=450,
            item_id=10,
            source_url="https://bursaikan.kkp.go.id/statistik-perikanan/data/10",
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["category"], "processing")
        self.assertEqual(rows[0]["region"], "JAWA TIMUR")
        self.assertEqual(rows[0]["year"], 2024)
        self.assertIsNone(rows[0]["unit"])

    def test_rejects_unsuccessful_or_mismatched_payload(self):
        with self.assertRaises(ValueError):
            normalize_kkp_response(
                {"success": False},
                dataset_id=5,
                source_url="https://bursaikan.kkp.go.id/statistik-perikanan/data/5",
            )

        payload = {
            "success": True,
            "item": {"id": 6, "judul": "Example"},
            "matrix_rows": [{"label": "Metric", "2024": "3"}],
        }
        with self.assertRaises(ValueError):
            normalize_kkp_response(
                payload,
                dataset_id=5,
                source_url="https://bursaikan.kkp.go.id/statistik-perikanan/data/5",
            )


if __name__ == "__main__":
    unittest.main()
