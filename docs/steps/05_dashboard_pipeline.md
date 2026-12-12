# Step 5 — Dashboard and end-to-end pipeline

## 5.1 Pipeline — `scripts/run_pipeline.sh`

One script runs every analysis step in order on the single SQLite database. Each step can be rerun.
The slow crawl commands (Step 1) are listed at the top as comments and are run separately.

| # | step | output |
|---|---|---|
| 1 | `extract_credits.py` | `credits` |
| 2 | `clean_dedup.py` | `articles.is_dup`, `data/cross_outlet_dups.csv` |
| 3 | `make_pairs_v2.py` | `pairs` (upsert), `stories` |
| 4 | `import_legacy_labels.py` | Phase A human labels re-attached to pair ids |
| 4b | `remap_story_labels.py` | story-origin labels moved to new story ids (D11) |
| 5 | `train_edge_model.py` | `pairs.p_derived`, `edge_model.json` |
| 6 | `build_trees.py fit` / `run` | `edges`, `story_origins_pred.csv` |
| 7 | `link_analysis.py` | `outlet_ranking.csv`, `outlet_edges.csv`, `communities.csv`, `rank_correlations.csv`, `outlet_network.png` |
| 8 | `cascades.py` | `cascades.csv`, `cascades_summary.csv`, `outlet_accelerator.csv`, plots |
| 9 | `noise_experiment.py` | `noise_experiment.csv`, `noise_experiment.png` |
| 10 | `gold_eval.py` | `gold_eval.json` (agreement, held-out edge-model test, story-origin summary) |

```bash
bash scripts/run_pipeline.sh
# overrides
NEWS_DB=data/news_v2.db RESULTS_DIR=data/results TREE_PARAMS=data/results/tree_params.json \
ORIGIN_ANNOTATORS="human:*" bash scripts/run_pipeline.sh
```

`ORIGIN_ANNOTATORS` defaults to the gold story labels (`human:*`); `agent:llm-s*` selects the old LLM labels. If `TREE_PARAMS` does not exist, `build_trees.py` uses its
default parameters.

On the final data (51k articles, 40.6k pairs) the whole pipeline runs in about 7 minutes on a laptop.

## 5.2 Dashboard — `app/dashboard.py`

```bash
streamlit run app/dashboard.py
```

The dashboard opens the database **read-only**, together with the CSV/PNG/JSON files in `data/results/`.
The interface is in Vietnamese and has six pages:

| page | content |
|---|---|
| Tổng quan (overview) | articles per outlet, tree-edge counts, edge-model summary (D10) |
| Câu chuyện (stories) | pick a story: timeline, interactive propagation tree (pyvis) with ROOT/EXT nodes, predicted origin vs first published |
| So sánh cặp bài (pair viewer) | two articles side by side, shared sentences highlighted, all pair features and `p_derived` |
| Hồ sơ tòa soạn (outlet profile) | PageRank/HITS/prestige, credit rate, Credit Deficit Index, top sources and copiers |
| Mạng lưới (network) | outlet flow graph, communities, credited vs uncredited flows |
| Kết quả (results) | origin identification under noise, cascade statistics, rank correlations |

Edges are always described as **text propagation** ("B's text also appears in the earlier A"), never
as an accusation of copying (D9).

The labelling app (`app/label_app.py`, Step 3) is a separate Streamlit app.

## 5.3 Tests

```bash
pytest -q          # whole suite: 169 tests (backfill 66, text 55, eval 17, graph 15, dashboard 16)
```

The tests run offline. Text fixture tests are skipped when `data/fixtures/` is missing, because article
texts are not published.
