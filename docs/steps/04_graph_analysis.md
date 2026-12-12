# Step 4 — Propagation trees, link analysis, cascades, noise experiment

Goal: for each story, reconstruct **who took the text from whom** (a propagation tree). Then
aggregate the trees into an outlet-level network and analyse it with the link-analysis and
social-network methods from the course.

```
pairs.p_derived + credits ──► build_trees.py ──► edges (one tree per story) + story_origins_pred.csv
                                                   │
                        link_analysis.py ◄─────────┤──► outlet_ranking, outlet_edges, communities
                        cascades.py      ◄─────────┤──► cascades, time-to-k, accelerator
                        noise_experiment.py ◄──────┘──► Acc@1 / MRR under publish-time noise
synth_data.py: synthetic database with known true trees, used to develop and test all of the above
```

## 4.1 Per-story propagation tree — `build_trees.py`

Nodes are the story's articles, a virtual `ROOT` ("no parent in the corpus"), and one `EXT:<id>`
node for every external source credited in the story (TTXVN, Reuters, …).

| edge | condition | score |
|---|---|---|
| article i → article j | t_i < t_j and (i, j) is a candidate pair | `a·logit(p_derived) + b·(C(j in i) − C(i in j)) + c·credit(j credits i) − d·log1p(Δt_h)` |
| EXT:x → j | j credits x | `c_ext` |
| ROOT → j | always | `θ` (j is an independent report or the origin) |

The tree is the **maximum spanning arborescence** rooted at ROOT (Edmonds / Chu–Liu). All article
edges point forward in time, so the candidate graph is a DAG. For a DAG, the optimum is "every node
takes its best incoming edge". We use this closed form, vectorised over all stories, and test it
against `networkx.maximum_spanning_arborescence`.

The **story origin** is the ROOT child with the largest subtree (ties go to the earliest). Other ROOT
children are independent reports. An optional time tolerance (`--tol`) lets an edge go slightly
"backwards" in time when the text evidence is strong. It makes the model robust to wrong timestamps.

Parameters (a, b, c, d, θ, c_ext) can be fitted on story-origin labels (`fit`). The fit on 21
gold stories was worse than the defaults on the other 22 (Acc@1 0.05 vs 0.14), so the defaults are used.

## 4.2 Outlet-level link analysis — `link_analysis.py`

Tree edges are aggregated into an outlet **flow graph** F (A → B = B derived text from A). It is then
reversed into a **citation graph** R (B → A = "B copies from A"), the same orientation as hyperlinks.

| measure | course topic | meaning here |
|---|---|---|
| PageRank on R | link analysis | originality: copied by many / by important copiers |
| HITS authority / hub | link analysis | authority = copied from; hub = republishes many sources |
| degree & proximity prestige, betweenness, closeness | social network analysis | prestige and brokerage of outlets |
| Girvan–Newman, Louvain, Kernighan–Lin | community detection | copy "clusters", compared with ownership (NMI/ARI) |
| first-share, Borda | baselines | "who publishes first" without text evidence |
| Credit Deficit Index | — | share of derived edges where the copier does not credit the source |

## 4.3 Cascades — `cascades.py`

For each story, the cascade is the origin's subtree. We compute size, depth, breadth,
**structural virality** (Goel et al. 2016, mean pairwise distance in the tree), time to the k-th
outlet, share of credited edges, and an outlet "accelerator" score (after outlet o publishes, do the
next outlets arrive faster than usual?).

## 4.4 Noise experiment — `noise_experiment.py`

Publish times on news sites are minute-resolution and sometimes wrong. We add Gaussian noise
N(0, σ), σ ∈ {0, 5, 15, 30, 60} minutes, to every publish time and re-derive everything that depends
on time. Then we compare origin identification (Acc@1, MRR, bootstrap 95% CI) for: first published,
first published + credits, Borda, PageRank, HITS, arborescence and arborescence with tolerance.

Hypothesis: methods that use content asymmetry and credits degrade more slowly than "first published".

## 4.5 Validation on synthetic data — `synth_data.py`

A generator with known true trees creates outlet roles (originators, a wire, copiers, an aggregator),
owner groups, partial copies with transitive similarity, credits and wrong timestamps.
On 150 synthetic stories (20 repetitions):

| method | Acc@1, σ = 0 | Acc@1, σ = 60 min |
|---|---:|---:|
| first published | 0.67 | 0.39 |
| first published + credits | 0.91 | 0.57 |
| PageRank (story graph) | 0.91 | 0.61 |
| HITS authority | 0.79 | 0.56 |
| arborescence | 0.89 | 0.62 |
| **arborescence + tolerance** | **0.93** | **0.81** |

Parent accuracy of the trees is 0.875. Louvain recovers the owner groups exactly (NMI = 1.0).
This confirms that the pipeline works when its assumptions hold. Results on real data are in
[RESULTS.md](../RESULTS.md).

## Usage

```bash
python analysis/build_trees.py run --db data/news_v2.db                  # default params
python analysis/build_trees.py fit --db data/news_v2.db --annotators "human:*" --out data/results/tree_params.json
python analysis/link_analysis.py   --db data/news_v2.db --out data/results
python analysis/cascades.py        --db data/news_v2.db --out data/results
python analysis/noise_experiment.py --db data/news_v2.db --annotators "human:*" --out data/results
python analysis/synth_data.py --db data/test_graph.db --stories 300 --seed 1   # synthetic test database
pytest tests/test_graph.py                                                     # 15 tests
```

## Known limitations

- An origin can only be found if it is in the graph. Uncredited official releases (ministries,
  police) have no node, so the earliest outlet that reused them is reported as the origin.
- The article-level graph is a forest of story trees, so community detection only makes sense at
  outlet level.
- No two crawled outlets share a governing body, so communities are compared with four ownership types (D12), not with governing bodies.
