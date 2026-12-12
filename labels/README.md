# Labels (URLs only, no article text)

| file | content |
|---|---|
| `pair_labels.csv` | `src_url, dst_url, annotator, label, common_source` — one row per judgement; src is the earlier article |
| `story_origin_labels.csv` | `story_id, annotator, origin` — origin is an article URL, `EXT:<source>`, or empty (unclear) |
| `stories_snapshot.csv` | `story_id, url` — membership of every labelled or sampled story (current story ids) |
| `gold/pairs_gold.csv` | blind human gold sample: 300 pairs (100 for all annotators, 50 per slot), with strata and weights |
| `gold/stories_gold.csv` | blind human gold sample: 80 stories (20 for all annotators, 15 per slot) |

Annotators:
- `human:legacy`: 194 Phase A human labels. They are real human labels but **not blind** (the annotators saw overlap scores).
- `agent:llm-a1…a4` (pairs) and `agent:llm-s1, s2` (stories): labels from LLM annotators following
  [docs/annotation_guideline.md](../docs/annotation_guideline.md). They are used only for training, not as gold.
- `human:slot1…slot4`: the team's gold labels (13 Dec 2026). Slot 4 has no rows for the shared items, because that part of its
  file is identical to slot 1 (D13 in [docs/DECISIONS.md](../docs/DECISIONS.md)). `unclear` = no single origin.

The gold samples were labelled in Excel workbooks, see [docs/LABELLING.md](../docs/LABELLING.md).

Story ids change when `make_pairs_v2.py` is rerun. Use `stories_snapshot.csv` with
`analysis/remap_story_labels.py` to map story labels to the current stories (D11).
To rebuild the articles, recrawl the URLs with `analysis/backfill_sitemap.py`.
