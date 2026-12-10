# Enrich a lead list with website tech stack (CSV)

A small Python example that takes a lead list (a CSV with a website column), runs the [Website Tech Stack Detector](https://apify.com/voralabs/website-tech-stack-detector) Apify Actor (publisher: Vora Labs) on the websites, and writes the same CSV back with technology columns added: the full list of detected technologies and separate columns for CMS, ecommerce platform, analytics, CDN, payment processors and JavaScript frameworks.

**The problem:** sales and marketing teams segment leads by what their website runs on ("all Shopify stores", "sites on WordPress", "companies using HubSpot analytics"). Doing that by hand, site by site, does not scale, and the result has to land back in the lead list.

**What this example does:** keeps every lead row and every original column, in the original order, and adds:

| Column | Meaning |
| --- | --- |
| `tech_status` | `analyzed`, `skipped` (not charged) or `no website` |
| `tech_skip_reason` | Why a site was skipped, e.g. `blocked: HTTP 403 ...`, `robots_disallowed: ...`, `dns_error: ...` |
| `tech_domain` | Domain of the analyzed page |
| `tech_title` | Page title |
| `tech_count` | Number of technologies detected |
| `tech_technologies` | All detected technologies, with versions when the page shows them |
| `tech_cms`, `tech_ecommerce`, `tech_analytics`, `tech_cdn`, `tech_payments`, `tech_javascript_frameworks` | Technologies in that category |

> Disclosure: this example and the Actor are made by Vora Labs. The Actor's detection rules are an MIT-licensed snapshot of the open-source Wappalyzer rule set plus Vora Labs additions. Wappalyzer and BuiltWith are trademarks of their owners; Vora Labs is not affiliated with them.

## Quick start

```bash
git clone https://github.com/voralabs-dev/lead-list-tech-stack-enrichment-example.git
cd lead-list-tech-stack-enrichment-example
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

export APIFY_TOKEN=...        # Apify Console > Settings > API & Integrations
python enrich_leads.py --in leads.example.csv --website-column website --out enriched_leads.csv
```

Options:

- `--website-column` name of the website column (default `website`, case-insensitive). Bare domains (`example.com`) and full URLs both work.
- `--min-confidence` Actor `minConfidence`, 1-100 (default 50). Use 25 to include weak hints.
- `--max-charge` spend cap in USD for the run (default `0.50`).

## How leads are matched to results

- Leads are matched to Actor rows by website host, ignoring the scheme, path and a leading `www.`. If several leads share a website, the site is sent once and every matching lead gets the result.
- Sites that could not be analyzed (bot protection, robots.txt, DNS errors) are not in the dataset. The Actor lists them in its run summary (the `OUTPUT` record of the run's key-value store). The script reads that record to fill `tech_status` = `skipped` and `tech_skip_reason`.

## What it costs

Apify pay-per-event pricing for this Actor, read from the Apify API on 2026-12-07: one **Website analyzed** event per analyzed website, plus a $0.0005 run-start event. Sites that block, are disallowed by robots.txt or fail to load are skipped and not charged. Per 1,000 analyzed websites: $1.50 on the Apify Free plan, $1.30 Bronze, $1.10 Silver, $1.00 Gold.

A new Apify account includes monthly free credit. `--max-charge` passes Apify's per-run spend cap. Check the [Store page](https://apify.com/voralabs/website-tech-stack-detector) for current prices before you rely on these numbers.

## Sample files

- `leads.example.csv`: a made-up lead list with 9 leads (placeholder names). The websites are the Actor's own example list plus one lead with no website.
- `sample_output.csv`: the output of this script for that file. The technology data and skip reasons come from a real Actor run on 2026-12-07 (run `9NlcFuhtgWNunnFlf`, dataset `KwAGnuRfyA6ZfrWMR`, and its `OUTPUT` record); the script's join was applied locally. Websites change, so results will differ when you run it today.

| lead_id | website | tech_status | tech_cms | tech_ecommerce | tech_cdn | tech_skip_reason |
| --- | --- | --- | --- | --- | --- | --- |
| L-001 | wordpress.org | analyzed | WordPress | | | |
| L-002 | https://laravel.com | analyzed | Statamic | | Cloudflare | |
| L-003 | https://www.allbirds.com | analyzed | | Shopify | Cloudflare | |
| L-006 | nytimes.com | skipped | | | | blocked: HTTP 403: the site refused the request (DataDome). ... |
| L-007 | linkedin.com | skipped | | | | robots_disallowed: robots.txt disallows / for VoraLabsTechStackBot |
| L-009 | | no website | | | | |

## Limits worth knowing

- No JavaScript rendering: only the first HTML response, its headers and cookies are analyzed.
- The rule set is a January 2023 MIT-licensed snapshot, so many technologies launched since then are missing.
- False positives and misses happen. Treat detections as hints.
- Bot-protected sites and sites whose robots.txt forbids it are skipped by design.

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

The tests run offline with a fake client. They do not call Apify and cost nothing.

## License

MIT. See `LICENSE`.
