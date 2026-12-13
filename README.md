# The Fingerprints of News

**Link analysis of copy and propagation networks in Vietnamese online media**

Capstone project for **IT4868E Web Mining** (semester 20261), Group 10.
Team: Pham Thi Ngoc Anh, Pham Gia Bao, Tran Mai Duong, Vu Thuy Linh.

We collect articles from nine Vietnamese news outlets, detect where text propagates from one article to another,
build one propagation tree per story, and apply link analysis (PageRank, HITS, prestige, community detection,
cascade analysis) to find original sources, hubs and propagation communities. We compare the graph-based answers
with the simple "who published first" baseline, including when publish times are noisy.

- Full project description: **[docs/OVERVIEW.md](docs/OVERVIEW.md)**
- Results: [docs/RESULTS.md](docs/RESULTS.md) · Final report: [report/Group10_Finalreport.pdf](report/Group10_Finalreport.pdf)
- Slides: [docs/presentation/Group10_Slide.pdf](docs/presentation/Group10_Slide.pdf)
- Work distribution: [docs/TEAM_PLAN.md](docs/TEAM_PLAN.md)
- Design decisions: [docs/DECISIONS.md](docs/DECISIONS.md) · Database schema: [docs/DATA_CONTRACT.md](docs/DATA_CONTRACT.md)

## Status

| Step | Content | Status |
|---|---|---|
| 0 | Phase A prototype (RSS crawler, 199 labelled pairs, outlet graph) | Done (progress report, 23 Nov) |
| 1 | Data collection: sitemap/listing backfill, 9 outlets, 4 weeks — [doc](docs/steps/01_data_collection.md) | Done: 51,508 articles, 9/9 outlets complete |
| 2 | Text processing: credits, dedup, candidate pairs, stories — [doc](docs/steps/02_text_processing.md) | Done (final crawl) |
| 3 | Annotation and edge model — [doc](docs/steps/03_annotation_edge_model.md) | Done; trained and scored out-of-fold on the gold set |
| 4 | Propagation trees, link analysis, cascades, noise experiment — [doc](docs/steps/04_graph_analysis.md) | Done; evaluated on synthetic data and gold stories |
| 5 | Dashboard and end-to-end pipeline — [doc](docs/steps/05_dashboard_pipeline.md) | Done |
| 6 | Results — [RESULTS.md](docs/RESULTS.md), [decisions](docs/DECISIONS.md), [progress log](docs/PROGRESS.md) | Done (final crawl, gold-set evaluation) |
| 7 | Gold labels — [guide](docs/LABELLING.md), [how they are counted (D13)](docs/DECISIONS.md), [model on gold labels (D14)](docs/DECISIONS.md) | Done |

## Phase A (progress report, 23 Nov 2026)

The first prototype (`crawler.py`, `analysis/make_pairs.py`, `analysis/evaluate_and_graph.py`) collected 2,632 articles
from 5 outlets through RSS. Out of 199 candidate cross-outlet pairs, annotators labelled 156 `same_event`, 24 `rewrite`,
17 `unrelated`, 2 `near` and 0 `verbatim`. Text overlap of 5-word shingles separated derived pairs well (AUC 0.97,
optimistic because annotators saw it), and the outlet graph had only 4 nodes. Phase B scales the data up, adds credit
extraction, per-story propagation trees and a proper evaluation.

## Data policy and ethics

- The crawler respects `robots.txt`, rate-limits requests and identifies itself as a non-commercial research crawler.
- Article texts belong to their publishers. **`data/` and `*.db` are in `.gitignore` and are not published.**
  Only code, labels as URLs ([labels/](labels/)) and derived statistics are shared.
- Results describe text propagation statistically; they must not be read as plagiarism accusations against any outlet.
