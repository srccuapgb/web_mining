#!/usr/bin/env bash
# The Fingerprints of News — full analysis pipeline (Phase B), in order.
#
# Usage (from anywhere):   bash scripts/run_pipeline.sh
# Overrides:               NEWS_DB=... RESULTS_DIR=... TREE_PARAMS=... bash scripts/run_pipeline.sh
#
# Every step reads/writes the single SQLite database (docs/DATA_CONTRACT.md) and is re-runnable.
# Edges mean TEXT PROPAGATION (docs/DECISIONS.md D9-D10): "B's text propagated from A, directly or via an
# uncredited common source" — not an accusation of copying.
set -euo pipefail

cd "$(dirname "$0")/.."
PY=.venv/bin/python
DB="${NEWS_DB:-data/news_v2.db}"
OUT="${RESULTS_DIR:-data/results}"
# build_trees parameters. If this file does not exist, build_trees.py uses its DEFAULT_PARAMS — that is what
# produced the current results (the fit on the story-origin labels is written to tree_params_fit.json in step 6a and is NOT
# used unless you set TREE_PARAMS=data/results/tree_params_fit.json).
TREE_PARAMS="${TREE_PARAMS:-$OUT/tree_params.json}"
ORIGIN_ANNOTATORS="${ORIGIN_ANNOTATORS:-human:*}"        # blind human gold (2026-12-13); "agent:llm-s*" = old LLM labels

mkdir -p "$OUT"
step() { printf '\n=== [%s] %s\n' "$(date '+%H:%M:%S')" "$*"; }

# --- 0. Collection (slow, polite; run separately — not part of the analysis run) -------------------------------
# caffeinate -ims keeps the Mac awake on AC power (D8). VOV obeys robots Crawl-delay 20 s (D6); Dan Tri runs slower (D8).
# caffeinate -ims $PY analysis/backfill_sitemap.py discover --db "$DB"
# caffeinate -ims $PY analysis/backfill_sitemap.py fetch    --db "$DB"
# caffeinate -ims $PY analysis/backfill_sitemap.py fetch    --db "$DB" --outlets vov
# caffeinate -ims $PY analysis/backfill_sitemap.py fetch    --db "$DB" --outlets dantri --config data/outlets_dantri_slow.yaml
# $PY analysis/backfill_sitemap.py stats --db "$DB"

# --- 1. Source credits ("Theo TTXVN", "(TTXVN/Vietnam+)", ...) -> credits ----------------------------------------
step "1/9 extract_credits"
$PY analysis/extract_credits.py --db "$DB"
# optional: also add every external source of config/credit_aliases.yaml to `outlets` (INSERT OR IGNORE)
# $PY analysis/extract_credits.py --db "$DB" --register-external

# --- 2. Same-outlet near-duplicates (is_dup / dup_of); cross-outlet near-identical pairs are only reported -------
step "2/9 clean_dedup"
$PY analysis/clean_dedup.py --db "$DB" --csv data/cross_outlet_dups.csv

# --- 3. Candidate pairs + features + stories (pairs UPSERTed, pair_id stable; stories rewritten) -----------------
step "3/9 make_pairs_v2"
$PY analysis/make_pairs_v2.py --db "$DB"

# --- 4. Legacy human labels must be (re)attached after the final make_pairs_v2 run (DATA_CONTRACT) ---------------
step "4/9 import_legacy_labels"
$PY analysis/import_legacy_labels.py --db "$DB"

# NOTE (D11): story_id is NOT stable across make_pairs_v2 runs (`stories` is rewritten). Story-origin labels
# (story_origin table) are tied to data/gold_agent/stories_snapshot.csv; remap them to the new story ids
# (largest article overlap, Jaccard >= 0.5) before fitting trees.
step "4b/9 remap_story_labels (D11)"
$PY analysis/remap_story_labels.py --db "$DB" --snapshot data/gold_agent/stories_snapshot.csv

# --- 5. Edge probability: pairs.p_derived = P(same story) x P(text reuse) (D10) -> edge_model.json -------------
step "5/9 train_edge_model"
$PY analysis/train_edge_model.py --db "$DB" --out "$OUT/edge_model.json"

# --- 6. Propagation trees (maximum spanning arborescence per story) -> edges, story_origins_pred.csv -------------
step "6a/9 build_trees fit (on $ORIGIN_ANNOTATORS story-origin labels)"
$PY analysis/build_trees.py fit --db "$DB" --annotators "$ORIGIN_ANNOTATORS" --out "$OUT/tree_params_fit.json"
step "6b/9 build_trees run (params: $TREE_PARAMS; defaults if missing)"
$PY analysis/build_trees.py run --db "$DB" --params "$TREE_PARAMS" --out-dir "$OUT"

# --- 7. Link analysis: outlet flow graph, PageRank/HITS/prestige, communities, rank correlations ----------------
step "7/9 link_analysis"
$PY analysis/link_analysis.py --db "$DB" --out "$OUT"

# --- 8. Cascade statistics + outlet accelerator ------------------------------------------------------------------
step "8/9 cascades"
$PY analysis/cascades.py --db "$DB" --out "$OUT" --params "$TREE_PARAMS"

# --- 9. Robustness of origin identification to publish-time noise (n is small) ----------------------
step "9/9 noise_experiment"
$PY analysis/noise_experiment.py --db "$DB" --annotators "$ORIGIN_ANNOTATORS" --include-train \
    --params "$TREE_PARAMS" --tol-tau 3 --tol-g 2 --out "$OUT"     # tau, g fitted on synthetic data only

# --- 10. Held-out evaluation on the blind human gold set (needs data/gold/*.csv and imported human labels) --------
if [ -f data/gold/pairs_gold.csv ] && [ -f data/gold/stories_gold.csv ]; then
  step "10 gold_eval"
  $PY analysis/gold_eval.py --db "$DB" --out "$OUT/gold_eval.json"
fi

step "done — results in $OUT"
cat <<EOF

Launch the dashboard (reads the database read-only):
    NEWS_DB=$DB RESULTS_DIR=$OUT .venv/bin/streamlit run app/dashboard.py
then open http://localhost:8501  (headless: add --server.headless true --server.port 8502)
Tests:  .venv/bin/python -m pytest tests/test_dashboard.py -q
EOF
