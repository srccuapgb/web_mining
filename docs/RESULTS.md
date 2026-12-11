# Results (final crawl, 2026-12-11)

> **Status.** All 9 outlets are fully crawled for 2026-11-09 … 12-07. The **labels are still provisional**:
> LLM annotators and non-blind Phase A labels. Numbers that depend on labels (edge-model AUC, origin accuracy)
> will be recomputed once the blind human gold set exists ([LABELLING.md](LABELLING.md)). Corpus and
> network statistics below do not depend on those labels, except through `p_derived`.
> Article texts are not published; this page contains aggregate statistics only.

## Data

| | value |
|---|---|
| articles with text (2026-11-09 … 12-07) | 51,508; 51,103 after removing 405 same-outlet duplicates |
| per outlet | Thanh Niên 7,759 · Tuổi Trẻ 7,676 · Dân Trí 7,138 · VietNamNet 5,701 · VnExpress 5,404 · VietnamPlus 5,207 · Znews 4,337 · VTV 4,012 · VOV 3,869 |
| explicit source credits | 19,946 in 13,493 articles (TTXVN 4,705 · Reuters 1,308 · AFP 624 · AP 404 · Tiền Phong 380) |
| credits between crawled domestic outlets | 93 |
| cross-outlet near-identical pairs (Jaccard ≥ 0.9) | 617 (VietnamPlus → VTV 197, VietnamPlus → Dân Trí 84) |
| candidate pairs | 40,566 (7,101 with containment ≥ 0.5) |
| pairs with p_derived ≥ 0.5 | 14,807 (median p 0.15, 75th percentile 0.84) |
| multi-outlet stories | 4,351 (16,042 articles; largest 47 articles) |
| tree edges | 18,216: ROOT 9,966 · article → article 5,426 · EXT → article 2,824 |

## RQ1 — Text reuse vs independent coverage (edge model)

| model | labels | 5-fold CV AUC | baseline |
|---|---|---:|---|
| P(same story) | 200 LLM-annotator pairs | 0.918 | cosine alone 0.901 |
| P(text reuse) | 193 human:legacy pairs (25 derived) | 0.974 | containment alone 0.978 (optimistic, not blind) |

The training labels did not change since 10 Dec, so the models are the same. Details and the D9/D10
reasoning: [Step 3](steps/03_annotation_edge_model.md).

## Outlets — where does the text come from? (link analysis)

![core outlet network](figures/outlet_network_core.png)

| node | PageRank (originality) | HITS authority | HITS hub | first-share | Borda | credit rate as copier | Credit Deficit Index |
|---|---:|---:|---:|---:|---:|---:|---:|
| EXT:ttxvn | **0.058** | **0.74** | 0.00 | – | – | – | – |
| vietnamplus | 0.051 | 0.03 | **0.76** | 0.53 | 0.69 | 0.86 | 0.97 |
| dantri | 0.040 | 0.04 | 0.03 | 0.32 | 0.50 | 0.09 | 1.00 |
| tuoitre | 0.035 | 0.03 | 0.05 | 0.36 | 0.54 | 0.20 | 1.00 |
| thanhnien | 0.030 | 0.03 | 0.04 | 0.36 | 0.54 | 0.15 | 1.00 |
| vietnamnet | 0.030 | 0.03 | 0.03 | 0.29 | 0.49 | 0.18 | 0.98 |
| vov | 0.027 | 0.04 | 0.02 | 0.27 | 0.46 | 0.15 | 1.00 |
| vtv | 0.024 | 0.03 | 0.05 | 0.12 | 0.24 | 0.12 | 1.00 |
| znews | 0.023 | 0.01 | 0.02 | 0.20 | 0.40 | 0.67 | 1.00 |
| vnexpress | 0.018 | 0.01 | 0.01 | 0.34 | 0.54 | 0.30 | 1.00 |

Credit rate = share of an outlet's incoming tree edges where it credits the parent (mostly wire credits).
CDI = share of propagation edges *from* the outlet whose child does not credit it.

Findings:
- **The national wire (TTXVN) is the main origin**, and **VietnamPlus is the hub**. VietnamPlus republishes
  the wire (1,504 credited TTXVN → VietnamPlus edges), and its text then propagates to other outlets:
  VTV (429), VOV (265) and Dân Trí (188), none of them credited.
- **Text propagation between domestic outlets is almost never credited** (CDI ≥ 0.97 for every outlet).
  The largest flows among newspapers form a dense, two-way cluster: Dân Trí → VietNamNet 206,
  Tuổi Trẻ ⇄ Dân Trí 198/191, Dân Trí → Thanh Niên 157, Thanh Niên ⇄ Tuổi Trẻ 154/153. Part of this is
  probably shared uncredited wire or press-release text (see limitations), so we describe these flows
  as *text propagation*, not copying.
- With the complete crawl, **Dân Trí is the most "original" newspaper by PageRank (0.040) and authority**,
  even though it publishes first less often than Tuổi Trẻ, Thanh Niên or VnExpress.
- Znews → Tiền Phong (218 credited edges) is **content syndication**: Znews republishes Tiền Phong articles with
  the original byline and a "Xem bài gốc" link; the two have different governing bodies (D12).
- PageRank and "who publishes first" are related but not the same: Kendall τ(PageRank, first-share) = 0.56
  (p = 0.04), τ(PageRank, Borda) = 0.50 (p = 0.08), n = 9.

## RQ2 — Origin identification and timestamp noise

![noise experiment](figures/noise_experiment.png)

**Synthetic data with known truth** (150 stories, 20 repetitions): see [Step 4](steps/04_graph_analysis.md#45-validation-on-synthetic-data--synth_datapy).
Arborescence with time tolerance keeps Acc@1 at 0.81 under σ = 60 min. "First published" falls from 0.67 to 0.39.

**Real data** (n = 27 story-origin labels from LLM annotators, 20 noise repetitions, 95% bootstrap CI):

| method | Acc@1, σ = 0 | Acc@1, σ = 60 min | MRR, σ = 0 |
|---|---:|---:|---:|
| first published | 0.04 | 0.02 | 0.08 |
| first published + credits | 0.22 [0.07, 0.41] | 0.17 | 0.24 |
| PageRank (story graph) | 0.26 [0.11, 0.41] | 0.19 | 0.31 |
| HITS authority | 0.07 | 0.06 | 0.13 |
| **arborescence** | **0.41** [0.22, 0.59] | **0.35** | 0.41 |

The ranking of methods matches the synthetic results. Under σ = 60 min the arborescence keeps the largest
share of its accuracy (−15%, vs −22% for first + credits and −28% for PageRank). The confidence intervals still overlap,
so this is a direction, not a result. Almost all labelled origins are external sources, which "first
published" can never pick; the fair baseline is "first published + credits". Fewer than half of the
labelled origins can be reached in the graph at all, because uncredited official releases have no node.
Fitting the tree parameters on 13 labelled stories did not beat the defaults on the other 14 (0.21 vs 0.29),
so the defaults are used.

## RQ3 — Are there propagation communities?

| method | communities | modularity | NMI vs ownership type | ARI vs ownership type |
|---|---:|---:|---:|---:|
| Louvain | 2 | 0.090 | 0.65 | 0.39 |
| Kernighan–Lin (bisection) | 2 | 0.060 | 0.48 | 0.23 |
| Girvan–Newman (best level) | 5 | 0.035 | 0.73 | 0.29 |
| ownership type itself (reference) | 4 | 0.020 | 1 | 1 |

Ownership types (verified on 2026-12-11, D12): national state media {VietnamPlus/TTXVN, VTV, VOV}, Party/youth press
{Tuổi Trẻ, Thanh Niên}, ministry press {Dân Trí, VietNamNet, VnExpress}, association press {Znews}.

- Louvain finds **{VietnamPlus, VTV, VOV}**, which is exactly the national state media group, versus all newspapers.
- Among newspapers, **propagation does not follow ownership**: Louvain merges Party/youth, ministry and association
  papers into one community, and the ownership partition itself has almost no modularity (0.02). The dense two-way
  flows between Dân Trí, Tuổi Trẻ, Thanh Niên and VietNamNet cross ownership types.
- Modularity is low overall: apart from the VietnamPlus → broadcaster flows, propagation is spread over all pairs
  of newspapers. Kernighan–Lin is a forced balanced bisection, so its split is less informative.

## RQ4 — How do stories spread? (cascades)

![cascade size](figures/cascade_size_ccdf.png) ![time to k outlets](figures/time_to_k.png)

| origin | stories | mean size | mean cascade | mean depth | structural virality | share credited | median time to 3rd outlet |
|---|---:|---:|---:|---:|---:|---:|---:|
| outlet article | 3,278 | 3.4 | 2.0 | 0.7 | 1.19 | 0.20 | 3.9 h |
| external source | 1,073 | 4.7 | 3.1 | 1.8 | 1.46 | 0.69 | 3.1 h |
| all | 4,351 | 3.7 | 2.25 | 1.0 | 1.29 | 0.36 | 3.7 h |

- Stories that start from an external source (mostly TTXVN) are larger, deeper and more "viral"
  (less star-like) than stories started by an outlet. They also reach more outlets faster
  (5th outlet after 3.6 h vs 5.5 h).
- Median time from the first article to the 2nd / 3rd / 5th outlet: 2.6 h / 3.7 h / 4.8 h.
- Outlet "accelerator" (descriptive): after VietNamNet or VOV publish, the next two outlets arrive
  2.3× and 2.1× faster than usual at that position. Znews (1.05×) and VTV (0.92×) do not speed stories up.

## Limitations

1. **Unseen common sources.** Many high-overlap pairs probably both reuse a release, wire or speech
   that is not in the corpus. When it is not credited, the earliest outlet that reused it looks like the
   origin. Edges therefore mean *text propagation*, not copying (D9).
2. **Provisional labels.** The edge model and the origin evaluation use LLM-annotator labels plus
   non-blind Phase A labels. Blind human labels (≥ 300 pairs, 80 stories) are required for the final report.
3. **Coverage.** VOV is limited to 5 core sections (robots.txt crawl delay of 20 s); other outlets cover all
   text sections. Video, photo and long-form pages are excluded everywhere.
4. **Small n at outlet level** (9 outlets): rank correlations and community comparisons are descriptive.

## Reproduce

```bash
bash scripts/run_pipeline.sh                                  # all analysis steps → data/results/
python analysis/plot_core_network.py                          # docs/figures/outlet_network_core.png
streamlit run app/dashboard.py                                # interactive exploration
```
