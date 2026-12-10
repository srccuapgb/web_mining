"""Synthetic news database with known ground truth (for developing/testing the graph stage).

Follows docs/DATA_CONTRACT.md (articles, outlets, credits, stories, pairs, labels, story_origin)
and adds one table that exists ONLY in synthetic databases:

    synth_truth(url TEXT, story_id INTEGER, parent_node TEXT, mode TEXT, published_true TEXT)

parent_node is the true parent of the article: an article url, `EXT:<id>` or `ROOT`
(ROOT = the article is the story origin or an independent report of the same event).

Generative model (one story at a time)
--------------------------------------
* Outlets have roles: originators (tuoitre, vnexpress), a wire-like outlet (vietnamplus), copiers
  (thanhnien, dantri, vtv, vov, vietnamnet) and one aggregator (znews) that copies from everyone.
  Owner groups: grp_a = {tuoitre, thanhnien, dantri}, grp_b = {vietnamplus, vtv, vov} copy mostly
  inside their group; grp_c = {vnexpress, znews, vietnamnet} has only a weak in-group preference.
* The origin is an outlet article or an external source (EXT:ttxvn, EXT:reuters).
* Other outlets join with role-dependent probability and reaction delay (log-normal, minutes to hours).
  Each joiner either reports independently (parent ROOT) or copies an earlier node
  (in-group preference; the aggregator chooses uniformly; the wire outlet takes TTXVN stories directly).
* Every node has a set of integer "shingles". A copy keeps a fraction of its parent's shingles
  (verbatim / near / rewrite) and adds new ones; independent reports share only a few event shingles.
  Containment, Jaccard, etc. are computed exactly from these sets, so similarity is transitive
  (grandchildren and siblings look similar too), which is what makes the problem non-trivial.
* Copies credit their parent's outlet with an outlet-specific probability; copies of an external
  source credit it with high probability; copies sometimes keep a "Theo TTXVN" credit from their parent.
* A small share of articles has a wrong recorded publish time (`--ts-error`), so the recorded
  order can contradict the true copy direction.
* p_derived = noisy probability that one article's text depends on the other (direction-free).

Usage:
    python analysis/synth_data.py --db data/test_graph.db --stories 300 --seed 1
"""
import argparse
import math
import os
import sys
from datetime import datetime, timedelta, timezone

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from db import connect  # noqa: E402

# id, name, domain, owner_group, kind, role
OUTLETS = [
    ("tuoitre", "Tuoi Tre", "tuoitre.vn", "grp_a", "outlet", "originator"),
    ("thanhnien", "Thanh Nien", "thanhnien.vn", "grp_a", "outlet", "copier"),
    ("dantri", "Dan Tri", "dantri.com.vn", "grp_a", "outlet", "copier"),
    ("vietnamplus", "VietnamPlus", "vietnamplus.vn", "grp_b", "outlet", "wire"),
    ("vtv", "VTV", "vtv.vn", "grp_b", "outlet", "copier"),
    ("vov", "VOV", "vov.vn", "grp_b", "outlet", "copier"),
    ("vnexpress", "VnExpress", "vnexpress.net", "grp_c", "outlet", "originator"),
    ("znews", "Znews", "znews.vn", "grp_c", "outlet", "aggregator"),
    ("vietnamnet", "VietNamNet", "vietnamnet.vn", "grp_c", "outlet", "copier"),
]
EXTERNAL = [
    ("ttxvn", "TTXVN (Vietnam News Agency)", "ttxvn.vn", "ext_ttxvn", "wire"),
    ("reuters", "Reuters", "reuters.com", "ext_reuters", "foreign"),
]
SECTIONS = ["thoi-su", "the-gioi", "kinh-doanh", "the-thao", "giai-tri", "cong-nghe"]

ROLE = {o[0]: o[5] for o in OUTLETS}
GROUP = {o[0]: o[3] for o in OUTLETS}
GROUP_PULL = {"grp_a": 6.0, "grp_b": 6.0, "grp_c": 2.0}       # in-group copy preference
JOIN_P = {"originator": 0.22, "wire": 0.30, "copier": 0.38, "aggregator": 0.70}
DELAY_MEDIAN_H = {"originator": 2.5, "wire": 0.4, "copier": 1.2, "aggregator": 0.5}
P_INDEP = {"originator": 0.45, "wire": 0.15, "copier": 0.12, "aggregator": 0.05}
# probability a copy credits its parent outlet (the aggregator is rather good, copier thanhnien bad)
CREDIT_P = {"tuoitre": 0.5, "thanhnien": 0.15, "dantri": 0.35, "vietnamplus": 0.6, "vtv": 0.45,
            "vov": 0.45, "vnexpress": 0.5, "znews": 0.55, "vietnamnet": 0.25}
ORIGIN_W = {"tuoitre": 0.26, "vnexpress": 0.26, "vietnamplus": 0.14, "thanhnien": 0.06, "dantri": 0.06,
            "vtv": 0.06, "vov": 0.05, "vietnamnet": 0.06, "znews": 0.05}
MODES = [("verbatim", 0.25), ("near", 0.45), ("rewrite", 0.30)]

SYNTH_SCHEMA = """
CREATE TABLE IF NOT EXISTS synth_truth(url TEXT, story_id INTEGER, parent_node TEXT, mode TEXT,
                                       published_true TEXT);
"""


def iso(h, base):
    return (base + timedelta(hours=float(h))).isoformat(timespec="seconds")


class Gen:
    def __init__(self, seed, ts_error, p_noise, p_null_frac, cand_cos):
        self.rng = np.random.default_rng(seed)
        self.next_shingle = 0
        self.ts_error = ts_error
        self.p_noise = p_noise
        self.p_null_frac = p_null_frac
        self.cand_cos = cand_cos

    def fresh(self, n):
        s = range(self.next_shingle, self.next_shingle + n)
        self.next_shingle += n
        return set(s)

    def copy_content(self, parent_set, mode, event):
        r = self.rng
        par = np.fromiter(parent_set, dtype=np.int64)
        keep = {"verbatim": r.uniform(0.85, 1.0), "near": r.uniform(0.5, 0.85),
                "rewrite": r.uniform(0.1, 0.3)}[mode]
        kept = set(r.choice(par, size=max(1, int(keep * len(par))), replace=False).tolist())
        if mode == "verbatim":
            add = int(r.uniform(0.0, 0.1) * len(kept))
        elif mode == "near":
            add = int(r.uniform(0.1, 0.4) * len(kept))
        else:
            add = int(r.uniform(0.5, 0.9) * len(par))
            kept |= set(r.choice(event, size=8, replace=False).tolist())
        return kept | self.fresh(add)

    def story(self, sid, t0):
        r = self.rng
        section = SECTIONS[r.integers(len(SECTIONS))]
        u = r.random()
        p_reuters = 0.25 if section == "the-gioi" else 0.03
        if u < p_reuters:
            origin_ext = "reuters"
        elif u < p_reuters + 0.22:
            origin_ext = "ttxvn"
        else:
            origin_ext = None
        event = np.arange(self.next_shingle, self.next_shingle + 60)
        self.next_shingle += 60

        # nodes: dict name -> info; name is url or EXT:x
        nodes = {}
        order = []
        if origin_ext:
            oname = f"EXT:{origin_ext}"
            content = self.fresh(int(r.uniform(250, 700))) | set(event[:25].tolist())
            nodes[oname] = dict(outlet=None, t=0.0, parent="ROOT", content=content, mode="origin",
                                credits=set(), ext_lineage={origin_ext})
            origin_outlet = None
        else:
            outs = list(ORIGIN_W)
            w = np.array([ORIGIN_W[o] for o in outs])
            origin_outlet = outs[r.choice(len(outs), p=w / w.sum())]
            oname = f"https://{origin_outlet}.vn/{section}/s{sid}-0.html"
            content = self.fresh(int(r.uniform(250, 700))) | set(event[:25].tolist())
            nodes[oname] = dict(outlet=origin_outlet, t=0.0, parent="ROOT", content=content,
                                mode="origin", credits=set(), ext_lineage=set())
        order.append(oname)

        # joiners
        joiners = []
        for o, role in ROLE.items():
            if o == origin_outlet:
                continue
            p = JOIN_P[role]
            if origin_ext == "ttxvn" and role == "wire":
                p = 0.85
            if origin_outlet and GROUP[o] == GROUP[origin_outlet]:
                p = min(0.95, p * 1.6)
            if r.random() < p:
                joiners.append(o)
        need = 2 if origin_ext else 1
        while len(joiners) < need:
            cand = [o for o in ROLE if o != origin_outlet and o not in joiners]
            joiners.append(cand[r.integers(len(cand))])
        delays = {o: DELAY_MEDIAN_H[ROLE[o]] * math.exp(r.normal(0, 0.9)) + r.uniform(0.02, 0.1)
                  for o in joiners}
        if origin_ext == "ttxvn" and "vietnamplus" in delays:
            delays["vietnamplus"] = 0.15 * math.exp(r.normal(0, 0.5))
        for k, o in enumerate(sorted(joiners, key=delays.get), start=1):
            role = ROLE[o]
            url = f"https://{o}.vn/{section}/s{sid}-{k}.html"
            t = delays[o]
            if r.random() < P_INDEP[role] and not (role == "wire" and origin_ext == "ttxvn"):
                content = self.fresh(int(r.uniform(250, 700))) | set(
                    r.choice(event, size=15, replace=False).tolist())
                nodes[url] = dict(outlet=o, t=t, parent="ROOT", content=content, mode="independent",
                                  credits=set(), ext_lineage=set())
                order.append(url)
                continue
            # choose a parent among earlier nodes
            cands = [n for n in order if nodes[n]["t"] < t]
            wts = []
            for n in cands:
                info = nodes[n]
                if info["mode"] == "independent":
                    w = 0.3
                elif n == oname:
                    w = 3.0
                else:
                    w = 1.0
                if role != "aggregator" and info["outlet"] and GROUP[info["outlet"]] == GROUP[o]:
                    w *= GROUP_PULL[GROUP[o]]
                if n.startswith("EXT:") and role == "wire":
                    w *= 20.0
                wts.append(w)
            wts = np.array(wts)
            parent = cands[r.choice(len(cands), p=wts / wts.sum())]
            modes, mp = zip(*MODES)
            mode = modes[r.choice(3, p=np.array(mp))]
            if role == "wire" or role == "aggregator":
                mode = "verbatim" if r.random() < 0.5 else "near"
            content = self.copy_content(nodes[parent]["content"], mode, event)
            credits = set()
            pinfo = nodes[parent]
            lineage = set(pinfo["ext_lineage"])
            if parent.startswith("EXT:"):
                if r.random() < (0.95 if role == "wire" else 0.8):
                    credits.add(("external", parent[4:]))
            else:
                if r.random() < CREDIT_P[o]:
                    credits.add(("outlet", pinfo["outlet"]))
                for x in lineage:   # keep the wire credit of the parent ("Theo TTXVN")
                    if ("external", x) in pinfo["credits"] and r.random() < 0.3:
                        credits.add(("external", x))
            if r.random() < 0.01:   # extraction noise: unresolved credit
                credits.add(("unknown", None))
            nodes[url] = dict(outlet=o, t=t, parent=parent, content=content, mode=mode,
                              credits=credits, ext_lineage=lineage)
            order.append(url)

        # recorded publish times (with occasional wrong timestamps)
        for n in order:
            info = nodes[n]
            info["t_true"] = t0 + info["t"]
            info["t_rec"] = info["t_true"]
            if info["outlet"] and r.random() < self.ts_error:
                info["t_rec"] = info["t_true"] - r.uniform(0.5, 3.0)
        return section, origin_ext, oname, nodes, order

    def pair_rows(self, sid, nodes, order):
        r = self.rng
        arts = [n for n in order if not n.startswith("EXT:")]
        anc = {}
        for n in order:
            a, p = [], nodes[n]["parent"]
            while p != "ROOT":
                a.append(p)
                p = nodes[p]["parent"]
            anc[n] = a
        rows, labels = [], []
        for i in range(len(arts)):
            for j in range(i + 1, len(arts)):
                x, y = arts[i], arts[j]
                if nodes[x]["t_rec"] > nodes[y]["t_rec"]:
                    x, y = y, x
                sx, sy = nodes[x]["content"], nodes[y]["content"]
                inter = len(sx & sy)
                c_ds = inter / len(sy)
                c_sd = inter / len(sx)
                jac = inter / len(sx | sy)
                descend = x in anc[y] or y in anc[x]
                common = (not descend) and bool(set(anc[x]) & set(anc[y]))
                maxc = max(c_ds, c_sd)
                sem = 1.0 if descend else (0.6 if common else 0.0)
                cosine = float(np.clip(r.normal(0.40, 0.06) + 0.45 * maxc + 0.15 * sem, 0, 1))
                if cosine < self.cand_cos:
                    continue
                z = -2.2 + 9.0 * maxc + (1.5 if descend else 0.0) + r.normal(0, self.p_noise)
                p = 1 / (1 + math.exp(-z))
                if r.random() < self.p_null_frac:
                    p = None
                cred_y = {c[1] for c in nodes[y]["credits"] if c[0] == "outlet"}
                ext_x = {c[1] for c in nodes[x]["credits"] if c[0] == "external"}
                ext_y = {c[1] for c in nodes[y]["credits"] if c[0] == "external"}
                rows.append(dict(
                    src_url=x, dst_url=y, src_outlet=nodes[x]["outlet"], dst_outlet=nodes[y]["outlet"],
                    delay_hours=nodes[y]["t_rec"] - nodes[x]["t_rec"], cosine=cosine, jaccard=jac,
                    cont_dst_in_src=c_ds, cont_src_in_dst=c_sd, shared_sents=int(inter / 25),
                    title_sim=float(np.clip(0.3 + 0.5 * maxc + r.normal(0, 0.1), 0, 1)),
                    num_overlap=float(np.clip(0.4 + 0.5 * maxc + r.normal(0, 0.1), 0, 1)),
                    quote_overlap=float(np.clip(0.3 + 0.6 * maxc + r.normal(0, 0.1), 0, 1)),
                    credit_match=int(nodes[x]["outlet"] in cred_y), common_credit=int(bool(ext_x & ext_y)),
                    p_derived=p, story_id=sid))
                if descend:
                    child = y if x in anc[y] else x
                    lab = nodes[child]["mode"] if nodes[child]["mode"] in ("verbatim", "near", "rewrite") \
                        else "rewrite"
                else:
                    lab = "same_event"
                labels.append((x, y, lab))
        return rows, labels


def generate(db_path, n_stories=300, seed=1, ts_error=0.03, p_noise=0.8, p_null_frac=0.0,
             cand_cos=0.30, days=28):
    if os.path.exists(db_path):
        os.remove(db_path)
    for ext in ("-wal", "-shm"):
        if os.path.exists(db_path + ext):
            os.remove(db_path + ext)
    db = connect(db_path)
    db.executescript(SYNTH_SCHEMA)
    g = Gen(seed, ts_error, p_noise, p_null_frac, cand_cos)
    base = datetime(2026, 11, 9, tzinfo=timezone.utc)
    db.executemany("INSERT INTO outlets(outlet_id, name, domain, owner_group, kind) VALUES(?,?,?,?,?)",
                   [o[:5] for o in OUTLETS])
    db.executemany("INSERT INTO outlets(outlet_id, name, domain, owner_group, kind) VALUES(?,?,?,?,?)", EXTERNAL)
    art_rows, cred_rows, story_rows, truth_rows, origin_rows, all_pairs, all_labels = [], [], [], [], [], [], []
    for sid in range(1, n_stories + 1):
        t0 = g.rng.uniform(0, days * 24)
        section, origin_ext, oname, nodes, order = g.story(sid, t0)
        for n in order:
            info = nodes[n]
            if n.startswith("EXT:"):
                continue
            art_rows.append((n, info["outlet"], section, f"Story {sid} ({info['outlet']})", "", "", "", "",
                             iso(info["t_rec"], base), "meta", None, iso(info["t_rec"], base), None, "ok", 1,
                             "synth", 0, None))
            story_rows.append((sid, n))
            truth_rows.append((n, sid, info["parent"], info["mode"], iso(info["t_true"], base)))
            for kind, target in info["credits"]:
                raw = {"outlet": f"Theo {target}", "external": f"Theo {str(target).upper()}",
                       "unknown": "Nguon: mang xa hoi"}[kind]
                cred_rows.append((n, raw, target, kind, "tail", "theo"))
        origin_rows.append((sid, "synth", oname, "ground truth of synthetic generator"))
        rows, labels = g.pair_rows(sid, nodes, order)
        all_pairs.extend(rows)
        all_labels.extend(labels)
    db.executemany("""INSERT INTO articles(url, outlet, section, title, summary, body, lead, tail, published_at,
                   published_at_source, sitemap_lastmod, first_seen_at, fetched_at, fetch_status, attempts, source,
                   is_dup, dup_of) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", art_rows)
    db.executemany("INSERT INTO credits(url, raw, target_id, target_kind, position, pattern) VALUES(?,?,?,?,?,?)",
                   cred_rows)
    db.executemany("INSERT INTO stories(story_id, url) VALUES(?,?)", story_rows)
    db.executemany("INSERT INTO synth_truth(url, story_id, parent_node, mode, published_true) VALUES(?,?,?,?,?)",
                   truth_rows)
    db.executemany("INSERT INTO story_origin(story_id, annotator, origin, note) VALUES(?,?,?,?)", origin_rows)
    cols = ["src_url", "dst_url", "src_outlet", "dst_outlet", "delay_hours", "cosine", "jaccard",
            "cont_dst_in_src", "cont_src_in_dst", "shared_sents", "title_sim", "num_overlap",
            "quote_overlap", "credit_match", "common_credit", "p_derived", "story_id"]
    db.executemany(f"INSERT INTO pairs({','.join(cols)}) VALUES({','.join('?' * len(cols))})",
                   [tuple(r[c] for c in cols) for r in all_pairs])
    pid = {(s, d): i for i, s, d in db.execute("SELECT pair_id, src_url, dst_url FROM pairs")}
    db.executemany("INSERT INTO labels(pair_id, annotator, label, created_at, note) VALUES(?,?,?,?,?)",
                   [(pid[(x, y)], "synth", lab, base.isoformat(), None) for x, y, lab in all_labels
                    if (x, y) in pid])
    db.commit()
    db.close()
    return dict(stories=n_stories, articles=len(art_rows), pairs=len(all_pairs), credits=len(cred_rows))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default="data/test_graph.db")
    ap.add_argument("--stories", type=int, default=300)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--ts-error", type=float, default=0.03, help="share of articles with a wrong publish time")
    ap.add_argument("--p-noise", type=float, default=0.8, help="sd of logit noise in p_derived")
    ap.add_argument("--p-null-frac", type=float, default=0.0, help="share of pairs with p_derived NULL")
    ap.add_argument("--cand-cos", type=float, default=0.30, help="candidate-pair cosine threshold")
    a = ap.parse_args()
    stats = generate(a.db, a.stories, a.seed, a.ts_error, a.p_noise, a.p_null_frac, a.cand_cos)
    print(f"wrote {a.db}: {stats}")


if __name__ == "__main__":
    main()
