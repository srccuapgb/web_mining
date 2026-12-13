# Progress log (Phase B)

Chronological work log. Its step numbers are work sessions, not the documentation steps in `docs/steps/`.

## Step 1 — modules built and verified (2026-12-10, night)
| Stage | Deliverables | Verification |
|---|---|---|
| data | config/outlets.yaml, analysis/backfill_sitemap.py, analysis/import_legacy.py | 63 tests pass; live test 9/9 outlets, 100% meta publish time; VOV Crawl-delay 20 s confirmed in robots.txt |
| text | textutils, extract_credits (+config/credit_aliases.yaml), clean_dedup, pair_features, make_pairs_v2 | 55 tests pass; 70 real fixture articles; credits 35/35 correct on fixtures; pair_id upsert verified |
| graph | synth_data, build_trees, link_analysis, cascades, noise_experiment | 15 tests pass; synthetic: parent acc 0.875, origin Acc@1 0.93 (σ=0) / 0.81 (σ=60 min) vs first-published 0.67 / 0.39; NMI 1.0 |
| eval | annotation_guideline.md, app/label_app.py, sample_gold, agreement, llm_judge, import_legacy_labels | 17 tests pass; Streamlit health check ok |
Whole suite: 150 tests pass.

## Step 2 — full crawl (2026-12-10)
- discover: 57,341 URLs (9 outlets). VnExpress listing gaps only in niche sub-categories (car awards, football tables).
- fetch, 7 outlets done (ok): tuoitre 7,681 · thanhnien 7,766 · vietnamnet 6,014 · vietnamplus 5,279 · vnexpress 5,404 · vtv 4,017 · znews 4,339.
  ~10% skipped as out-of-period (correct), 100% meta publish time.
- dantri: throttled (connect timeouts) from ~01:00; resumed at 14:15 with 5 s delay (D8). vov: running at robots' 20 s delay (~3,900 URLs, ~20 h).

## Step 3 — credits, dedup, pairs, stories on current data (2026-12-10 14:30, re-run when dantri/vov finish)
- 43,377 ok articles. Credits: 15,054 (10,126 articles); top: TTXVN 4,684, Reuters 1,179, AFP 608. Domestic outlets
  almost never credit each other (<80 credits) → copy edges must come from text evidence.
- Dedup: 404 same-outlet duplicates (vietnamnet 313); 455 cross-outlet near-identical pairs (vietnamplus→vtv 197).
- Pairs: 26,476 (4,021 with containment ≥ 0.5); stories: 3,430 multi-outlet stories, 12,066 articles.
  Known issue: the largest stories (40+ articles) chain related events (e.g. National Assembly sessions) → tune τ later.
- Legacy human labels: 194/199 imported (`human:legacy`); 5 unmatched (article missing).
- Trial trees + link analysis with default params ran end to end (`data/results_prelim/`, provisional, no trained model).
  Fixed a crash in build_trees.load_labels when story_origin is empty.
  Signals to check: TTXVN→VietnamPlus→VTV chain (495 uncredited vietnamplus→vtv edges); znews credits Tiền Phong 193× (ownership link?).

## Step 4 — labelling (in progress)
- LLM-annotator label set: 200 pairs (40 overlap) + 60 stories in `data/gold_agent/` (NOT the human gold set).
- 4 LLM annotators label 80 pairs each (blind, guideline + LLM-judge prompt, bodies capped at 300 words).

### Step 4 results so far (2026-12-10 ~23:10)
- 4 LLM annotators labelled 320 judgements (200 pairs, 40 shared). κ5 0.94–1.0 (inflated: same model).
  Derived labels are rare (9/320); in the top containment bin 57/64 were judged `same_event + common_source` → D9, D10.
- Edge model (analysis/train_edge_model.py): P(same story) CV AUC 0.918; P(text reuse) CV AUC 0.974 (human:legacy);
  pairs.p_derived = product; 10,155 / 26,815 pairs ≥ 0.5.
- Story-origin labels: 2 LLM annotators labelling 60 stories (data/llm/stories_agent{1,2}.jsonl) for fitting build_trees.
- Crawl interruptions: the Mac slept on battery (pmset log, 22:59), cutting the network for the crawl and 3 annotators.
  Crawls restarted with `caffeinate -ims` (prevents sleep only on AC power) → **keep the Mac plugged in with the lid open.**

## Step 5 — preliminary results on 7 complete outlets + partial dantri/vov (2026-12-10 ~23:40)
Data: 43.4k ok articles; 26,815 pairs; 3,444 stories; 13,940 tree edges (root 7,616 · derived 3,902 · external 2,422).
Default tree params are used: the fit on 28 LLM-labelled stories (14 test) was no better than the defaults.

**Story-origin labels (2 LLM annotators, 60 stories):** 26 unclear (public events covered independently), 12 mixed stories,
34 with an origin, almost all external: TTXVN 15, other releases 12, government 3, police ministry 3, one article.
Only 12/28 usable labels are reachable in the graph: uncredited official releases have no EXT node → main limitation.

**Origin identification, Acc@1 (n=28, LLM-annotator labels; reachable maximum ≈ 0.43)**
| method | σ=0 | σ=60 min |
|---|---|---|
| first published | 0.04 | 0.02 |
| first published + credits | 0.29 | 0.23 |
| PageRank (story graph) | 0.32 | 0.24 |
| HITS authority | 0.11 | 0.09 |
| arborescence (ours) | **0.43** | **0.38** |

**Outlet level** (data/results/outlet_ranking.csv)
- PageRank originality: EXT:ttxvn 0.068 > vietnamplus 0.061 > tuoitre 0.037 > thanhnien ≈ vietnamnet 0.033 > vtv > znews > dantri > vov > vnexpress.
- HITS hub: vietnamplus 0.79 (republishes the wire); authority: EXT:ttxvn 0.77.
- Largest uncredited flows: vietnamplus→vtv 463, vietnamplus→vov 172, thanhnien↔tuoitre ~168 each way, vietnamnet→tuoitre 152.
- Credits: znews credits Tiền Phong 201× (ownership link? verify); dantri (0.08) and vov (0.04) have the lowest credit rates.
- Communities (Louvain, modularity 0.11): {vietnamplus, vtv, vov} = wire + state broadcasters vs {tuoitre, thanhnien,
  dantri, vietnamnet, vnexpress, znews} = newspapers. NMI vs owner_group is not meaningful yet: every outlet has its
  own owner_group string (e.g. vietnamnet and vnexpress are both under the Ministry of Science and Technology but are
  spelled differently) → a human must define shared owner groups in config/outlets.yaml.
- Cascades: stories with an external origin are larger (4.4 vs 3.2 articles) and deeper (3.1 vs 1.9) than
  stories started by an outlet; 70% of their edges are credited.
- Rankings disagree with the baseline: Kendall τ(PageRank, first_share) = 0.39, τ(PageRank, Borda) = 0.28.

Caveat on the origin table: almost all labelled origins are EXT nodes, which
"first published" can never pick (it is 1.0 on article-origin stories, 0 on EXT ones). The fair baseline is
"first published + credits": arborescence 0.43 vs 0.29 at σ=0, and 0.38 vs 0.23 at σ=60 min. With n=28 the
confidence intervals overlap; this is a direction, not a result, until human story labels exist.

## Step 6 — dashboard and pipeline script (2026-12-10 ~23:55)
- app/dashboard.py (+ app/dashboard_utils.py): 6 pages (overview, story explorer with pyvis tree, pair viewer with
  shared sentences highlighted, outlet profiles, network, results). Launch: `.venv/bin/streamlit run app/dashboard.py`.
- scripts/run_pipeline.sh runs every analysis step in order (crawl commands commented out).
- Whole test suite: 169 passed.

All numbers are provisional: dantri (2.3k/8.3k) and vov (0.8k/3.9k) are still crawling, and labels are LLM-made.

## Step 7 — documentation and commits (2026-12-10/11)
- Project overview (docs/OVERVIEW.md), one doc per stage (docs/steps/01–05) and docs/RESULTS.md; code committed stage by stage on branch `phase-b`.
- LLM annotator ids renamed to `agent:llm-*` (labels, story_origin, llm_labels); pipeline default `ORIGIN_ANNOTATORS=agent:llm-s*`.
- Still open: Dân Trí / VOV crawl → rerun `scripts/run_pipeline.sh`; blind human gold labels; harmonised owner groups.

## Step 8 — rerun with complete Dân Trí (2026-12-11 08:00–08:10)
- Dân Trí crawl finished: 7,138 ok, 354 empty, 783 skipped, 0 errors. VOV still crawling (~2.3k of 3.9k; ETA ~17:00).
- During the rerun the pipeline held the SQLite write lock > 60 s and crashed the VOV fetch worker ("database is locked").
  Fixed: fetch workers now retry locked writes (commit 7875467); VOV restarted and survived the next lock.
- Pipeline (all 9 steps, ~10 min): 49.6k non-duplicate ok articles; 38,777 pairs (14,318 with p_derived ≥ 0.5);
  4,232 stories (15,552 articles); 17,603 tree edges (root 9,626 · derived 5,279 · external 2,698).
- Story-label remap: 57/59 snapshot stories matched (median Jaccard 0.91); 1 label dropped → 27 labelled stories.
- Edge model unchanged (same training labels): P(same story) CV AUC 0.918, P(text reuse) 0.974.
- Main changes: Dân Trí moves to PageRank rank 3 (0.041) once complete; flows among dantri/tuoitre/vietnamnet/thanhnien
  are now among the largest uncredited ones. Kendall τ(PageRank, first-share) = 0.61. Origin Acc@1 (n=27):
  arborescence 0.41 → 0.36 (σ = 0 → 60 min) vs first+credit 0.22 → 0.16. Communities unchanged
  ({vietnamplus, vtv, vov} vs newspapers). Full doc refresh after the VOV crawl.

## Step 9 — final crawl and final rerun (2026-12-11 20:00)
- VOV finished at 19:58: 3,870 ok, 15 empty, 2 errors. All 9 outlets complete: 51,508 articles with text (57,341 URLs).
  The Mac slept on battery from ~17:00 to 19:54, which delayed the last ~25 VOV articles; nothing was lost.
- Final pipeline (7 min): 51,103 non-duplicate articles; 40,566 pairs (14,807 with p_derived ≥ 0.5); 4,351 stories;
  18,216 tree edges. Remap 57/57 stories. Results and docs (steps 1–3, RESULTS, REPORT, figures) updated.
- Fixed remap_story_labels.py dropping `unclear` story labels; added analysis/label_package.py and docs/LABELLING.md
  for the blind human gold set.

## Step 10 — gold labels and evaluation (2026-12-13)
- All four workbooks returned complete (150 pairs, 35 stories each). PR #1 was merged on 11 Dec.
- `label_sheet.py check`: the shared parts of slots 1 and 4 are identical, notes included → one vote (D13). Imported: 500 pair
  labels, 120 story labels.
- New: `analysis/gold_eval.py` (pipeline step 10), `config/origin_aliases.yaml`; `unclear` stories are no longer scored as errors;
  `ORIGIN_ANNOTATORS` defaults to `human:*`.
- Full rerun: pairs, edges, trees and the outlet network are unchanged (gold labels are only used for testing).
- Held-out edge model: AUC 0.841 for text propagation (cosine alone 0.842), 0.829 for strict derivation (containment 0.922), on 279 unseen pairs. About 6% of candidate
  pairs are derived. Origins: 37 of 80 stories unclear, 9 of the other 43 reachable; arborescence 0.16 → 0.17, PageRank 0.16 → 0.13.

## Step 11 — final edge model and rerun (2026-12-13, 01:08)
- P(same story) is trained on the gold pairs, scores are out-of-fold, full pipeline rerun (D14). 15,431 pairs with p ≥ 0.5;
  18,216 tree edges (root 9,758 · derived 5,717 · external 2,741).
- The final report (LaTeX) is in `report/`, the slides in `docs/presentation/`.
