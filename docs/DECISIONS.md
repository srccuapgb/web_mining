# Decisions log (Phase B)

Design decisions of Phase B, with date and rationale. Later decisions refine earlier ones (e.g. D9 → D10).

## D1. Scope of data (2026-12-10)
- Outlets (9): tuoitre, thanhnien, dantri, vietnamnet, znews, vtv, vov, vietnamplus (TTXVN's outlet, acts as wire source),
  vnexpress (sitemaps redirect automated clients to the homepage, so it is collected from category listing pages).
- Left out: kenh14, 24h (entertainment-heavy; can be added later as a "tabloid" group), nld (its sitemap now lives
  under tuoitre.vn/nld and is stale since 2026-06-30, so it seems merged into Tuoi Tre), sggp (monthly sitemap capped at ~4,000).
- Period: 2026-11-09 to 2026-12-07 (4 weeks). It contains the old snapshot (21-22 Nov), so old human labels can be reused.
- All sections are kept; `section` is stored and filtering happens at analysis time. Video/media/podcast URLs are skipped.
- Publish time comes from the article page meta tags (`article:published_time`, `datePublished`, `PublishDate`).
  Sitemap `lastmod` is stored but never used as publish time (it is sometimes a later update time).

## D2. Politeness
- robots.txt is checked; one worker per domain; at least 1.5 s between requests to the same domain.
- The User-Agent is generic and identifies a student research crawler, without a personal e-mail.
  The team can add a contact address in `config/outlets.yaml` (`user_agent`).

## D3. Annotation
- Human gold labels cannot be produced tonight. LLM annotators label pairs as `agent:<name>` (provisional, LLM-made),
  following `docs/annotation_guideline.md`. These are clearly separated from human labels.
- The 199 old human labels (`data/to_label_overlap.csv`) are imported as annotator `human:legacy`.
  They were not blind (annotators saw overlap5), which is noted in the report.
- Before the final report, the team must blind-label at least 300 pairs and 80 story origins with `app/label_app.py`.

## D4. LLM judge
- No paid API is called without the user's approval. `analysis/llm_judge.py` supports an `export`/`import` mode:
  it writes prompts as JSONL batches that an LLM annotator labels, then imports the answers into `llm_labels`.
  An `anthropic` backend exists but runs only if `ANTHROPIC_API_KEY` is set by the user.

## D5. Shared code
- Single database `data/news_v2.db`, accessed through `analysis/db.py`; schema in `docs/DATA_CONTRACT.md`.
- Shared Python environment `.venv` (Python 3.11).
- Modules by stage:
  - data: `config/outlets.yaml`, `analysis/backfill_sitemap.py`, `analysis/import_legacy.py`
  - text: `analysis/textutils.py`, `analysis/extract_credits.py`, `config/credit_aliases.yaml`,
    `analysis/clean_dedup.py`, `analysis/pair_features.py`, `analysis/make_pairs_v2.py`
  - graph: `analysis/build_trees.py`, `analysis/link_analysis.py`, `analysis/cascades.py`, `analysis/noise_experiment.py`
  - eval: `docs/annotation_guideline.md`, `app/label_app.py`, `analysis/sample_gold.py`, `analysis/agreement.py`,
    `analysis/llm_judge.py`, `app/dashboard.py`
  - tests: one `tests/test_<stage>.py` per stage.

## D6. VOV and crawl execution (2026-12-10)
- VOV's robots.txt sets `Crawl-delay: 20`. We respect it and collect only 5 core sections
  (chinh-tri, xa-hoi, kinh-te, the-gioi, phap-luat), in a separate process (~26 h).
  Analysis starts with the other 8 outlets; VOV is added when its crawl finishes (pairs are upserted, so reruns are safe).
- The crawl runs under `caffeinate -i` so the Mac does not sleep.
- owner_group entries marked `# verify` still need a human check.

## D7. End-of-article credits (2026-12-10)
- trafilatura's precision mode drops end-of-article credits such as "(TTXVN/Vietnam+)". The crawler now stores them in
  `tail` (precision tail + short recall lines + byline/source elements); `extract_credits.py` also scans tail-only lines
  (fix in `extract()`). VietnamPlus "(TTXVN/Vietnam+)" → `ttxvn`; outlet self-bylines are skipped.
- VietnamPlus crediting TTXVN is kept as a credit to EXT:ttxvn: VietnamPlus is treated as an outlet that republishes the
  wire, so TTXVN-origin stories are attributed to the wire, not to VietnamPlus.

## D8. Dan Tri throttling (2026-12-10 14:15)
- From ~01:00 the Dan Tri fetch got continuous connect timeouts while all other outlets worked (no 4xx/5xx),
  which looks like throttling. Only ~2.1k of 8.3k Dan Tri articles succeeded. We stopped, reset its 1,040 error rows,
  and resumed with a 5 s delay (config copy `data/outlets_dantri_slow.yaml`) — slower, never harder.
- If Dan Tri keeps timing out, we stop it and report Dan Tri as partially covered instead of retrying aggressively.
- Analysis (Step 3) starts on the data already collected; all steps are re-runnable, so Dan Tri/VOV are added later.

## D9. Edge target = text reuse, not "copying" (2026-12-10 23:00)
Finding: 4 LLM annotators labelled 320 pairs (200 unique, 40 shared). In the highest containment bin (≥0.6 of B's
5-shingles found in A) they labelled 57/64 pairs `same_event + common_source`: the shared text looked like TTXVN wire,
ministry/police/weather releases or official speeches. Without the unseen source document, "B copied A" and
"both reused the same release" cannot be told apart, and the guideline says to choose the cautious label.
If edges required `derived`, the network would be almost empty and its edges would mostly reflect labelling caution.
Decision:
- The network models **text propagation**. Training target `reuse` = label in (verbatim, near, rewrite) OR
  (label = same_event AND common_source ticked). `pairs.p_derived` stores P(reuse) (column name kept for the contract).
- Credited external sources (TTXVN, Reuters, ...) still become EXT nodes in the trees. An uncredited edge A→B means
  "B's text propagated from A, directly or via an uncredited common source". Results are reported in those words.
- The share of reuse judged as common source by the LLM annotators (~89% in the top bin) is reported as a finding and limitation.
- VietnamPlus is TTXVN's outlet: text propagated from VietnamPlus is reported as wire propagation.
- LLM-annotator agreement is high (κ5 0.94–1.0) but inflated: all annotators are the same model. Human blind labels are still required.
- The 194 `human:legacy` labels (derived vs not, no common-source tag) are used as an external check of P(reuse) ranking.

## D10. Edge probability = P(same story) × P(text reuse) (2026-12-10 23:10)
The D9 target (derived OR common_source) was too broad: the LLM annotators also ticked common_source for pairs that only share
facts from the same official source, paraphrased (low containment). Trained on it, the model mostly learned
"same event" (15k of 26k pairs ≥ 0.5; on human:legacy `derived` it scored AUC 0.85 vs 0.976 for containment alone).
Now `pairs.p_derived` = P(same story | all features) × P(text reuse | containment, shared sentences):
- P(same story): logistic regression, LLM-annotator labels (label ≠ unrelated), 5-fold CV AUC 0.918 (cosine alone 0.903).
- P(text reuse): logistic regression on cont_dst_in_src + log(shared_sents), human:legacy `derived`, CV AUC 0.974
  (optimistic: legacy annotators saw overlap5).
- Result: 10,155 of 26,815 pairs have p ≥ 0.5. Script: analysis/train_edge_model.py.

## D11. Story ids are not stable across make_pairs_v2 runs (2026-12-10 23:20)
make_pairs_v2.py rewrites `stories` on every run, so a story_id can point to a different set of articles later.
Story-origin labels are therefore tied to a membership snapshot: `data/gold_agent/stories_snapshot.csv` (story_id, url)
taken when the prompts were exported. After any re-run, labels must be remapped to the new story with the largest
article overlap (Jaccard ≥ 0.5) before fitting build_trees — `analysis/remap_story_labels.py` (run by scripts/run_pipeline.sh). (One sampled story, 11251, had already vanished.)

## D12. Ownership groups for RQ3, and the Znews–Tiền Phong credits (2026-12-11)
Each outlet's governing body ("cơ quan chủ quản") was checked on the outlet's own footer on 2026-12-11
(Thanh Niên and VnExpress have no footer line; see the sources in `config/outlets.yaml`, field `governing_body`):

| outlet | governing body | owner_group (used for NMI/ARI) |
|---|---|---|
| vietnamplus | Thông tấn xã Việt Nam | national_state_media |
| vtv | Đài Truyền hình Việt Nam | national_state_media |
| vov | Đài Tiếng nói Việt Nam | national_state_media |
| tuoitre | Cơ quan Báo và Phát thanh, Truyền hình TP.HCM | party_youth_press |
| thanhnien | Trung ương Đoàn TNCS Hồ Chí Minh | party_youth_press |
| dantri | Bộ Nội vụ | ministry_press |
| vietnamnet | Bộ Dân tộc và Tôn giáo (not the Ministry of Science and Technology, as the first config said) | ministry_press |
| vnexpress | Bộ Khoa học và Công nghệ | ministry_press |
| znews | Hội Xuất bản Việt Nam | association_press |

No two crawled outlets share a governing body, so comparing communities with governing bodies would be trivial.
We compare with these four ownership types instead.

Znews → Tiền Phong (218 tree edges, 373 credits): Znews republishes Tiền Phong articles with the original byline
("Tên/Tiền Phong") and a "Xem bài gốc" link to tienphong.vn. This is credited content syndication, not common
ownership (Tiền Phong belongs to the Central Youth Union, Znews to the Vietnam Publishers Association). Znews
republishes VTC News the same way (EXT:vtc → znews).

**Re-check 2026-12-13.** No governing body and no owner_group changed.
- **VnExpress: confirmed.** Decision 4297/QĐ-BKHCN of 2026-10-31, Art. 1: Báo VnExpress is a public press unit "trực thuộc
  Bộ Khoa học và Công nghệ" ([text on luatvietnam.vn](https://luatvietnam.vn/co-cau-to-chuc/quyet-dinh-4297-qd-bkhcn-2026-quy-dinh-chuc-nang-nhiem-vu-quyen-han-va-co-cau-to-chuc-cua-bao-vnexpress-454241-d1.html)).
  Decree 225/2026/NĐ-CP of 2026-06-24, Art. 3(23), lists it too ([vov.vn, 2026-06-26](https://vov.vn/chinh-tri/quy-dinh-moi-ve-chuc-nang-nhiem-vu-co-cau-to-chuc-cua-bo-khoa-hoc-va-cong-nghe-post1310007.vov));
  it replaced Decree 55/2025/NĐ-CP, our first source, on 2026-07-01. VnExpress does print the line "Thuộc Bộ Khoa học và
  Công nghệ", but we saw it only on [its 25-year page](https://vnexpress.net/vnexpress-tron-25-tuoi-5006404.html) (2026-02-26), not on the homepage.
- **Thanh Niên: confirmed, but no licence text found.** The paper's own report of its 40th anniversary has the First Secretary
  of the Central Youth Union speaking "thay mặt lãnh đạo cơ quan chủ quản" ([thanhnien.vn, 2026-01-05](https://thanhnien.vn/bao-thanh-nien-ky-niem-40-nam-ngay-phat-hanh-so-dau-tien-185260105190857868.htm)).
  Decision 491/QĐ-MTTW-BTT lists Báo Thanh Niên among the units of the Central Youth Union agency
  ([tienphong.vn, 2026-11-13](https://tienphong.vn/quyet-dinh-thanh-lap-co-quan-trung-uong-doan-tncs-ho-chi-minh-post1894145.tpo); original decision text not found). The same
  thanhnien.vn report calls the paper the "cơ quan ngôn luận" (mouthpiece) of the Vietnam Youth Federation; that is not the governing body.
  Its [about page](https://thanhnien.vn/thong-tin-toa-soan.html) and footer give licence 110/GP-BTTTT (2020-03-24) but no governing body.
- **Other seven: footers opened on 2026-12-13, same bodies as in the table** (tuoitre.vn, dantri.com.vn, vietnamnet.vn, znews.vn,
  vtv.vn, vov.vn, vietnamplus.vn). Tuổi Trẻ's footer names its parent press agency without the words "cơ quan chủ quản"; that
  agency has been under the HCMC Party Committee (Thành ủy TP.HCM) since 2026-07-01 ([sggp.org.vn, 2026-06-12](https://www.sggp.org.vn/thanh-lap-co-quan-bao-va-phat-thanh-truyen-hinh-tphcm-post857147.html)),
  which fits party_youth_press.
- **Znews → Tiền Phong: confirmed on 3 of 3 articles opened** (znews.vn post1701583, post1701750, post1701590, all 2026-12-07): each has the
  "Tên/Tiền Phong" credit and a "Xem bài gốc" link to the article on tienphong.vn. The tienphong.vn footer gives
  "Cơ quan chủ quản: Trung ương Đoàn TNCS Hồ Chí Minh".

## D13. How the gold labels are counted (2026-12-13)
All four workbooks came back complete (150 pairs and 35 stories each). `analysis/label_sheet.py check` compares the shared
part (100 pairs, 20 stories) of every two files:

- The files of slots 1 and 4 agree on 100/100 pairs, 20/20 stories and 79/79 free-text notes. Other file pairs agree on
  76–86 pairs and share 0–11 notes. Independent annotators do not write the same notes, so the shared part of these two
  files counts as **one** vote. It is imported once, from slot 1. The slot-4 items (50 pairs, 15 stories) are all kept.
- These two files were also not saved by a spreadsheet program: the labels were inserted into the original file. The team
  states that its members chose the labels and decided on 2026-12-13 to keep the count of three votes.
- RESULTS.md also gives a check with slots 2 and 3 only.

Evaluation rules:
- Pairs, 5 labels: majority vote; a tie goes to the less "derived" label. The yes/no targets (derived, propagation, same story)
  are the majority of the yes/no answers, so a near / verbatim / same_event split counts as derived.
- Stories: an origin needs more than half of the votes. Stories whose majority is `unclear` are not scored for Acc@1.
- Different spellings of one source are merged with `config/origin_aliases.yaml` (e.g. "UBND tỉnh Cà Mau" = `ubnd-camau`).

## D14. Final edge model and evaluation (2026-12-13)
- P(same story) is now trained on the 300 gold pairs instead of the 200 LLM-labelled pairs; the LLM labels are no longer used by
  any step of the pipeline. P(text reuse) is unchanged (193 earlier pairs labelled by the group).
- Because the gold pairs are now training data, every reported score is out-of-fold, with pairs that share an article in the same fold.
- The whole pipeline was rerun. The outlet ranking, communities and cascade findings stay the same; numbers moved slightly.
- The noise experiment also reports the tree with time tolerance (τ, g fitted on synthetic data only) and a tree-free baseline
  that counts credits.
- Cascade depth and credited shares are compared between articles only: an external origin adds a level and a credited
  edge by construction.
