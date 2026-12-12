# Results (final run, 2026-12-13)

> All 9 outlets are fully crawled for 2026-11-09 … 12-07. The models are trained and evaluated on pairs and stories labelled
> by the group; how the gold labels are counted is described in [DECISIONS.md](DECISIONS.md) D13 and D14.
> Article texts are not published; this page contains aggregate statistics only.

## Data

| | value |
|---|---|
| articles with text (2026-11-09 … 12-07) | 51,508; 51,103 after removing 405 same-outlet duplicates |
| per outlet, after deduplication | Thanh Niên 7,759 · Tuổi Trẻ 7,676 · Dân Trí 7,138 · VietNamNet 5,701 · VnExpress 5,404 · VietnamPlus 5,207 · Znews 4,337 · VTV 4,012 · VOV 3,869 |
| source mentions found by the extractor (text and photo credits) | 19,946 in 13,493 articles (TTXVN 4,705 · Reuters 1,308 · AFP 624 · AP 404 · Tiền Phong 380) |
| credits between crawled domestic outlets | 93 |
| cross-outlet near-identical pairs (Jaccard ≥ 0.9) | 617 (VietnamPlus → VTV 197, VietnamPlus → Dân Trí 84) |
| candidate pairs | 40,566 (7,101 with containment ≥ 0.5 in at least one direction) |
| pairs with p_derived ≥ 0.5 | 15,431 (median p 0.17, 75th percentile 0.92) |
| multi-outlet stories | 4,351 (16,042 articles; largest 47 articles) |
| tree edges | 18,216: ROOT 9,758 · article → article 5,717 · EXT → article 2,741 |

## Gold labels

300 candidate pairs and 80 stories, sampled by stratum ([LABELLING.md](LABELLING.md)). 100 pairs and 20 stories carry three
votes, the others one vote. Agreement between the three votes on the 100 shared pairs (Fleiss κ):

| question | κ |
|---|---:|
| same story or unrelated? | **0.82** |
| 5 labels | 0.59 |
| text propagation? (derived, or same event with a common source) | 0.50 |
| derived? (B made from A) | 0.30 |

Annotators agree on whether two articles tell the same story, but much less on whether B was *made from* A: without
the unseen release or wire, the two cases look alike.

## RQ1 — Text reuse vs independent coverage (edge model)

**What the gold labels say.** Weighted to the 40,373 candidate pairs the sample was drawn from; 95% CI from a bootstrap within strata:

| | all candidate pairs | pairs with p ≥ 0.5 |
|---|---:|---:|
| same story | 93% [86, 98] | > 99% |
| text propagation | 54% [45, 63] | 76% |
| derived (B made from A) | **8%** [6, 10] | 19% |

Most propagated text between outlets comes from a **common source**, not from one outlet reusing another. This supports
reading an edge as text propagation, not copying (D9).

**Edge model.** P(same story) is trained on the 300 gold pairs, P(text reuse) on 193 pairs labelled earlier by the group (these
annotators saw an overlap score, so that factor is optimistic). All scores below are out-of-fold: 5 folds, and pairs that share
an article stay in one fold. AUC, unweighted, with 95% bootstrap CI:

| target (positives of 300) | p_derived | containment | cosine | Jaccard |
|---|---:|---:|---:|---:|
| text propagation (150) | **0.849** [0.80, 0.89] | 0.814 [0.76, 0.86] | 0.838 [0.79, 0.88] | 0.828 [0.78, 0.87] |
| derived (29) | 0.907 [0.84, 0.96] | **0.928** [0.88, 0.97] | 0.850 [0.77, 0.92] | 0.890 [0.82, 0.95] |

- The factor P(same story) alone reaches AUC 0.928 on "same story" (cosine 0.937); the product does not (0.819), because
  it is low for same-story pairs without shared text.
- The model **matches the best single feature on these two targets but does not beat it**: the CIs overlap. Its benefit is one
  probability that works for both targets, while cosine is weaker on "derived" and containment on "propagation".
- For text propagation at p ≥ 0.5: precision 0.81, recall 0.73, F1 0.77. With the stratum weights: AUC 0.785, precision 0.76,
  recall 0.57, because pairs with little shared text are more common in the population than in the sample.
- p ≥ 0.5 must not be read as "copied": only 19% of such pairs are derived.

Reasoning for the two-factor model: [Step 3](steps/03_annotation_edge_model.md).

## Outlets — where does the text come from? (link analysis)

![core outlet network](figures/outlet_network_core.png)

| node | PageRank (originality) | HITS authority | HITS hub | first-share | Borda | credit rate | Credit Deficit Index |
|---|---:|---:|---:|---:|---:|---:|---:|
| EXT:ttxvn | 0.056 | 0.70 | 0.00 | – | – | – | – |
| vietnamplus | 0.052 | 0.03 | 0.74 | 0.53 | 0.69 | 0.82 | 0.965 |
| dantri | 0.041 | 0.05 | 0.03 | 0.32 | 0.50 | 0.09 | 1.000 |
| tuoitre | 0.036 | 0.03 | 0.05 | 0.36 | 0.54 | 0.19 | 0.999 |
| thanhnien | 0.032 | 0.03 | 0.04 | 0.36 | 0.53 | 0.13 | 0.997 |
| vietnamnet | 0.031 | 0.03 | 0.03 | 0.29 | 0.49 | 0.17 | 0.977 |
| vov | 0.028 | 0.05 | 0.02 | 0.27 | 0.46 | 0.15 | 0.998 |
| vtv | 0.024 | 0.03 | 0.05 | 0.12 | 0.24 | 0.11 | 0.997 |
| znews | 0.023 | 0.02 | 0.02 | 0.20 | 0.40 | 0.64 | 1.000 |
| vnexpress | 0.018 | 0.01 | 0.01 | 0.34 | 0.54 | 0.28 | 1.000 |

Credit rate = share of an outlet's incoming tree edges where it credits the parent (mostly wire credits).
CDI = share of propagation edges *from* the outlet whose child does not credit it.

Findings:
- **The national wire (TTXVN) is the main origin**, and **VietnamPlus is the hub**. VietnamPlus republishes
  the wire (1,459 credited TTXVN → VietnamPlus edges), and its text then propagates to other outlets:
  VTV (430), VOV (260) and Dân Trí (195), none of them credited.
- **Text propagation between domestic outlets is almost never credited** (CDI at least 0.96 for every outlet). An article that
  credits TTXVN is attached to the TTXVN node, so CDI describes the remaining edges, not all reuse of wire text.
- The largest flows among newspapers form a dense, two-way cluster: Dân Trí ⇄ Tuổi Trẻ 204/204, Dân Trí → VietNamNet 204,
  Thanh Niên ⇄ Tuổi Trẻ 168/163, Dân Trí ⇄ Thanh Niên 154/148. According to the gold labels, much of this is
  shared release or wire text, so we describe these flows as *text propagation*, not copying.
- **Dân Trí has the highest PageRank among the newspapers (0.041)**, even though it publishes first less often than
  Tuổi Trẻ, Thanh Niên or VnExpress.
- Tiền Phong → Znews (212 credited edges) is **content syndication**: Znews republishes Tiền Phong articles with
  the original byline and a "Xem bài gốc" link; the two have different governing bodies (D12).
- PageRank and "who publishes first" are related but not the same: Kendall τ(PageRank, first-share) = 0.56
  (p = 0.04), τ(PageRank, Borda) = 0.50 (p = 0.08), n = 9.

## RQ2 — Origin identification and timestamp noise

![noise experiment](figures/noise_experiment.png)

**Synthetic data with known truth** (150 stories, 20 repetitions; weights and tolerance fitted on 150 other synthetic stories),
Acc@1:

| method | σ = 0 | σ = 60 min |
|---|---:|---:|
| first published | 0.67 | 0.39 |
| first published + credits | 0.91 | 0.57 |
| most-credited source, else first published | 0.93 | 0.65 |
| PageRank (story graph) | 0.91 | 0.61 |
| arborescence | 0.89 | 0.62 |
| **arborescence + time tolerance** | **0.93** | **0.81** |

Without noise, counting credits is as good as the best tree. Only the tolerance makes the tree robust to noise; the plain tree
degrades like PageRank. Details: [Step 4](steps/04_graph_analysis.md).

**Gold story origins.** The 80 stories are sampled from the 1,979 stories with at least 3 outlets:

| majority label | stories | share, weighted |
|---|---:|---:|
| no single origin (`unclear`: independent reports, or several events in one cluster) | 37 | 45% |
| one origin that is not a node of the graph (a ministry, police, company or hospital release) | 34 | 49% |
| one origin that is a node (TTXVN 6, Al Jazeera 1, Chính phủ 1, one VietnamPlus article) | 9 | 6% |

The articles usually name the release, but the credit extractor only turns media sources into nodes. Only the 43 stories
with an origin can be scored, and no method can exceed **9/43 = 0.21**. Acc@1 (20 repetitions, 95% bootstrap CI):

| method | σ = 0 | σ = 60 min |
|---|---:|---:|
| first published | 0.02 [0.00, 0.07] | 0.02 |
| first published + credits | 0.14 [0.05, 0.26] | 0.12 |
| most-credited source, else first published | **0.19** [0.07, 0.30] | **0.18** |
| PageRank (story graph) | 0.16 [0.07, 0.28] | 0.13 |
| HITS authority | 0.02 [0.00, 0.07] | 0.03 |
| arborescence | 0.16 [0.07, 0.28] | 0.17 |
| **arborescence + time tolerance** (τ = 3 h, from synthetic data) | **0.19** [0.07, 0.30] | **0.18** |

- On real stories the tree finds 8 of the 9 reachable origins, but **so does counting credits**. The tree adds the
  propagation structure that the outlet network and the cascades need, not a better origin guess.
- All CIs overlap, and 9 reachable stories cannot separate the methods.
- On this sample accuracy is limited first by coverage: 34 of 43 origins are outside the graph.
- Fitting the tree parameters on 21 gold stories did not help on the other 22, so the default weights are kept.

## RQ3 — Are there propagation communities?

| method | communities | modularity | NMI vs ownership type | ARI vs ownership type |
|---|---:|---:|---:|---:|
| Louvain | 2 | 0.079 | 0.65 | 0.39 |
| Kernighan–Lin (bisection) | 2 | 0.055 | 0.48 | 0.23 |
| Girvan–Newman (best level) | 5 | 0.028 | 0.73 | 0.29 |
| ownership type itself (reference) | 4 | 0.015 | 1 | 1 |

Ownership types (verified on 2026-12-11, D12): national state media {VietnamPlus/TTXVN, VTV, VOV}, Party/youth press
{Tuổi Trẻ, Thanh Niên}, ministry press {Dân Trí, VietNamNet, VnExpress}, association press {Znews}.

- Louvain finds **{VietnamPlus, VTV, VOV}**, which is exactly the national state media group, versus all newspapers.
- Among newspapers, **propagation does not follow ownership**: Louvain merges Party/youth, ministry and association
  papers into one community, and the ownership partition itself has almost no modularity (0.015). The dense two-way
  flows between Dân Trí, Tuổi Trẻ, Thanh Niên and VietNamNet cross ownership types.
- Modularity is low overall: apart from the VietnamPlus → broadcaster flows, propagation is spread over all pairs
  of newspapers. Kernighan–Lin is a forced balanced bisection, so its split is less informative.

## RQ4 — How do stories spread? (cascades)

![cascade size](figures/cascade_size_ccdf.png) ![time to k outlets](figures/time_to_k.png)

| origin | stories | mean size | mean cascade | article-level depth | credited share of article → article edges | median time to 2nd / 3rd / 5th outlet |
|---|---:|---:|---:|---:|---:|---:|
| outlet article | 3,270 | 3.4 | 2.0 | 0.77 | 0.7% | 2.7 h / 3.9 h / 5.2 h |
| external source (TTXVN in 766) | 1,081 | 4.7 | 3.2 | 0.81 | 2.0% | 2.4 h / 3.1 h / 4.1 h |
| all | 4,351 | 3.7 | 2.3 | 0.78 | 1.2% | 2.6 h / 3.7 h / 4.8 h |

- Stories that start from an external source are larger and reach the next outlets sooner. They are **not deeper** once the
  source node itself is not counted as a level.
- Credits between outlets are rare in both groups. (Edges from a source node are credited by construction, so they are left out.)
- Outlet "accelerator" (descriptive, not causal): after VietNamNet or VOV publish, the next two outlets arrive
  2.3× and 2.1× sooner than at the same position in stories without them; for Znews (1.05×) and VTV (0.92×) there is
  little difference.

## Limitations

1. **Unseen common sources.** Many high-overlap pairs probably both reuse a release, wire or speech
   that is not in the corpus. When it is not credited, the earliest outlet that reused it looks like the
   origin. Edges therefore mean *text propagation*, not copying (D9).
2. **Labels.** The gold set has only 29 derived pairs and 9 reachable origins, κ for "derived" is low (0.30), and 200 pairs
   and 60 stories have a single vote. Using only slots 2 and 3 (200 pairs, 50 stories) leads to the same reading: 4%
   derived and 47% text propagation, model AUC 0.90 vs cosine 0.87, and 0.27 vs 0.23 for the tree with tolerance vs credit counting.
3. **Coverage.** VOV is limited to 5 core sections (robots.txt crawl delay of 20 s); other outlets cover all
   text sections. Video, photo and long-form pages are excluded everywhere.
4. **Small n at outlet level** (9 outlets): rank correlations and community comparisons are descriptive.

## Reproduce

```bash
bash scripts/run_pipeline.sh                                  # all analysis steps → data/results/
python analysis/plot_core_network.py                          # docs/figures/outlet_network_core.png
streamlit run app/dashboard.py                                # interactive exploration
```
