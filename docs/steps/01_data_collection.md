# Step 1 — Data collection

Goal: a complete, timestamped set of articles from 9 Vietnamese outlets for one 4-week window,
so that "who published a story first" and "who reused whose text" can be measured.

## Scope

| Item | Value |
|---|---|
| Outlets | tuoitre, thanhnien, dantri, vietnamnet, znews, vtv, vov, vietnamplus (TTXVN), vnexpress |
| Period | 2026-11-09 → 2026-12-07, Vietnam local time (UTC+7), both ends inclusive |
| Sections | all sections are kept (VOV: 5 core sections only, see below); video/photo/podcast/e-magazine URLs are skipped |
| Publish time | from the article page: `article:published_time`, JSON-LD `datePublished`, `PublishDate` meta |

Sitemap `<lastmod>` is **not** used as publish time — it is sometimes a later update time. It is only
used to pre-select candidate URLs (window: start − 1 day … end + 40 days).

Why these outlets and not others (kenh14, 24h, nld, sggp): see [DECISIONS.md](../DECISIONS.md) D1.

## How it works

```
config/outlets.yaml ──► backfill_sitemap.py discover ──► articles (fetch_status = pending)
                                                    │
                        backfill_sitemap.py fetch ──┘──► articles (ok / empty / skipped / error)
                                                         title, lead, body, tail, published_at, section
```

1. **discover** — for each outlet, list article URLs of the period:
   - `sitemap_template`: monthly / 5-day / daily sitemap files expanded from a URL template
     (Tuổi Trẻ, Thanh Niên, Dân Trí, …);
   - `sitemap_index`: read a sitemap index and keep child sitemaps that match the period;
     `sorted_desc` stops early on very large newest-first sitemaps;
   - `vnexpress_listing`: VnExpress sitemaps redirect automated clients to the homepage, so URLs come
     from category listing pages instead.
2. **fetch** — download every pending URL, extract with trafilatura and store:
   - `lead` + `body` (precision mode),
   - `tail` — end-of-article lines that precision mode drops: precision tail + short recall-mode lines
     + byline/source CSS elements. This is where credits such as "(TTXVN/Vietnam+)" or "Theo VnExpress"
     live (D7), and Step 2 depends on it.
   - `published_at` from meta tags; rows whose publish time falls outside the period become `skipped`.
3. **stats** — per-outlet status table, publish-time coverage, articles per day.

`analysis/import_legacy.py` merges the Phase A RSS database (`data/news.db`) into the new one:
legacy rows never overwrite a meta publish time; they only fill empty fields and can lower
`first_seen_at` (a real observation time). This lets the Phase A human labels be reused.

All tables are defined in [`analysis/db.py`](../../analysis/db.py) and documented in
[DATA_CONTRACT.md](../DATA_CONTRACT.md). The database path is `data/news_v2.db` (override with `NEWS_DB`).

## Politeness

- robots.txt is read with our User-Agent before any request; disallowed URLs are marked `blocked`.
- One worker thread per domain; requests to the same domain are strictly sequential with
  `max(delay_seconds, robots Crawl-delay)` between them (default 1.5 s).
- Generic research User-Agent, no personal contact data (D2).
- **VOV** sets `Crawl-delay: 20`. We respect it and collect only 5 core sections
  (chinh-tri, xa-hoi, kinh-te, the-gioi, phap-luat), in a separate long-running process (D6).
- **Dân Trí** started returning connect timeouts after ~2k articles (throttling). We stopped, reset the
  errors and resumed with a 5 s delay — slower, never harder (D8).
- `fetch` is resumable: only `pending` rows with `attempts < max_attempts` are processed and every row is
  committed immediately, so the crawl can be stopped and restarted at any time.

## Usage

```bash
python analysis/backfill_sitemap.py discover                      # all outlets
python analysis/backfill_sitemap.py fetch --outlets vov           # one outlet
python analysis/backfill_sitemap.py fetch --config data/outlets_dantri_slow.yaml --outlets dantri
python analysis/backfill_sitemap.py stats
python analysis/import_legacy.py data/news.db                     # merge Phase A data
pytest tests/test_backfill.py                                     # 66 offline tests
```

## Final status (2026-12-11 20:00)

| outlet | ok | empty | skipped | error | total URLs |
|---|---:|---:|---:|---:|---:|
| thanhnien | 7,766 | 207 | 860 | 0 | 8,833 |
| tuoitre | 7,681 | 24 | 757 | 0 | 8,462 |
| dantri | 7,138 | 354 | 783 | 0 | 8,275 |
| vietnamnet | 6,014 | 1 | 776 | 0 | 6,791 |
| vnexpress | 5,404 | 51 | 338 | 0 | 5,793 |
| vietnamplus | 5,279 | 293 | 636 | 0 | 6,208 |
| znews | 4,339 | 14 | 287 | 0 | 4,640 |
| vtv | 4,017 | 7 | 427 | 1 | 4,452 |
| vov | 3,870 | 15 | 0 | 2 | 3,887 |
| **total** | **51,508** | 966 | 4,864 | 3 | **57,341** |

- All 9 outlets are complete; nothing is pending. Only 3 URLs failed after 3 attempts.
- Dân Trí and VOV finished last: Dân Trí was slowed to a 5 s delay after throttling (D8), and VOV runs at its
  robots.txt delay of 20 s (D6, ~175 articles per hour).
- Publish time comes from page meta tags for 100% of `ok` rows. `empty` = page without a usable article body
  (live blogs, photo or video pages that the URL filter did not catch).
- `skipped` = publish time outside the period (sitemaps also list older articles that were updated).
  VOV has none: every VOV URL kept by the sitemap filter had a publish time inside the period.
- Incidents: the Mac went to sleep twice on battery power (network calls failed, the crawl resumed after
  waking), and one VOV worker stopped on a database lock held by the analysis pipeline. Fetch workers now
  retry locked writes; `fetch` is resumable, so nothing was lost.

## Known limitations

- Sections differ per outlet (VOV is restricted to 5 sections), so per-outlet counts are not directly comparable.
- Governing bodies were checked on the outlets' own pages on 2026-12-11 (D12); they can change with further press restructuring.
