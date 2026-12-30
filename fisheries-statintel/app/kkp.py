import hashlib
import json
import re
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser

import requests


KKP_BASE_URL = "https://bursaikan.kkp.go.id"
KKP_CATALOG_URL = KKP_BASE_URL + "/statistik-perikanan?subjek=all"
REQUEST_TIMEOUT = 30
_YEAR_RE = re.compile(r"^(?:19|20)\d{2}$")
_VERIFIED_EXTRA_ITEM_IDS = (5,)
_MONTHS = {
    "januari", "februari", "maret", "april", "mei", "juni",
    "juli", "agustus", "september", "oktober", "november", "desember",
    "tahunan",
}


class _CatalogParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.items = []

    def handle_starttag(self, tag, attrs):
        if tag != "tr":
            return

        attributes = dict(attrs)
        match = re.search(
            r"openMatrixDetail\s*\(\s*(\d+)\s*,\s*(\d+)\s*\)",
            attributes.get("onclick", ""),
        )
        if match:
            self.items.append({
                "subject_id": int(match.group(1)),
                "item_id": int(match.group(2)),
                "catalog_title": attributes.get("data-title", ""),
            })


def parse_kkp_catalog(html):
    parser = _CatalogParser()
    parser.feed(html)
    unique = {}
    for item in parser.items:
        unique[item["item_id"]] = item
    return list(unique.values())


def add_verified_kkp_items(items):
    candidates = list(items)
    known_ids = {item["item_id"] for item in candidates}
    for item_id in _VERIFIED_EXTRA_ITEM_IDS:
        if item_id not in known_ids:
            candidates.append({
                "subject_id": None,
                "item_id": item_id,
                "catalog_title": "Verified public KKP data endpoint",
            })
    return candidates


def kkp_data_url(item_id):
    item_id = int(item_id)
    if item_id < 1:
        raise ValueError("KKP item ID must be positive")
    return f"{KKP_BASE_URL}/statistik-perikanan/data/{item_id}"


def fetch_kkp_catalog():
    response = requests.get(KKP_CATALOG_URL, timeout=REQUEST_TIMEOUT)
    response.raise_for_status()
    items = add_verified_kkp_items(parse_kkp_catalog(response.text))
    if not items:
        raise ValueError("KKP catalog did not contain any dataset IDs")
    return items


def fetch_kkp_dataset(item_id):
    response = requests.get(kkp_data_url(item_id), timeout=REQUEST_TIMEOUT)
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict) or payload.get("success") is not True:
        raise ValueError(f"KKP item {item_id} returned an unsuccessful response")
    item = payload.get("item")
    if not isinstance(item, dict) or str(item.get("id")) != str(item_id):
        raise ValueError(f"KKP item {item_id} returned mismatched metadata")
    return payload, response.content


def parse_indonesian_number(value):
    if value is None:
        return None

    text = str(value).strip().replace("\u00a0", "").replace(" ", "")
    if not text or text in {"-", "—", "–", "n/a", "N/A"}:
        return None

    if "," in text:
        if "." in text and text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        elif "." not in text:
            text = text.replace(",", ".")
        else:
            text = text.replace(",", "")
    elif re.fullmatch(r"-?\d{1,3}(?:\.\d{3})+", text):
        text = text.replace(".", "")

    try:
        number = Decimal(text)
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


def _year(value):
    text = str(value or "").strip()
    return int(text) if _YEAR_RE.fullmatch(text) else None


def _unit(text):
    match = re.search(r"\(([^()]*)\)", str(text or ""))
    return match.group(1).strip() or None if match else None


def _category(title, subject, row_label):
    row = str(row_label or "").casefold()
    item = f"{title or ''} {subject or ''}".casefold()
    if "tangkap" in row or "capture" in row:
        return "capture"
    if "budidaya" in row or "aquaculture" in row:
        return "aquaculture"
    if any(word in item for word in ("tangkap", "capture")):
        return "capture"
    if any(word in item for word in ("budidaya", "bioflok", "aquaculture")):
        return "aquaculture"
    if any(word in item for word in ("perdagangan", "ekspor", "impor", "trade")):
        return "trade"
    if any(word in item for word in ("pengolahan", "upi", "processing")):
        return "processing"
    if "konsumsi" in item or "consumption" in item:
        return "consumption"
    return "fisheries_support"


def normalize_kkp_response(payload, dataset_id, source_url, item_id=None):
    if not isinstance(payload, dict) or payload.get("success") is not True:
        raise ValueError("KKP response is not marked successful")

    item = payload.get("item")
    if not isinstance(item, dict):
        raise ValueError("KKP response is missing item metadata")
    expected_item_id = dataset_id if item_id is None else item_id
    if str(item.get("id")) != str(expected_item_id):
        raise ValueError("KKP response item ID does not match the dataset")

    rows = payload.get("matrix_rows")
    if rows is None:
        rows = payload.get("rows")
    if not isinstance(rows, list) or not rows:
        raise ValueError("KKP response contains no matrix rows")

    title = str(item.get("judul") or "").strip()
    subject = str(item.get("subjek") or "").strip()
    published_year = _year(item.get("tahun"))
    if published_year is None and item.get("tanggal"):
        published_year = _year(str(item["tanggal"])[-4:])

    observations = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        row_label = str(row.get("label") or "").strip()
        for header, raw_value in row.items():
            if header == "label":
                continue
            value = parse_indonesian_number(raw_value)
            if value is None:
                continue

            header_text = str(header).strip()
            header_year = _year(header_text)
            period_label = (
                header_text.casefold()
                if header_text.casefold() in _MONTHS
                else None
            )
            metric = row_label if header_year or period_label else header_text
            if not metric:
                continue

            is_regional = any(
                word in title.casefold()
                for word in ("menurut provinsi", "kabupaten/kota")
            )
            region = row_label or None if is_regional else None
            year = header_year or published_year
            unit = _unit(metric) or _unit(header_text)
            category = _category(title, subject, row_label)
            dimensions = {
                "row_label": row_label or None,
                "column_label": header_text,
            }
            identity = {
                "dataset_id": int(dataset_id),
                "category": category,
                "country": "Indonesia",
                "region": region,
                "species": None,
                "year": year,
                "period_label": period_label,
                "metric": metric,
                "unit": unit,
                "dimensions": dimensions,
            }
            natural_key = hashlib.sha256(
                json.dumps(
                    identity,
                    sort_keys=True,
                    ensure_ascii=False,
                    separators=(",", ":"),
                ).encode("utf-8")
            ).hexdigest()

            observations.append({
                **identity,
                "source": "KKP",
                "value": value,
                "source_url": source_url,
                "natural_key": natural_key,
            })

    if not observations:
        raise ValueError("KKP matrix contains no numeric observations")
    return observations
