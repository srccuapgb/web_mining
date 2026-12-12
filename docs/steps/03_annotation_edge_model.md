# Step 3 — Annotation and the edge model

Goal: give every candidate pair a probability `p_derived` that the later article B **reused text**
from the earlier article A. This probability weights the edges of the propagation trees (Step 4).

## 3.1 Label scheme

Guideline (Vietnamese): [docs/annotation_guideline.md](../annotation_guideline.md).

**Pair labels** (A earlier, B later, different outlets):

| label | meaning |
|---|---|
| `verbatim` | most of B is copied word for word from A |
| `near` | copied with edits (≥ 3 long identical sentences) |
| `rewrite` | few identical sentences, but B follows A's structure and A-specific details |
| `same_event` | independent coverage of the same event |
| `unrelated` | different events |

`derived` = verbatim + near + rewrite. Each pair also has a direction hint and a
`common_source` flag (both seem to reuse the same release, wire or speech).

**Story-origin labels:** for each sampled story, the annotator picks the origin, either an article
or an external source (`EXT:ttxvn`, `EXT:reuters`, a ministry, …).

## 3.2 Tools

| script | purpose |
|---|---|
| `app/label_app.py` | Streamlit labelling app (pair mode + story mode). Blind: it hides scores. |
| `analysis/sample_gold.py` | stratified sample of pairs (by containment and cosine bin) and stories |
| `analysis/label_sheet.py` | Excel workbook per annotator, check for copied answers, conversion back to a database |
| `analysis/gold_eval.py` | agreement, held-out edge-model test and story-origin summary on the gold set |
| `analysis/agreement.py` | Cohen's / Fleiss' κ, confusion matrices, label resolution by annotator priority |
| `analysis/llm_judge.py` | export self-contained prompts → answers JSONL → import; `run` calls a paid API only if a key is set in the environment (not used, D4) |
| `analysis/import_legacy_labels.py` | imports the 199 Phase A human labels as `human:legacy` |
| `analysis/train_edge_model.py` | trains the edge model and writes `pairs.p_derived` |
| `analysis/remap_story_labels.py` | carries story-origin labels over to new story ids after a rerun (D11) |

## 3.3 Labels collected so far

| source | annotator | items | status |
|---|---|---|---|
| Phase A human labels | `human:legacy` | 194 pairs (5 of 199 unmatched; 193 have features) | real human labels, but not blind (annotators saw overlap scores) |
| LLM annotators | `agent:*` (4 annotators) | 320 judgements on 200 pairs (40 shared) | LLM-made, no longer used (D14) |
| LLM annotators | `agent:*` (2 annotators) | 27 story origins (28 before one story split) | LLM-made, replaced by the gold set |
| Gold set (team, 13 Dec) | `human:*` (4 files) | 300 pairs, 80 stories | training (out-of-fold scores) and evaluation; three votes on the shared part (D13) |

Agreement between LLM annotators is very high (κ 0.94–1.0). We read this as one model agreeing with
itself, not as evidence of label quality, so these labels are not used by the final model. Agreement between the three
votes of the gold set on 100 shared pairs: Fleiss κ 0.59 (5 labels), 0.82 (same story), 0.30 (derived).

## 3.4 What the labels taught us (D9 → D10)

- `derived` was rare (10/320). In the top containment bin (≥ 0.6 of B's shingles found in A), the
  annotators chose `same_event + common_source` for 57 of 64 pairs. The shared text looked like a
  TTXVN wire, a police or ministry release, or an official speech. Without the unseen source document,
  "B copied A" and "both reused the same release" look the same.
- So an edge should mean **text reuse in the corpus**, not proven copying (D9).
- A single classifier for "derived OR common_source" mostly learned "same event", because common_source
  was also ticked for paraphrased pairs. The target was therefore split into two parts (D10):

```
p_derived = P(same story | all features)  ×  P(text reuse | containment, shared sentences)
```

| part | model | training labels | grouped 5-fold CV AUC |
|---|---|---|---|
| P(same story) | logistic regression, 11 features | gold pairs (majority label ≠ unrelated), n = 300, 237 positive | 0.928 (cosine alone 0.937) |
| P(text reuse) | logistic regression on `cont_dst_in_src`, `log(1+shared_sents)` | earlier group labels (derived), n = 193, 25 positive | 0.976 (optimistic: the annotators saw overlap scores) |

Pairs that share an article stay in the same fold. The first version of P(same story) was trained on the 200 LLM-labelled
pairs; since D14 those labels are not used.

Out of fold, the product reaches AUC 0.849 for text propagation (cosine alone 0.838) and 0.907 for strict derivation
(containment alone 0.928). Full table: [RESULTS.md](../RESULTS.md).

The largest coefficients for P(same story) are TF-IDF cosine (+3.26), log delay (−0.99) and title similarity (+0.68). Across the
40,566 pairs, **15,431 have p_derived ≥ 0.5** (median 0.17; 75th percentile 0.92).

## 3.5 Story ids and label remapping (D11)

`make_pairs_v2.py` rebuilds stories on every run, so a story id can point to a different article set.
Story labels are tied to a membership snapshot taken at export time (`data/gold_agent/stories_snapshot.csv`).
After each rerun, `remap_story_labels.py` moves every label to the new story with the largest
article overlap (Jaccard ≥ 0.5). In practice: one of the 60 sampled stories had vanished before the first remap; adding the rest of Dân Trí
split two more below Jaccard 0.5 (one labelled story was lost, 27 remain); the final VOV rerun matched all 57.
`remap_story_labels.py` keeps `EXT:` and `unclear` labels and drops an article-URL label only if that article
is no longer in the matched story.

## Usage

```bash
python analysis/sample_gold.py --n 300 --n-stories 80            # sample for gold labelling
streamlit run app/label_app.py                                     # label (annotator name = human:<name>)
python analysis/agreement.py                                       # κ and confusion matrices
python analysis/train_edge_model.py                                # writes pairs.p_derived + data/results/edge_model.json
python analysis/remap_story_labels.py --dry-run                    # check before remapping
pytest tests/test_eval.py                                          # 17 tests
```

## Known limitations

- P(text reuse) is trained on labels made with the overlap score visible.
- The gold set has 29 derived pairs, and annotators agree poorly on "derived" (κ 0.30).
- Same-model LLM annotators are not independent, so their κ says little about label quality.
- An edge means "B reuses text also found in A". A shared source missing from the corpus is handled only
  when it is credited (EXT nodes in Step 4).
