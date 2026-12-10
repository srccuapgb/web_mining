"""Import the 199 old human labels (data/to_label_overlap.csv) as annotator 'human:legacy'.

    python analysis/import_legacy_labels.py [--csv data/to_label_overlap.csv] [--db ...] [--dry-run]
                                            [--no-insert-pairs]

Matching: (src_url, dst_url) is looked up in `pairs` in both directions after URL normalization
(no query/fragment; http/https, www and trailing-slash variants; duplicates resolved through
articles.dup_of). If the pair is missing but both articles exist in `articles`, it is inserted
into `pairs` with src = earlier article, the legacy cosine, and overlap5 as cont_dst_in_src
(or cont_src_in_dst if the legacy orientation is reversed), shared_sents, delay_hours.
Everything else is reported in <gold dir>/legacy_unmatched.csv.

Re-running is safe: existing 'human:legacy' labels for the matched pairs are replaced.
NOTE: these labels were NOT blind (annotators saw overlap5); agreement.py gives them tier 1.
"""
import argparse
import os
import sys
from datetime import datetime, timezone
from urllib.parse import urlsplit, urlunsplit

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from analysis.db import connect  # noqa: E402
from analysis.agreement import LABELS  # noqa: E402

ANNOTATOR = "human:legacy"


def norm_url(u):
    u = str(u).strip()
    p = urlsplit(u)
    return urlunsplit((p.scheme.lower() or "https", p.netloc.lower(), p.path, "", ""))


def url_variants(u):
    u = norm_url(u)
    p = urlsplit(u)
    hosts = {p.netloc, p.netloc[4:] if p.netloc.startswith("www.") else "www." + p.netloc}
    paths = {p.path, p.path.rstrip("/") or "/", p.path if p.path.endswith("/") else p.path + "/"}
    out = [u]
    for scheme in ("https", "http"):
        for h in sorted(hosts):
            for path in sorted(paths):
                v = urlunsplit((scheme, h, path, "", ""))
                if v not in out:
                    out.append(v)
    return out


class ArticleIndex:
    def __init__(self, db):
        rows = db.execute("SELECT url, outlet, published_at, is_dup, dup_of FROM articles").fetchall()
        self.info = {r[0]: {"outlet": r[1], "published_at": r[2], "is_dup": r[3], "dup_of": r[4]}
                     for r in rows}

    def resolve(self, url):
        for v in url_variants(url):
            if v in self.info:
                inf = self.info[v]
                if inf["is_dup"] and inf["dup_of"] in self.info:
                    return inf["dup_of"]
                return v
        return None


def _hours(a, b):
    try:
        ta = datetime.fromisoformat(a.replace("Z", "+00:00"))
        tb = datetime.fromisoformat(b.replace("Z", "+00:00"))
        return (tb - ta).total_seconds() / 3600
    except Exception:
        return None


def import_legacy(db, csv_path, insert_pairs=True, dry_run=False, annotator=ANNOTATOR):
    """Returns (summary dict, unmatched DataFrame)."""
    leg = pd.read_csv(csv_path)
    leg = leg[leg.label.isin(LABELS)]
    pair_index = {}
    for pid, s, d in db.execute("SELECT pair_id, src_url, dst_url FROM pairs"):
        pair_index[(s, d)] = pid
    arts = ArticleIndex(db)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    stats = {"rows": len(leg), "matched": 0, "matched_reversed": 0, "inserted_pairs": 0, "unmatched": 0}
    unmatched, to_label = [], []

    for r in leg.itertuples(index=False):
        s_raw, d_raw = r.src_url, r.dst_url
        s = arts.resolve(s_raw) or norm_url(s_raw)
        d = arts.resolve(d_raw) or norm_url(d_raw)
        pid = None
        for vs in [s] + url_variants(s_raw):
            for vd in [d] + url_variants(d_raw):
                if (vs, vd) in pair_index:
                    pid = pair_index[(vs, vd)]
                    stats["matched"] += 1
                    break
                if (vd, vs) in pair_index:
                    pid = pair_index[(vd, vs)]
                    stats["matched_reversed"] += 1
                    break
            if pid is not None:
                break
        if pid is None:
            sa, da = arts.resolve(s_raw), arts.resolve(d_raw)
            if insert_pairs and sa and da and sa != da:
                ia, ib = arts.info[sa], arts.info[da]
                reverse = bool(ia["published_at"] and ib["published_at"]
                               and ib["published_at"] < ia["published_at"])
                src, dst = (da, sa) if reverse else (sa, da)
                isrc, idst = (ib, ia) if reverse else (ia, ib)
                cont_ds = None if reverse else r.overlap5
                cont_sd = r.overlap5 if reverse else None
                delay = _hours(isrc["published_at"], idst["published_at"]) \
                    if isrc["published_at"] and idst["published_at"] else r.delay_hours
                if not dry_run:
                    cur = db.execute(
                        """INSERT OR IGNORE INTO pairs(src_url, dst_url, src_outlet, dst_outlet, delay_hours,
                               cosine, cont_dst_in_src, cont_src_in_dst, shared_sents)
                           VALUES (?,?,?,?,?,?,?,?,?)""",
                        (src, dst, isrc["outlet"], idst["outlet"], delay, float(r.cosine),
                         cont_ds, cont_sd, int(r.shared_sents)))
                    pid = cur.lastrowid if cur.rowcount else db.execute(
                        "SELECT pair_id FROM pairs WHERE src_url=? AND dst_url=?", (src, dst)).fetchone()[0]
                else:
                    pid = -1
                pair_index[(src, dst)] = pid
                stats["inserted_pairs"] += 1
            else:
                reason = ("both articles missing" if not sa and not da else
                          "src article missing" if not sa else
                          "dst article missing" if not da else "same article / insert disabled")
                unmatched.append({"src_url": s_raw, "dst_url": d_raw, "label": r.label, "reason": reason})
                stats["unmatched"] += 1
                continue
        note = f"legacy (not blind); label_old={getattr(r, 'label_old', '')}"
        to_label.append((pid, r.label, note))

    if not dry_run and to_label:
        ids = [(p,) for p, _, _ in to_label]
        db.executemany(f"DELETE FROM labels WHERE annotator='{annotator}' AND pair_id=?", ids)
        db.executemany("INSERT INTO labels(pair_id, annotator, label, created_at, note) VALUES (?,?,?,?,?)",
                       [(p, annotator, lab, now, note) for p, lab, note in to_label])
        db.commit()
    stats["labels_written"] = 0 if dry_run else len(to_label)
    return stats, pd.DataFrame(unmatched, columns=["src_url", "dst_url", "label", "reason"])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=None)
    ap.add_argument("--csv", default=os.path.join("data", "to_label_overlap.csv"))
    ap.add_argument("--unmatched-out", default=os.path.join("data", "gold", "legacy_unmatched.csv"))
    ap.add_argument("--no-insert-pairs", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    db = connect(args.db)
    stats, unmatched = import_legacy(db, args.csv, not args.no_insert_pairs, args.dry_run)
    for k, v in stats.items():
        print(f"{k:>16}: {v}")
    if len(unmatched):
        os.makedirs(os.path.dirname(args.unmatched_out) or ".", exist_ok=True)
        unmatched.to_csv(args.unmatched_out, index=False)
        print(unmatched.reason.value_counts().to_string())
        print("unmatched ->", args.unmatched_out)


if __name__ == "__main__":
    main()
