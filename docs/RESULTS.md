# Results (preliminary, 2026-12-10)

> **Status.** These numbers come from the data collected so far: 7 of 9 outlets are complete; Dân Trí
> (~2.5k of 8.3k articles) and VOV (~0.8k of 3.9k) are still crawling. Labels are **provisional**
> (LLM annotators + non-blind Phase A labels). All numbers will be recomputed with
> `scripts/run_pipeline.sh` when the crawl finishes and blind human gold labels exist.
> Article texts are not published; this page contains aggregate statistics only.

## Data

| | value |
|---|---|
| articles (ok, 2026-11-09 … 12-07) | 43,878 (404 same-outlet duplicates removed) |
| explicit source credits | 18,670 in 12,578 articles (TTXVN 4,684 · Reuters 1,179 · AFP 608) |
| credits between domestic outlets | 77 |
| candidate pairs | 26,815 (5,185 with containment ≥ 0.5) |
| pairs with p_derived ≥ 0.5 | 10,155 |
| multi-outlet stories | 3,444 (12,136 articles) |
| tree edges | 13,940: ROOT 7,616 · article→article 3,902 · EXT→article 2,422 |

## RQ1 — Text reuse vs independent coverage (edge model)

| model | labels | 5-fold CV AUC | baseline |
|---|---|---:|---|
| P(same story) | 200 LLM-annotator pairs | 0.918 | cosine alone 0.903 |
| P(text reuse) | 193 human:legacy pairs (25 derived) | 0.974 | containment alone 0.978 (optimistic, not blind) |

10,155 of 26,815 pairs have p_derived ≥ 0.5. Details and the D9/D10 reasoning: [Step 3](steps/03_annotation_edge_model.md).

## Outlets — where does the text come from? (link analysis)

![core outlet network](figures/outlet_network_core.png)

| node | PageRank (originality) | HITS authority | HITS hub | first-share | credit rate as copier | Credit Deficit Index |
|---|---:|---:|---:|---:|---:|---:|
| EXT:ttxvn | **0.068** | **0.77** | 0.00 | – | – | – |
| vietnamplus | 0.061 | 0.03 | **0.79** | 0.55 | 0.86 | 0.96 |
| tuoitre | 0.037 | 0.03 | 0.05 | 0.38 | 0.20 | 1.00 |
| thanhnien | 0.033 | 0.03 | 0.04 | 0.37 | 0.16 | 1.00 |
| vietnamnet | 0.033 | 0.03 | 0.02 | 0.31 | 0.16 | 1.00 |
| vtv | 0.027 | 0.03 | 0.05 | 0.13 | 0.12 | 1.00 |
| znews | 0.026 | 0.01 | 0.02 | 0.20 | 0.68 | 1.00 |
| dantri\* | 0.024 | 0.02 | 0.01 | 0.32 | 0.08 | 1.00 |
| vov\* | 0.021 | 0.02 | 0.01 | 0.27 | 0.04 | 1.00 |
| vnexpress | 0.019 | 0.01 | 0.01 | 0.35 | 0.30 | 1.00 |

\* partially crawled. Credit rate = share of an outlet's incoming tree edges where it credits the parent
(mostly wire credits). CDI = share of edges *from* the outlet whose child does not credit it.

Findings:
- **The national wire (TTXVN) is the main origin**, and **VietnamPlus is the hub**. VietnamPlus republishes
  the wire (1,417 credited TTXVN → VietnamPlus edges), and its text then propagates to other outlets.
- **Text propagation between domestic outlets is almost never credited** (CDI ≈ 1.0 for every outlet).
  The largest flows are VietnamPlus → VTV (463), VietnamPlus → VOV (172), Thanh Niên ⇄ Tuổi Trẻ (168/167),
  VietNamNet → Tuổi Trẻ (152). Part of this is probably shared uncredited wire or press-release text
  (see limitations), so we describe these flows as *text propagation*, not copying.
- Znews credits Tiền Phong 201 times (EXT:tienphong → znews). This may reflect an ownership or content
  partnership; it still needs checking.
- The link-analysis rankings disagree with "who publishes first": Kendall τ(PageRank, first-share) = 0.39,
  τ(PageRank, Borda) = 0.28 (n = 9, not significant).

## RQ2 — Origin identification and timestamp noise

![noise experiment](figures/noise_experiment.png)

**Synthetic data with known truth** (150 stories, 20 repetitions): see [Step 4](steps/04_graph_analysis.md#45-validation-on-synthetic-data--synth_datapy).
Arborescence with time tolerance keeps Acc@1 at 0.81 under σ = 60 min. "First published" falls from 0.67 to 0.39.

**Real data** (n = 28 story-origin labels from LLM annotators; 95% bootstrap CI):

| method | Acc@1, σ = 0 | Acc@1, σ = 60 min | MRR, σ = 0 |
|---|---:|---:|---:|
| first published | 0.04 | 0.02 | 0.08 |
| first published + credits | 0.29 [0.14, 0.43] | 0.23 | 0.30 |
| PageRank (story graph) | 0.32 [0.14, 0.50] | 0.24 | 0.36 |
| HITS authority | 0.11 | 0.09 | 0.16 |
| **arborescence** | **0.43** [0.25, 0.61] | **0.38** | 0.43 |

The direction matches the synthetic results, but the confidence intervals overlap, so this is not
yet a result. Almost all labelled origins are external sources, which "first published" can never
pick. The fair baseline is therefore "first published + credits". Only 12 of the 28 labelled origins can
be reached in the graph at all: uncredited official releases have no node.

## RQ3 — Are there propagation communities?

| method | communities | modularity |
|---|---:|---:|
| Louvain | 2 | 0.11 |
| Kernighan–Lin | 2 | 0.09 |
| Girvan–Newman (best level) | 6 | 0.03 |

Louvain and Kernighan–Lin agree: **{VietnamPlus, VTV, VOV}**, the wire plus the state broadcasters,
versus **{Tuổi Trẻ, Thanh Niên, Dân Trí, VietNamNet, VnExpress, Znews}**, the newspapers.
We do not report NMI against ownership yet: every outlet currently has its own `owner_group` string,
so the comparison is meaningless until owner groups are harmonised by a person.

## RQ4 — How do stories spread? (cascades)

![cascade size](figures/cascade_size_ccdf.png) ![time to k outlets](figures/time_to_k.png)

| origin | stories | mean size | mean cascade | mean depth | structural virality | share credited | median time to 3rd outlet |
|---|---:|---:|---:|---:|---:|---:|---:|
| outlet article | 2,482 | 3.2 | 1.9 | 0.7 | 1.17 | 0.21 | 3.7 h |
| external source | 962 | 4.4 | 3.1 | 1.8 | 1.45 | 0.70 | 3.1 h |
| all | 3,444 | 3.5 | 2.2 | 1.0 | 1.29 | 0.39 | 3.5 h |

- Stories that start from an external source (mostly TTXVN) are larger, deeper and more "viral"
  (less star-like) than stories started by an outlet. They also reach more outlets faster.
- Median time from the first article to the 2nd / 3rd / 5th outlet: 2.6 h / 3.5 h / 5.1 h.
- Outlet "accelerator" (descriptive): after VietNamNet or VOV publish, the next two outlets arrive
  2.5× and 2.1× faster than usual at that position. Znews and Dân Trí are at or below 1×.

## Limitations

1. **Unseen common sources.** Many high-overlap pairs probably both reuse a release, wire or speech
   that is not in the corpus. When it is not credited, the earliest outlet that reused it looks like the
   origin. Edges therefore mean *text propagation*, not copying (D9).
2. **Provisional labels.** The edge model and the origin evaluation use LLM-annotator labels plus
   non-blind Phase A labels. Blind human labels (≥ 300 pairs, 80 stories) are required for the final report.
3. **Partial coverage** of Dân Trí and VOV (polite crawl rates); VOV is limited to 5 core sections.
4. **Small n at outlet level** (9 outlets): rank correlations and community comparisons are descriptive.

## Reproduce

```bash
bash scripts/run_pipeline.sh                                  # all analysis steps → data/results/
python analysis/plot_core_network.py                          # docs/figures/outlet_network_core.png
streamlit run app/dashboard.py                                # interactive exploration
```
