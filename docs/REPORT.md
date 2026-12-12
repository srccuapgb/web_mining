# The Fingerprints of News: Link Analysis of Text-Propagation Networks in Vietnamese Online Media

IT4868E Web Mining, semester 20261 — Group 10 — final report (draft)

> Corpus and network numbers come from the complete crawl (2026-12-11); label-based numbers come from the gold set of
> 2026-12-13. ⟨confirm⟩ marks statements the team must confirm before submission. Full tables: [RESULTS.md](RESULTS.md).

## Abstract

Vietnamese online outlets reuse a lot of text from the national wire (TTXVN), official releases and each other,
but credits are inconsistent and articles appear within minutes of each other. "Who published first" is therefore
a weak answer to "where did this story come from". We crawl four weeks of nine major outlets (51k articles),
detect cross-outlet text reuse with shingling and containment features, and turn explicit credits into external
source nodes. For each multi-outlet story we reconstruct a propagation tree as a maximum spanning arborescence.
The trees are aggregated into an outlet-level citation graph and analysed with PageRank, HITS, prestige measures,
community detection and cascade statistics. On synthetic data with known trees, the arborescence with a time
tolerance keeps 0.81 origin accuracy under 60-minute timestamp noise, against 0.39 for "first published".
On a gold set of 300 pairs and 80 stories, only about 6% of candidate pairs are one outlet's text made from
another's, while about 54% share text, mostly through a common source; most identifiable story origins are official
or company releases outside the corpus. In the network, TTXVN is the main origin and VietnamPlus the main hub, and text propagation between domestic outlets
is almost never credited.

## 1. Introduction

A reader who sees the same story in five outlets within an hour cannot tell which outlet reported it and which ones
reused its text. The question matters for media plurality (how many independent sources are there?), for credit
(who did the reporting?) and for misinformation tracing (where did a wrong number enter?).

The task fits web mining well. Articles are web documents, text reuse acts like an implicit hyperlink ("B cites A"),
and the classic link-analysis tools — PageRank, HITS, prestige, community detection — measure exactly the properties
we care about: originality, aggregation, and clusters of outlets that share content.

Research questions:

| # | Question |
|---|---|
| RQ1 | Can text reuse be told apart from independent coverage of the same event? |
| RQ2 | Do graph methods identify the origin of a story better than "published first", especially with noisy timestamps? |
| RQ3 | Which outlets form propagation communities, and do they follow ownership? |
| RQ4 | How far and how fast do stories propagate; do credited and uncredited stories differ? |

Contributions: (1) a polite, reproducible 4-week crawl of 9 Vietnamese outlets with page-level publish times;
(2) a two-factor edge model, P(same story) × P(text reuse), motivated by an annotation finding; (3) credit-aware
per-story arborescences with external source nodes; (4) an outlet-level link analysis and cascade study;
(5) a timestamp-noise experiment on synthetic and real data; (6) an interactive dashboard.

## 2. Related work

- **Text reuse in news.** The METER corpus (Clough et al., 2002) studies how newspapers reuse wire copy and
  distinguishes verbatim, rewritten and independent text, which matches our label scheme. Shingling and
  resemblance/containment come from Broder (1997).
- **Information diffusion.** MemeTracker (Leskovec et al., 2009) follows quoted phrases across news sites.
  NetInf (Gomez-Rodriguez et al., 2010) infers diffusion networks from timestamps only. We instead use text
  asymmetry and credits, so we depend less on timestamps.
- **Link analysis and SNA.** PageRank (Page et al., 1999), HITS (Kleinberg, 1999), degree and proximity prestige
  (Liu, 2011), Girvan–Newman (2002), Louvain (Blondel et al., 2008), Kernighan–Lin (1970).
- **Tree reconstruction and cascades.** Optimum branchings (Chu & Liu, 1965; Edmonds, 1967); structural virality
  (Goel et al., 2016).

## 3. Data

| item | value |
|---|---|
| outlets | Tuổi Trẻ, Thanh Niên, Dân Trí, VietNamNet, Znews, VTV, VOV, VietnamPlus (TTXVN), VnExpress |
| period | 2026-11-09 → 2026-12-07 (Vietnam time) |
| discovery | sitemaps (8 outlets); VnExpress category listing pages |
| publish time | page meta tags (`article:published_time`, JSON-LD); sitemap `lastmod` not used |
| extraction | trafilatura; end-of-article tail kept for credits |
| size | 57,341 URLs; 51,508 articles with text (51,103 after removing same-outlet duplicates) |

Crawling respects robots.txt (VOV: 20 s crawl delay, 5 core sections), uses one sequential worker per site and a
non-personal research User-Agent. When Dân Trí started timing out we slowed down to 5 s instead of retrying harder.
Details: [Step 1](steps/01_data_collection.md).

## 4. Method

### 4.1 Candidate pairs and stories
Same-outlet near-duplicates are removed with MinHash LSH (Jaccard ≥ 0.9). Cross-outlet pairs within 72 h are
candidates if their TF-IDF cosine is ≥ 0.35 or a verified LSH hit links them. Each pair gets 11 features:
cosine, Jaccard, containment in both directions, shared long sentences, title similarity, number and quote overlap,
credit match, common credit and delay. Stories are connected components of strong pairs (cosine ≥ 0.45 or
containment ≥ 0.15) spanning ≥ 2 outlets. Details: [Step 2](steps/02_text_processing.md).

### 4.2 Credits as nodes
A rule-based extractor with an alias dictionary resolves credits such as "Theo TTXVN", "(Reuters)" or
"(TTXVN/Vietnam+)". It rejects non-media phrases ("theo quy định", "Theo Thủ tướng"). Each credited source
becomes a node `EXT:<id>` in the story graph.

### 4.3 Edge model
Annotation showed that in the highest-containment pairs, annotators mostly chose "same event, common source":
the shared text was a wire, a release or a speech that is not in the corpus. An edge therefore means **text
propagation**, not proven copying. A single classifier for this target learned "same event", so we split it into
two factors:

  p_derived = P(same story | features) · P(text reuse | containment, shared sentences)

Both factors are logistic regressions. The first is trained on 200 LLM-assisted labels, the second on 193 earlier
human labels. Details: [Step 3](steps/03_annotation_edge_model.md).

### 4.4 Propagation trees
For each story, the nodes are its articles, credited EXT sources and a virtual ROOT. Edges and scores:

- article i → article j (i earlier): s = a·logit(p) + b·(C(j⊂i) − C(i⊂j)) + c·credit(j→i) − d·log(1+Δt)
- EXT:x → j if j credits x: s = c_ext
- ROOT → j: s = θ

The tree is the maximum spanning arborescence rooted at ROOT. Because all edges point forward in time, the graph is
a DAG and the optimum is "every node takes its best parent". An optional tolerance τ admits slightly backward edges
when the containment asymmetry is strong. The origin is the root child with the largest subtree.

### 4.5 Link analysis and cascades
Tree edges are aggregated into an outlet flow graph and reversed into a citation graph (copier → source). On it we
compute PageRank (originality), HITS (authority = copied from, hub = republisher), degree and proximity prestige,
betweenness, closeness, and a Credit Deficit Index (share of outgoing propagation that is not credited).
Communities come from Girvan–Newman, Louvain and Kernighan–Lin. The baselines are first-share and Borda.
Cascade statistics are size, depth, breadth, structural virality and time to the k-th outlet.
Details: [Step 4](steps/04_graph_analysis.md).

## 5. Evaluation design

| component | ground truth | metrics |
|---|---|---|
| edge model | trained on LLM-assisted and Phase A labels; tested on the gold pairs never seen in training (279 of 300) | ROC-AUC with bootstrap 95% CI, precision, recall, F1 |
| origin finding | gold story origins (80 stories); synthetic truth | Acc@1, MRR, bootstrap 95% CI |
| robustness | Gaussian noise σ ∈ {0, 5, 15, 30, 60} min on publish times | Acc@1 vs σ |
| communities | ownership groups | NMI, ARI, modularity |
| rankings | — | Kendall τ, Spearman ρ |

**Gold set.** 300 pairs, stratified by containment and cosine, and 80 stories, stratified by size. No similarity score was
shown. 100 pairs and 20 stories were given to all four annotators, and each annotator also got 50 pairs and 15 stories
of their own. Majority vote decides; ties go to the less "derived" label. Two returned files were identical on the
shared part, including free-text notes, so they count as one vote there (D13). ⟨confirm⟩ How these two files were filled in,
and whether any AI tool was used for labelling.
Agreement between the three remaining votes is high for "same story" (Fleiss κ 0.82), moderate for the five labels (0.59)
and low for "derived" (0.30).

## 6. Results

See [RESULTS.md](RESULTS.md) for full tables and figures. Summary:

- **RQ1.** Partly. On the gold set the edge model separates text propagation from independent coverage with AUC 0.841
  (95% CI 0.79–0.88), precision 0.78 and recall 0.68 at p ≥ 0.5. This is no better than TF-IDF cosine alone (0.842), so
  the two-factor design pays off in interpretation, not in accuracy. It cannot tell *who* the text came from:
  only 6% of candidate pairs (14% of those with p ≥ 0.5) are derived from the other article, and annotators themselves
  agree poorly on that (κ 0.30). 14,807 of 40,566 candidate pairs have p ≥ 0.5.
- **RQ2.** Synthetic data: Acc@1 0.93 → 0.81 (arborescence + tolerance) vs 0.67 → 0.39 (first published) from
  σ = 0 to 60 min. Real data: 37 of 80 gold stories have no single origin, and for 34 of the other 43 the origin is an
  uncredited release outside the graph, so no method can exceed 0.21. The arborescence goes 0.16 → 0.17, PageRank
  0.16 → 0.13, first published + credits 0.14 → 0.12 and first published 0.02; the CIs overlap.
- **RQ3.** Two communities (Louvain, modularity 0.09): {VietnamPlus, VTV, VOV} vs newspapers. The first matches the
  national state media ownership type exactly (NMI 0.65, ARI 0.39 against four verified ownership types), but among
  newspapers propagation crosses ownership lines (the ownership partition has modularity 0.02).
- **RQ4.** Stories from external sources are larger (4.7 vs 3.4 articles), deeper (1.8 vs 0.7) and more credited
  (69% vs 20% of edges) than stories started by an outlet. The median time to the 3rd outlet is 3.7 h.
- **Outlets.** TTXVN has the highest PageRank and authority; VietnamPlus is the main hub (1,504 credited wire
  edges in, uncredited flows out to VTV 429 and VOV 265). Dân Trí is the most "original" newspaper by PageRank.
  Between domestic outlets, the Credit Deficit Index is ≥ 0.97 for all of them.

## 7. Discussion and limitations

1. **Unseen common sources.** When two outlets reuse an uncredited release, the earlier one looks like the
   origin. Only 9 of 43 gold origins can be reached in the graph, so coverage limits accuracy more than the algorithm
   does. The outlet flows in RQ3 therefore mix direct reuse with shared releases. Crawling government portals as
   extra nodes is the most useful next step.
2. **Labels.** Same-model LLM annotators agree almost perfectly (κ 0.94–1.0), which says little about correctness.
   The Phase A human labels were not blind. Both are used only for training. The gold set is small where it matters
   (24 derived pairs, 9 reachable origins), and two of its four files are not independent on the shared part; a check
   without the two affected files gives the same conclusions (RESULTS.md, "Sensitivity").
3. **Coverage.** VOV is limited to 5 sections (robots.txt crawl delay); video, photo and long-form pages are excluded.
4. **Small outlet graph.** With 9 outlets, rank correlations and community comparisons are descriptive.
5. **Graph neural networks** (course L03-3) are not used: the outlet graph is too small, and per-story trees
   have little feature signal beyond what the edge model already uses.

## 8. Ethics

Edges describe statistical text propagation, never plagiarism by a named outlet. The crawler follows robots.txt and
rate limits; article texts are not redistributed (only URLs, labels and aggregates). LLM-produced labels are marked
as such, used only for training, and kept apart from the gold labels. No personal data is collected.

## 9. Conclusion

On synthetic stories, text reuse, credits and a per-story arborescence give an origin estimate that is more robust
to timestamp noise than "first published"; the real gold set points the same way but is too small to prove it. They also turn a set of articles into a citation graph where classic link analysis is
meaningful. The main open problem is the unseen common source, which future work can address by adding official
portals as crawled nodes.

## Team contributions

_Draft from the Phase B task plan ([TEAM_PLAN.md](TEAM_PLAN.md)); the team must confirm it and add Phase A work._

| Member | Phase B contributions |
|---|---|
| Phạm Thị Ngọc Anh | project coordination, main database and pipeline runs, edge model and evaluation, gold-label import and agreement analysis; gold labels (slot 1) ⟨confirm⟩ |
| Trần Mai Dương | review of the crawl and ownership data (D12), data and text-processing sections; gold labels (slot 2) |
| Vũ Thuỳ Linh | report editing, propagation trees, link analysis and community sections; gold labels (slot 3) |
| Phạm Gia Bảo | slides and dashboard demo, cascade and noise-experiment sections; gold labels (slot 4) ⟨confirm⟩ |

## References

- Barbaresi, A. (2021). Trafilatura: A web scraping library and command-line tool for text discovery and extraction. *ACL-IJCNLP System Demonstrations*.
- Blondel, V. D., Guillaume, J.-L., Lambiotte, R., & Lefebvre, E. (2008). Fast unfolding of communities in large networks. *J. Stat. Mech.*, P10008.
- Broder, A. Z. (1997). On the resemblance and containment of documents. *Compression and Complexity of Sequences*.
- Chu, Y. J., & Liu, T. H. (1965). On the shortest arborescence of a directed graph. *Scientia Sinica*, 14.
- Clough, P., Gaizauskas, R., Piao, S. S. L., & Wilks, Y. (2002). METER: MEasuring TExt Reuse. *ACL*.
- Edmonds, J. (1967). Optimum branchings. *J. Res. Nat. Bur. Standards*, 71B.
- Girvan, M., & Newman, M. E. J. (2002). Community structure in social and biological networks. *PNAS*, 99(12).
- Goel, S., Anderson, A., Hofman, J., & Watts, D. J. (2016). The structural virality of online diffusion. *Management Science*, 62(1).
- Gomez-Rodriguez, M., Leskovec, J., & Krause, A. (2010). Inferring networks of diffusion and influence. *KDD*.
- Kernighan, B. W., & Lin, S. (1970). An efficient heuristic procedure for partitioning graphs. *Bell System Technical Journal*, 49(2).
- Kleinberg, J. M. (1999). Authoritative sources in a hyperlinked environment. *JACM*, 46(5).
- Leskovec, J., Backstrom, L., & Kleinberg, J. (2009). Meme-tracking and the dynamics of the news cycle. *KDD*.
- Liu, B. (2011). *Web Data Mining: Exploring Hyperlinks, Contents, and Usage Data* (2nd ed.). Springer.
- Page, L., Brin, S., Motwani, R., & Winograd, T. (1999). The PageRank citation ranking: Bringing order to the web. Stanford InfoLab technical report.
