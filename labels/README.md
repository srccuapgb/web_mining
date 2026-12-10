# Labels (URLs only, no article text)

| file | content |
|---|---|
| `pair_labels.csv` | `src_url, dst_url, annotator, label, common_source` — one row per judgement; src is the earlier article |
| `story_origin_labels.csv` | `story_id, annotator, origin` — origin is an article URL, `EXT:<source>`, or empty (unclear) |
| `stories_snapshot.csv` | `story_id, url` — story membership when the story labels were made |

Annotators:
- `human:legacy`: 194 Phase A human labels. They are real human labels but **not blind** (the annotators saw overlap scores).
- `agent:llm-a1…a4` (pairs) and `agent:llm-s1, s2` (stories): **provisional** labels from LLM annotators following
  [docs/annotation_guideline.md](../docs/annotation_guideline.md). They are used only for development, not as gold.

Story ids change when `make_pairs_v2.py` is rerun. Use `stories_snapshot.csv` with
`analysis/remap_story_labels.py` to map story labels to the current stories (D11).
To rebuild the articles, recrawl the URLs with `analysis/backfill_sitemap.py`.
