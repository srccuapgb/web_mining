# Step 2 — Text processing: credits, duplicates, candidate pairs, stories

Goal: turn ~51k raw articles into (a) explicit source credits, (b) candidate article pairs with
text-reuse features, and (c) *stories* — groups of articles about the same event across outlets.
Steps 3–4 build everything on these three tables.

```
articles ──► extract_credits.py ──► credits
         ──► clean_dedup.py     ──► articles.is_dup / dup_of
         ──► make_pairs_v2.py   ──► pairs (+ features, pair_features.py)  ──► stories
```

All shared text helpers (normalisation, word tokens, 5-word shingles, sentence hashes, numbers,
quotes, boilerplate removal) live in [`analysis/textutils.py`](../../analysis/textutils.py).

## 2.1 Credit extraction — `extract_credits.py`

Finds explicit attributions such as "Theo TTXVN", "(Theo Reuters)", "Hà Nội (TTXVN) –",
"Kyodo đưa tin", "(TTXVN/Vietnam+)" and resolves them with [`config/credit_aliases.yaml`](../../config/credit_aliases.yaml).

- A name counts as a credit only if it is a known alias, follows a media word ("báo", "hãng tin",
  "kênh", …) or looks like a foreign media title. This rejects "theo quy định", "Theo Thủ tướng",
  "Theo UBND TP.HCM", ….
- Self-credits ("(Dân trí) –") are skipped. Photo credits ("Ảnh: TTXVN") are stored separately
  (`target_kind='photo'`) because they are not evidence of text reuse.
- The end-of-article `tail` collected in Step 1 is scanned too — that is where most wire credits are.
- Each credit becomes a possible origin node `EXT:<id>` in the propagation trees (Step 4).

Result: 19,946 credits in 13,493 articles. Top text credits: TTXVN 4,705 · Reuters 1,308 · AFP 624 ·
AP 404 · Tiền Phong 380 · CNN 300. **Domestic outlets almost never credit each other (93 outlet credits)**,
so copy edges between outlets must come from text evidence, not from credits.

## 2.2 Same-outlet duplicates — `clean_dedup.py`

MinHash LSH (128 permutations, 5-word shingles on boilerplate-cleaned bodies), verified on exact
shingle sets: Jaccard ≥ 0.9 within the same outlet and 7 days → later copies get `is_dup=1`.
Cross-outlet near-identical pairs are only reported — they are the signal we study.

Result: 405 same-outlet duplicates (most at VietNamNet: the same story under two sections); 617 cross-outlet
near-identical pairs (VietnamPlus → VTV 197, VietnamPlus → Dân Trí 84).

## 2.3 Candidate pairs and features — `make_pairs_v2.py`, `pair_features.py`

A pair (A, B) has A published before B, different outlets, |Δt| ≤ 72 h, and either
- TF-IDF cosine ≥ 0.35 (hashed uni+bigram TF-IDF; time-sorted chunked sparse product, each chunk
  only against its 72-hour window), or
- a MinHash-LSH hit verified on exact shingles (catches a short article contained in a long one).

Features per pair:

| feature | meaning |
|---|---|
| `cosine` | TF-IDF cosine |
| `jaccard` | 5-shingle Jaccard |
| `cont_dst_in_src` | share of B's shingles found in A (B reused A's text) |
| `cont_src_in_dst` | share of A's shingles found in B (direction check) |
| `shared_sents` | identical normalised sentences with ≥ 8 words |
| `title_sim` | char 3–5-gram title cosine |
| `num_overlap`, `quote_overlap` | shared numbers / quotes |
| `credit_match` | B credits A's outlet |
| `common_credit` | A and B credit the same external source |
| `delay_hours` | t(B) − t(A) |

Pairs are **upserted** on (src_url, dst_url), so `pair_id` stays stable and labels survive reruns
([DATA_CONTRACT.md](../DATA_CONTRACT.md), stability rule).

## 2.4 Stories

Stories are connected components of the pair graph using edges with cosine ≥ 0.45 or containment ≥ 0.15,
keeping components with ≥ 2 outlets. Digest/round-up articles ("Tin tức thế giới 9-12", "Bản tin", …)
are not used as story edges because they chain unrelated events. Components above `--max-story`
are split by raising both thresholds step by step.

Story ids are **not** stable across reruns (components change when data is added). Labels on stories
are therefore remapped by article overlap after each rerun — see Step 3 and [DECISIONS.md](../DECISIONS.md) D11.

Result (final crawl, 51,103 articles): 40,566 pairs, 7,101 with containment ≥ 0.5; 4,351 multi-outlet stories
covering 16,042 articles (largest 47 articles; 360 digest articles excluded from story edges).

## Usage

```bash
python analysis/extract_credits.py --db data/news_v2.db
python analysis/clean_dedup.py     --db data/news_v2.db
python analysis/make_pairs_v2.py   --db data/news_v2.db --min-cos 0.35 --tau-story 0.45 --cont-story 0.15 --max-hours 72
pytest tests/test_text.py          # 55 tests; fixture tests are skipped if data/fixtures/ is absent
```

## Known limitations

- The largest stories (40+ articles) still chain related events (e.g. consecutive National Assembly
  sessions); thresholds are a trade-off between recall and purity.
- Credits resolve only names in the alias file; unresolved media names are kept as `unknown`.
- Text features cannot see a source that is not in the corpus (e.g. a ministry press release):
  two outlets copying the same release look like one copying the other. Step 3 handles this with
  credit-aware EXT nodes and a "common source" label.
