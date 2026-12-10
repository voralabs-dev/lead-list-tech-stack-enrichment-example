#!/usr/bin/env python3
"""Enrich a lead list (CSV) with each company's website technology stack, using the Vora Labs "Website Tech Stack Detector" Actor.

Actor: https://apify.com/voralabs/website-tech-stack-detector

    export APIFY_TOKEN=...           # your Apify API token
    python enrich_leads.py --in leads.example.csv --website-column website --out enriched_leads.csv

The Actor fetches each website once and matches the page, headers and cookies against a fingerprint set
(an MIT-licensed snapshot of the open-source Wappalyzer rules plus Vora Labs additions). It respects robots.txt.

Every lead row is kept, in its original order, with its original columns. These columns are added:

    tech_status, tech_skip_reason, tech_domain, tech_title, tech_count, tech_technologies,
    tech_cms, tech_ecommerce, tech_analytics, tech_cdn, tech_payments, tech_javascript_frameworks

tech_status is "analyzed", "skipped" (blocked, robots.txt, DNS error, ...; see tech_skip_reason) or "no website".

Running the Actor is billed by Apify pay-per-event pricing (one event per analyzed website plus a small start event).
Skipped sites are not charged. A new Apify account has free monthly credit. --max-charge caps the spend for one run;
the default is $0.50.
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
from collections import Counter
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

ACTOR_ID = "voralabs/website-tech-stack-detector"

# Added column -> category name in the Actor's "categories" object.
CATEGORY_COLUMNS = {
    "tech_cms": "CMS",
    "tech_ecommerce": "Ecommerce",
    "tech_analytics": "Analytics",
    "tech_cdn": "CDN",
    "tech_payments": "Payment processors",
    "tech_javascript_frameworks": "JavaScript frameworks",
}

ADDED_COLUMNS = [
    "tech_status",
    "tech_skip_reason",
    "tech_domain",
    "tech_title",
    "tech_count",
    "tech_technologies",
    *CATEGORY_COLUMNS,
]


def read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    """Read a CSV with a header row. Returns (header, rows). Handles a UTF-8 BOM from Excel exports."""
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ValueError(f"{path} has no header row.")
        header = list(reader.fieldnames)
        rows = [{k: (v if v is not None else "") for k, v in row.items() if k is not None} for row in reader]
    return header, rows


def find_column(header: list[str], name: str) -> str:
    wanted = name.strip().lower()
    for column in header:
        if column.strip().lower() == wanted:
            return column
    raise ValueError(f"Column {name!r} not found. Columns in the file: {', '.join(header)}")


def site_key(value: str) -> str:
    """Lowercase host without scheme, path or a leading www. Used to match rows to Actor results."""
    text = (value or "").strip().lower()
    if not text:
        return ""
    if "://" not in text:
        text = "http://" + text
    try:
        host = urlsplit(text).hostname or ""
    except ValueError:
        host = ""
    host = host.strip(".")
    return host[4:] if host.startswith("www.") else host


def unique_websites(rows: list[dict[str, str]], column: str) -> list[str]:
    """Distinct websites in row order. Repeats of the same site are sent once."""
    seen: set[str] = set()
    sites: list[str] = []
    for row in rows:
        value = (row.get(column) or "").strip()
        key = site_key(value)
        if not key or key in seen:
            continue
        seen.add(key)
        sites.append(value)
    return sites


def build_input(sites: list[str], min_confidence: int = 50) -> dict[str, Any]:
    """Build the Actor input. Field names match the Actor's input schema."""
    if not sites:
        raise ValueError("The website column has no websites.")
    if not 1 <= min_confidence <= 100:
        raise ValueError("min confidence must be between 1 and 100")
    return {"urls": sites, "minConfidence": min_confidence}


def index_results(items: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    by_key: dict[str, dict[str, Any]] = {}
    for item in items:
        for field in ("inputUrl", "domain", "finalUrl"):
            key = site_key(str(item.get(field) or ""))
            if key and key not in by_key:
                by_key[key] = item
    return by_key


def index_skipped(summary: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    """Skipped sites are listed in the run's OUTPUT record, not in the dataset."""
    by_key: dict[str, dict[str, Any]] = {}
    for entry in (summary or {}).get("skipped") or []:
        for field in ("input", "url"):
            key = site_key(str(entry.get(field) or ""))
            if key and key not in by_key:
                by_key[key] = entry
    return by_key


def _names(values: Any) -> str:
    return " | ".join(str(v) for v in (values or []))


def enrich_rows(
    rows: list[dict[str, str]],
    column: str,
    results: dict[str, dict[str, Any]],
    skipped: dict[str, dict[str, Any]],
) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for row in rows:
        new = dict(row)
        for c in ADDED_COLUMNS:
            new[c] = ""
        key = site_key(row.get(column) or "")
        if not key:
            new["tech_status"] = "no website"
            out.append(new)
            continue
        record = results.get(key)
        if record is not None:
            categories = record.get("categories") or {}
            new["tech_status"] = "analyzed"
            new["tech_domain"] = str(record.get("domain") or "")
            new["tech_title"] = str(record.get("title") or "")
            technologies = record.get("technologies") or []
            new["tech_count"] = str(record.get("technologyCount", len(technologies)))
            new["tech_technologies"] = " | ".join(
                t["name"] + (f" {t['version']}" if t.get("version") else "") for t in technologies if t.get("name")
            ) or _names(record.get("technologyNames"))
            for added, category in CATEGORY_COLUMNS.items():
                new[added] = _names(categories.get(category))
        elif key in skipped:
            entry = skipped[key]
            new["tech_status"] = "skipped"
            reason = entry.get("reason") or ""
            detail = entry.get("detail") or ""
            new["tech_skip_reason"] = f"{reason}: {detail}" if reason and detail else (reason or detail)
        else:
            new["tech_status"] = "skipped"
            new["tech_skip_reason"] = "no result returned"
        out.append(new)
    return out


def output_header(header: list[str]) -> list[str]:
    return header + [c for c in ADDED_COLUMNS if c not in header]


def write_csv(header: list[str], rows: list[dict[str, str]], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=header, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def summarize(rows: list[dict[str, str]]) -> Counter:
    return Counter(row.get("tech_status") or "unknown" for row in rows)


def _run_field(run: Any, attr: str, key: str) -> Any:
    # apify-client 3.x returns a model object; older versions return a dict.
    value = getattr(run, attr, None)
    if value is None and isinstance(run, dict):
        value = run.get(key)
    return value


def run_actor(client: Any, run_input: dict[str, Any], max_charge: Decimal) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Run the Actor and return (dataset items, OUTPUT summary with the skipped list)."""
    run = client.actor(ACTOR_ID).call(run_input=run_input, max_total_charge_usd=max_charge)
    if run is None:
        raise RuntimeError("The Actor run did not return a run object.")
    status = _run_field(run, "status", "status")
    if status and status != "SUCCEEDED":
        raise RuntimeError(f"The Actor run finished with status {status}.")
    items = list(client.dataset(_run_field(run, "default_dataset_id", "defaultDatasetId")).iterate_items())
    summary: dict[str, Any] = {}
    record = client.key_value_store(_run_field(run, "default_key_value_store_id", "defaultKeyValueStoreId")).get_record("OUTPUT")
    if record and isinstance(record.get("value"), dict):
        summary = record["value"]
    return items, summary


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--in", dest="input_csv", type=Path, required=True, help="Lead list CSV with a header row")
    parser.add_argument("--website-column", default="website", help="Name of the website column (default: website)")
    parser.add_argument("--out", type=Path, default=Path("enriched_leads.csv"), help="CSV to write")
    parser.add_argument("--min-confidence", type=int, default=50, help="Actor minConfidence, 1-100 (default 50)")
    parser.add_argument("--max-charge", default="0.50", help="Spend cap in USD for this run (default 0.50)")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    token = os.environ.get("APIFY_TOKEN")
    if not token:
        print("Set APIFY_TOKEN to your Apify API token.", file=sys.stderr)
        return 2

    header, rows = read_csv(args.input_csv)
    column = find_column(header, args.website_column)
    run_input = build_input(unique_websites(rows, column), args.min_confidence)

    from apify_client import ApifyClient  # imported late so the helpers above work without it

    items, summary = run_actor(ApifyClient(token), run_input, Decimal(args.max_charge))
    enriched = enrich_rows(rows, column, index_results(items), index_skipped(summary))
    write_csv(output_header(header), enriched, args.out)
    counts = ", ".join(f"{k}: {v}" for k, v in sorted(summarize(enriched).items()))
    print(f"Wrote {len(enriched)} rows to {args.out} ({counts})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
