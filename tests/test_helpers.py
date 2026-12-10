"""Offline tests. No network, no Apify account, no spend."""

import csv
import sys
from decimal import Decimal
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import enrich_leads as e  # noqa: E402


def test_read_csv_handles_bom(tmp_path):
    f = tmp_path / "l.csv"
    f.write_text("\ufeffcompany,website\nA,example.com\n", encoding="utf-8")
    header, rows = e.read_csv(f)
    assert header == ["company", "website"]
    assert rows == [{"company": "A", "website": "example.com"}]


def test_find_column_ignores_case():
    assert e.find_column(["Company", " Website"], "website") == " Website"
    with pytest.raises(ValueError):
        e.find_column(["Company"], "website")


def test_site_key_normalizes():
    assert e.site_key("https://WWW.Example.com/pricing?x=1") == "example.com"
    assert e.site_key("example.com") == "example.com"
    assert e.site_key("") == ""


def test_unique_websites_dedupes_and_skips_blank():
    rows = [{"w": "example.com"}, {"w": "https://www.example.com/"}, {"w": ""}, {"w": "iana.org"}]
    assert e.unique_websites(rows, "w") == ["example.com", "iana.org"]


def test_build_input_matches_actor_schema_field_names():
    assert e.build_input(["example.com"], 25) == {"urls": ["example.com"], "minConfidence": 25}
    with pytest.raises(ValueError):
        e.build_input([])
    with pytest.raises(ValueError):
        e.build_input(["example.com"], 0)


def test_enrich_rows_analyzed_skipped_and_missing():
    rows = [
        {"website": "https://www.allbirds.com"},
        {"website": "nytimes.com"},
        {"website": ""},
        {"website": "unknown.example"},
        {"website": "allbirds.com"},
    ]
    items = [
        {
            "inputUrl": "https://www.allbirds.com",
            "domain": "allbirds.com",
            "title": "Allbirds",
            "technologyCount": 2,
            "technologies": [{"name": "Shopify"}, {"name": "PayPal", "version": None}],
            "categories": {"Ecommerce": ["Shopify"], "Payment processors": ["PayPal"]},
        }
    ]
    summary = {"skipped": [{"input": "nytimes.com", "reason": "blocked", "detail": "HTTP 403"}]}
    out = e.enrich_rows(rows, "website", e.index_results(items), e.index_skipped(summary))
    assert out[0]["tech_status"] == "analyzed"
    assert out[0]["tech_ecommerce"] == "Shopify"
    assert out[0]["tech_payments"] == "PayPal"
    assert out[0]["tech_technologies"] == "Shopify | PayPal"
    assert out[4]["tech_status"] == "analyzed"  # same site, matched by host
    assert out[1]["tech_status"] == "skipped"
    assert out[1]["tech_skip_reason"] == "blocked: HTTP 403"
    assert out[2]["tech_status"] == "no website"
    assert out[3]["tech_skip_reason"] == "no result returned"


def test_summarize_counts_status():
    rows = [{"tech_status": "analyzed"}, {"tech_status": "skipped"}, {"tech_status": "analyzed"}]
    assert dict(e.summarize(rows)) == {"analyzed": 2, "skipped": 1}


class _Run:
    status = "SUCCEEDED"
    default_dataset_id = "DS1"
    default_key_value_store_id = "KV1"


class _FakeActor:
    def __init__(self, calls):
        self.calls = calls

    def call(self, **kwargs):
        self.calls.append(kwargs)
        return _Run()


class _FakeDataset:
    def iterate_items(self):
        yield {"inputUrl": "wordpress.org", "domain": "wordpress.org"}


class _FakeStore:
    def get_record(self, key):
        assert key == "OUTPUT"
        return {"key": key, "value": {"skipped": []}, "content_type": "application/json"}


class _FakeClient:
    def __init__(self):
        self.calls = []
        self.actor_id = None

    def actor(self, actor_id):
        self.actor_id = actor_id
        return _FakeActor(self.calls)

    def dataset(self, dataset_id):
        assert dataset_id == "DS1"
        return _FakeDataset()

    def key_value_store(self, store_id):
        assert store_id == "KV1"
        return _FakeStore()


def test_run_actor_reads_dataset_and_output_summary():
    client = _FakeClient()
    items, summary = e.run_actor(client, {"urls": ["wordpress.org"]}, Decimal("0.25"))
    assert client.actor_id == "voralabs/website-tech-stack-detector"
    assert client.calls[0]["max_total_charge_usd"] == Decimal("0.25")
    assert items[0]["domain"] == "wordpress.org"
    assert summary == {"skipped": []}


def test_sample_files_line_up():
    header, rows = e.read_csv(ROOT / "leads.example.csv")
    with (ROOT / "sample_output.csv").open(encoding="utf-8") as handle:
        out = list(csv.DictReader(handle))
    assert list(out[0].keys()) == e.output_header(header)
    assert [r["lead_id"] for r in out] == [r["lead_id"] for r in rows]
