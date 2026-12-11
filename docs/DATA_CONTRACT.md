# Data contract (Phase B)

Every module reads and writes one SQLite database, `data/news_v2.db`, through `analysis/db.py`.
Do not create other tables without adding them here first.

## Conventions
- Times are ISO 8601 strings in **UTC**, e.g. `2026-11-22T03:15:00+00:00`.
- `outlet` / `outlet_id` is a short lowercase id from `config/outlets.yaml` (e.g. `tuoitre`, `vnexpress`).
- Node ids in graphs: an article is its `url`; an external source is `EXT:<id>` (e.g. `EXT:ttxvn`);
  the virtual root is `ROOT`.
- "src" is always the earlier article, "dst" the later one (by `published_at`).

## Tables

### articles
| column | type | meaning |
|---|---|---|
| url | TEXT PK | normalized URL (no query string or fragment) |
| outlet | TEXT | outlet id |
| section | TEXT | category slug if known (`thoi-su`, `the-gioi`, ...) |
| title | TEXT | |
| summary | TEXT | sapo/description if available |
| body | TEXT | main text (trafilatura), paragraphs separated by `\n` |
| lead | TEXT | first 2 paragraphs of body |
| tail | TEXT | last 2 paragraphs of `body`, then up to 2 short (≤120 chars) paragraphs that a recall-oriented trafilatura extraction finds right after the body's last paragraph, then up to 2 short byline/source elements (CSS class author/source/byline/...). May contain credit/byline text that is not in `body`; extract_credits.py scans these extra lines. |
| published_at | TEXT | publish time in UTC (best source available) |
| published_at_source | TEXT | `meta`, `rss`, `sitemap`, `first_seen` |
| sitemap_lastmod | TEXT | raw lastmod from sitemap, if any |
| first_seen_at | TEXT | when our crawler first saw the URL |
| fetched_at | TEXT | |
| fetch_status | TEXT | `pending`, `ok`, `empty`, `error`, `blocked`, `skipped` |
| attempts | INTEGER | |
| source | TEXT | `rss`, `sitemap`, `listing`, `legacy` |
| is_dup | INTEGER | 1 if near-duplicate of an earlier article of the same outlet |
| dup_of | TEXT | url of the kept article |

### outlets
`outlet_id` TEXT PK, `name`, `domain`, `owner_group`, `kind` (`outlet`, `wire`, `gov`, `foreign`, `other`).
Rows for external sources (TTXVN, Reuters, ...) use `kind != 'outlet'` and are referenced as `EXT:<outlet_id>`.

### credits
`url`, `raw` (matched text), `target_id` (outlet id or external id, NULL if unresolved),
`target_kind` (`outlet`, `external`, `unknown`, or `photo` for photo credits, which are ignored by credit features), `position` (`lead`, `tail`, `body`), `pattern` (pattern name).

### stories
`story_id` INTEGER, `url` TEXT. One row per article in a multi-outlet story.

### pairs
`pair_id` INTEGER PK, `src_url`, `dst_url`, `src_outlet`, `dst_outlet`, `delay_hours` REAL,
`cosine` REAL (TF-IDF), `jaccard` REAL (5-shingle), `cont_dst_in_src` REAL (share of dst shingles found in src = old `overlap5`),
`cont_src_in_dst` REAL, `shared_sents` INTEGER, `title_sim` REAL, `num_overlap` REAL, `quote_overlap` REAL,
`credit_match` INTEGER (dst credits src outlet), `common_credit` INTEGER (both credit the same external source),
`p_derived` REAL NULL, `story_id` INTEGER.

### labels (human or agent annotation)
`pair_id`, `annotator`, `label` (`verbatim`, `near`, `rewrite`, `same_event`, `unrelated`), `created_at`, `note`.
Annotators whose name starts with `agent:` are provisional (LLM) labels, not human gold.

### story_origin
`story_id`, `annotator`, `origin` (an article url, or `EXT:<id>`), `note`.

### llm_labels
`pair_id`, `model`, `label`, `direction_hint` (`src_to_dst`, `dst_to_src`, `common_source`, `unclear`), `evidence`, `raw_json`.

### edges (output of build_trees.py)
`story_id`, `src_node`, `dst_node`, `score` REAL, `edge_type` (`derived`, `external`, `root`), `credited` INTEGER, `p_derived` REAL.

## Schema additions (v2.1, added by `analysis/db.py` migrations)
- `pairs.origin` TEXT: `v2` for pairs made by make_pairs_v2.py, `legacy` for pairs inserted by the legacy-label import.
- `labels.common_source` INTEGER (1 if the annotator ticked "common source"; the tag `[common_source:<src>]` in `note` stays valid),
  `labels.src_url`, `labels.dst_url` (backup key).
- `story_origin.created_at` TEXT.

- `synth_truth(url, story_id, parent_node, mode, published_true)`: synthetic databases only (analysis/synth_data.py).
- `edges.p_derived` holds the probability actually used by build_trees.py, including its containment fallback.
- Predicted story origins: `data/results/story_origins_pred.csv` (file, not a table).

## Stability rule for pair_id (important)
`labels`, `llm_labels` and the gold CSVs reference `pair_id`. `make_pairs_v2.py` must UPSERT on
`UNIQUE(src_url, dst_url)` (update features, keep `pair_id`) and must never drop and recreate `pairs`.
Run `analysis/import_legacy_labels.py` after the final `make_pairs_v2.py` run.

## Derived positives
`derived` = label in (`verbatim`, `near`, `rewrite`).
