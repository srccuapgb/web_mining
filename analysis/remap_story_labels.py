"""Remap story_origin labels after make_pairs_v2.py rewrote `stories` (decision D11 in docs/DECISIONS.md).

Each labelled story is matched to the new story with the largest article overlap, using the membership snapshot
taken when the labels were made. A match needs Jaccard >= --min-jaccard; labels of unmatched stories are dropped
(listed in the report). If the label is an article URL, the article must still be in the new story
(EXT:<id> and 'unclear' labels need no check).

    python analysis/remap_story_labels.py --db data/news_v2.db --snapshot data/gold_agent/stories_snapshot.csv
"""
import argparse
import os
import sys

import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
import db as dbm  # noqa: E402


def match_stories(snap, new, min_jaccard=0.5):
    """Map each story of `snap` (story_id, url) to the story of `new` (story_id, url) with the largest
    article overlap. Returns ({old_id: new_id or None}, report DataFrame)."""
    new_of_url = new.drop_duplicates("url").set_index("url").story_id
    new_members = new.groupby("story_id").url.apply(set)
    mapping, report = {}, []
    for sid, g in snap.groupby("story_id"):
        old = set(g.url)
        cand = new_of_url.reindex(list(old)).dropna().astype(int).value_counts()
        best, jac = None, 0.0
        for nsid in cand.index[:5]:
            members = new_members[nsid]
            j = len(old & members) / len(old | members)
            if j > jac:
                best, jac = int(nsid), j
        ok = best is not None and jac >= min_jaccard
        mapping[int(sid)] = best if ok else None
        report.append(dict(old_story=int(sid), new_story=best, jaccard=round(jac, 3), matched=ok))
    return mapping, pd.DataFrame(report, columns=["old_story", "new_story", "jaccard", "matched"])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=dbm.DB_PATH)
    ap.add_argument("--snapshot", default="data/gold_agent/stories_snapshot.csv")
    ap.add_argument("--min-jaccard", type=float, default=0.5)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    con = dbm.connect(a.db)
    snap = pd.read_csv(a.snapshot)
    new = pd.read_sql("SELECT story_id, url FROM stories", con)
    labels = pd.read_sql("SELECT rowid AS rid, story_id, annotator, origin FROM story_origin", con)
    new_members = new.groupby("story_id").url.apply(set)

    mapping, rep = match_stories(snap, new, a.min_jaccard)

    updates, drops = [], []
    for r in labels.itertuples():
        if int(r.story_id) not in mapping:
            continue                                   # label not from this snapshot: leave untouched
        nsid = mapping[int(r.story_id)]
        if nsid is None or (str(r.origin).startswith("http") and r.origin not in new_members.get(nsid, set())):
            drops.append(r.rid)
        elif nsid != r.story_id:
            updates.append((nsid, r.rid))
    print(f"snapshot stories {len(rep)}: matched {int(rep.matched.sum())}, "
          f"median Jaccard {rep.jaccard.median():.2f}; label updates {len(updates)}, label drops {len(drops)}")
    print(rep[~rep.matched].to_string(index=False) if (~rep.matched).any() else "all snapshot stories matched")
    if a.dry_run:
        return
    con.executemany("UPDATE story_origin SET story_id=? WHERE rowid=?", updates)
    con.executemany("DELETE FROM story_origin WHERE rowid=?", [(d,) for d in drops])
    # keep the snapshot in step with the new ids so the next re-run works the same way
    keep = {k: v for k, v in mapping.items() if v is not None}
    new_snap = new[new.story_id.isin(set(keep.values()))]
    con.commit()
    new_snap.to_csv(a.snapshot, index=False)
    rep.to_csv(os.path.splitext(a.snapshot)[0] + "_remap_report.csv", index=False)
    print(f"updated story_origin and rewrote snapshot ({new_snap.story_id.nunique()} stories)")


if __name__ == "__main__":
    main()
