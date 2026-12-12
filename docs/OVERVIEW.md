# Project overview — The Fingerprints of News

**Link analysis of copy and propagation networks in Vietnamese online media**
IT4868E Web Mining (semester 20261), Group 10 — capstone project, type *Method + System*.

## 1. Problem

Vietnamese online outlets publish thousands of articles a day, and a large share of them reuse text from other
sources: the national wire (TTXVN), government portals, press releases, foreign agencies, or other outlets.
Credits ("Theo TTXVN", "Nguồn: …") are inconsistent, and articles from different outlets often appear within minutes
of each other, so "who published first" is a weak and fragile answer to "where did this story come from".

We build a **text-propagation network** between articles and outlets and use **link analysis** to answer:

| # | Research question | Main technique |
|---|---|---|
| RQ1 | Can we tell text reuse from independent coverage of the same event? | Pair features (shingling, containment, shared sentences), LLM-assisted labels, logistic models |
| RQ2 | Do graph methods identify the origin of a story better than "published first", especially when timestamps are noisy? | Per-story maximum spanning arborescence, PageRank, HITS, Borda baseline, noise experiment |
| RQ3 | Which outlets form propagation communities, and do they follow ownership? | Girvan–Newman, Louvain, Kernighan–Lin, NMI/ARI |
| RQ4 | How far and how fast do stories propagate; do credited and uncredited stories differ? | Cascade size, depth, structural virality, time to k-th outlet |

## 2. Approach

```mermaid
flowchart LR
    A[1. Crawl<br/>sitemaps + listings<br/>9 outlets] --> B[2. Text processing<br/>credits, dedup,<br/>candidate pairs, stories]
    B --> C[3. Labels + edge model<br/>P(same story) x P(text reuse)]
    C --> D[4. Propagation trees<br/>max spanning arborescence<br/>per story]
    D --> E[5. Link analysis<br/>PageRank, HITS, prestige,<br/>communities, cascades]
    E --> F[6. Dashboard<br/>Streamlit]
    D --> G[Noise experiment<br/>robustness of origin finding]
```

Key ideas:

1. **Edges are text propagation, not accusations.** An edge A → B means that B's text propagated from A, directly or
   through a common source that B did not credit. Without the unseen source document these two cases cannot be told
   apart, so we model what we can observe and report the limitation.
2. **Edge probability = P(same story) × P(text reuse).** The first factor filters templates (weather bulletins, lottery
   results) and is learned from LLM-assisted labels; the second measures verbatim reuse (containment of 5-word shingles,
   shared sentences) and is calibrated on human labels.
3. **Credits become nodes.** "Theo TTXVN", "(Reuters)", "Nguồn: Bộ Công an" are extracted and turned into external
   source nodes (`EXT:ttxvn`, ...), so wire stories are attributed to the wire, not to the first outlet that ran them.
4. **One tree per story.** For every multi-outlet story we add a virtual `ROOT` and solve a maximum spanning
   arborescence (Chu–Liu/Edmonds) over candidate edges scored by edge probability, containment asymmetry, credits and
   time. The tree is the most likely "who took the text from whom" explanation; its root children are the origins.
5. **Link analysis on the aggregated graph.** Trees are aggregated into an outlet-level weighted graph. We compute
   PageRank originality, HITS hubs/authorities, degree and proximity prestige, betweenness, a credit-deficit index,
   and communities, and compare them with the "published first" and Borda baselines.
6. **Robustness experiment.** We add Gaussian noise (σ = 5–60 min) to publish times and measure how origin
   identification degrades for each method. Graph methods use content and credits, so they should degrade less.

## 3. Mapping to the course

| Course topic (slides) | Where it is used |
|---|---|
| L02 Information retrieval: preprocessing, TF-IDF, duplicate detection (shingles, Jaccard), meta-search rank aggregation (Borda) | Candidate pairs (TF-IDF cosine, MinHash-LSH), near-duplicate removal, Borda baseline (supporting tools only; IR is not the project topic) |
| L03-1 Link analysis: centrality, prestige, PageRank, HITS | Outlet ranking, origin finding inside stories |
| L03-2 Community detection (Kernighan–Lin, Girvan–Newman), node2vec | Propagation communities vs ownership groups |
| L03-3 Graph neural networks | Discussed as future work (graph too small for GCN to be meaningful) |
| L04 Opinion mining: in-context learning, chain-of-thought | LLM-judge prompts used to produce training labels |

## 4. Data

- 9 outlets: Tuổi Trẻ, Thanh Niên, Dân Trí, VietNamNet, Znews, VTV, VOV, VietnamPlus (TTXVN), VnExpress.
- Period: 2026-11-09 to 2026-12-07 (4 weeks), about 57,000 candidate URLs.
- Publish time from the article page meta tags (not the sitemap `lastmod`).
- Polite crawling: robots.txt respected (including VOV's 20 s crawl delay), one worker per site, ≥ 1.5 s between
  requests, a non-personal research User-Agent.
- Article texts belong to their publishers and are **not** published in this repository; only code, labels
  (as URL pairs) and derived statistics are.

## 5. Evaluation

| Component | Ground truth | Metrics |
|---|---|---|
| Edge model | LLM-assisted pair labels (200 pairs) + 194 earlier human labels for training; gold set of 300 pairs for testing | ROC-AUC, PR-AUC, F1 |
| Origin finding | Story-origin labels | Acc@1, MRR, robustness under timestamp noise |
| Communities | Ownership groups | NMI, ARI, modularity |
| Rankings | — | Kendall τ / Spearman between methods and baselines |

## 6. Steps and documentation

| Step | Content | Document |
|---|---|---|
| 1 | Data collection (sitemap/listing backfill, shared database) | [docs/steps/01_data_collection.md](steps/01_data_collection.md) |
| 2 | Text processing (credits, dedup, pairs, stories) | [docs/steps/02_text_processing.md](steps/02_text_processing.md) |
| 3 | Annotation and edge model | [docs/steps/03_annotation_edge_model.md](steps/03_annotation_edge_model.md) |
| 4 | Propagation trees and link analysis | [docs/steps/04_graph_analysis.md](steps/04_graph_analysis.md) |
| 5 | Dashboard and end-to-end pipeline | [docs/steps/05_dashboard_pipeline.md](steps/05_dashboard_pipeline.md) |
| 6 | Results | [docs/RESULTS.md](RESULTS.md) |

Design decisions are logged in [docs/DECISIONS.md](DECISIONS.md) and the database schema in
[docs/DATA_CONTRACT.md](DATA_CONTRACT.md).

## 7. Ethics

- Results are statistical descriptions of text propagation, not accusations of plagiarism against any outlet.
- The crawler respects robots.txt and rate limits; article texts are not redistributed.
- Labels produced with an LLM are marked as such, used only for training, and kept apart from the gold labels.
