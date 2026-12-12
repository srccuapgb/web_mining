"""Numbers, tables and plots of the report.

Reads data/results/*, data/results_synth/* and the database (read-only) and writes
  report/generated/numbers.tex   one LaTeX macro per number used in the text
  report/generated/tab_*.tex     tables (booktabs)
  report/figures/*.pdf           result plots (vector)
Thresholds and hyperparameters are read from the analysis code, so the text cannot drift from it.

    python report/make_numbers.py                  # then: report/build.sh
"""
import argparse
import inspect
import itertools
import json
import os
import sqlite3
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import yaml  # noqa: E402
from datasketch import MinHashLSH  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402
from matplotlib.patches import FancyArrowPatch  # noqa: E402
from sklearn.metrics import cohen_kappa_score, roc_auc_score, roc_curve  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [ROOT, os.path.join(ROOT, "analysis")]
import build_trees as bt  # noqa: E402
import clean_dedup  # noqa: E402
import make_pairs_v2  # noqa: E402
from analysis import gold_eval as ge  # noqa: E402
from analysis.agreement import load_labels  # noqa: E402

TEAL, SLATE, ACCENT, SAND, INK = "#2F6F73", "#4A6583", "#C9785D", "#E9E3D6", "#2B3440"
GREY, OCHRE, LTEAL = "#9AA3AB", "#B39B6B", "#7FAFB0"
CMAP = LinearSegmentedColormap.from_list("report", ["#FBFAF6", SAND, "#A9C4C2", TEAL, "#1C474B"])
plt.rcParams.update({
    "font.family": "sans-serif", "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans"], "font.size": 8.5,
    "axes.edgecolor": INK, "axes.labelcolor": INK, "text.color": INK, "xtick.color": INK, "ytick.color": INK,
    "axes.linewidth": 0.6, "xtick.major.width": 0.6, "ytick.major.width": 0.6, "axes.spines.top": False,
    "axes.spines.right": False, "legend.frameon": False, "axes.titlesize": 9, "axes.titleweight": "bold",
    "axes.titlelocation": "left", "pdf.fonttype": 42, "grid.color": "#DAD7CF", "grid.linewidth": 0.5})

OUTLET = dict(tuoitre="Tuổi Trẻ", thanhnien="Thanh Niên", dantri="Dân Trí", vietnamnet="VietNamNet", znews="Znews",
              vtv="VTV", vov="VOV", vietnamplus="VietnamPlus", vnexpress="VnExpress")
SOURCE = dict(ttxvn="TTXVN", reuters="Reuters", afp="AFP", ap="AP", tienphong="Tiền Phong", vtc="VTC News", cnn="CNN",
              bloomberg="Bloomberg", bbc="BBC", chinhphu="Government portal", aljazeera="Al Jazeera", xinhua="Xinhua",
              kyodo="Kyodo", yonhap="Yonhap", tass="TASS")
GROUP = dict(national_state_media="National state media", party_youth_press="Party and youth press",
             ministry_press="Ministry press", association_press="Association press")
METHOD = dict(first="First published", first_credit="First published + credit", top_credit="Most credited source",
              borda="Borda outlet prior", pagerank="PageRank (story graph)", hits="HITS authority (story graph)",
              arborescence="Arborescence", arborescence_tol="Arborescence + tolerance")
FEATURE = dict(cosine="TF-IDF cosine", jaccard="Jaccard", cont_dst_in_src="containment $C(B,A)$",
               cont_src_in_dst="containment $C(A,B)$", shared_sents_log="log shared sentences", title_sim="title similarity",
               num_overlap="number overlap", quote_overlap="quote overlap", credit_match="B credits A's outlet",
               common_credit="common credit", delay_log="log delay")
TARGET = dict(propagation="text propagation", derived="derived", same_story="same story")

M = {}                                               # macro name -> value


def name(n):
    if str(n).startswith("EXT:"):
        return SOURCE.get(n[4:], n[4:].upper() if len(n) < 9 else n[4:].capitalize())
    return OUTLET.get(n, n)


def num(x):
    return f"{int(round(x)):,}"


def pct(x, d=0):
    return f"{100 * x:.{d}f}\\%"


def f(x, d=2):
    return "--" if x is None or pd.isna(x) else f"{x:.{d}f}".replace("-", "$-$" if x < 0 else "-")


def ci(v, d=2):
    return f"[{v[0]:.{d}f}, {v[1]:.{d}f}]"


def bold_max(vals, d):
    """Formatted values; every value that equals the maximum after rounding is bold."""
    r = [None if v is None or pd.isna(v) else round(v, d) for v in vals]
    top = max([x for x in r if x is not None], default=None)
    return [f"\\textbf{{{f(v, d)}}}" if x is not None and x == top else f(v, d) for v, x in zip(vals, r)]


def table(fname, spec, head, rows, rules=()):
    with open(os.path.join(HERE, "generated", fname), "w", encoding="utf-8") as fh:
        fh.write(f"\\begin{{tabular}}{{{spec}}}\n\\toprule\n" + (head if isinstance(head, str) else " & ".join(head) + " \\\\")
                 + "\n\\midrule\n")
        for k, r in enumerate(rows):
            fh.write(" & ".join(r) + " \\\\\n" + ("\\midrule\n" if k in rules else ""))
        fh.write("\\bottomrule\n\\end{tabular}\n")


def save(fig, fname):
    fig.savefig(os.path.join(HERE, "figures", fname), bbox_inches="tight", pad_inches=0.02)
    plt.close(fig)


# ------------------------------------------------------------------------------------------------ method constants
def constants(a):
    d = {k: v.default for k, v in inspect.signature(make_pairs_v2.run).parameters.items()}
    dd = {k: v.default for k, v in inspect.signature(clean_dedup.run_db).parameters.items()}
    K = clean_dedup.NUM_PERM
    M.update(MinCos=f(d["min_cos"]), MaxHours=num(d["max_hours"]), StoryCos=f(d["tau_story"]), StoryCont=f(d["cont_story"]),
             MaxStory=num(d["max_story"]), LshVerify=f(d["lsh_min_cont"], 1), LshJacVerify=f(d["lsh_threshold"] / 2),
             DupThr=f(dd["threshold"], 1), DupDays=num(dd["days"]), NumPerm=str(K),
             MinhashSd=f(0.5 / np.sqrt(K), 3), CandThr=f(d["lsh_threshold"], 1))
    for tag, thr in (("Dup", dd["threshold"]), ("Cand", d["lsh_threshold"])):
        lsh = MinHashLSH(threshold=thr, num_perm=K)
        s = lambda x: 1 - (1 - x ** lsh.r) ** lsh.b  # noqa: E731
        M.update({f"{tag}B": str(lsh.b), f"{tag}R": str(lsh.r), f"{tag}Mid": f((1 / lsh.b) ** (1 / lsh.r))})
        for x in ((0.9, 0.95, 0.98) if tag == "Dup" else (0.05, 0.1, 0.2, 0.3)):
            M[f"{tag}P" + {0.9: "Ninety", 0.95: "NinetyFive", 0.98: "NinetyEight", 0.05: "Five", 0.1: "Ten",
                           0.2: "Twenty", 0.3: "Thirty"}[x]] = f(s(x))
    P = bt.load_params(os.path.join(a.results, "tree_params.json"))
    M.update(Wa=f(P["a"], 0), Wb=f(P["b"], 0), Wc=f(P["c"], 0), Wd=f(P["d"], 1), Wtheta=f(P["theta"], 0), Wext=f(P["c_ext"], 0))
    tol = json.load(open(os.path.join(a.synth, "tree_params.json")))
    M.update(TolTau=f(tol["params_tol"]["tau"], 0), TolG=f(tol["params_tol"]["g"], 0), SynthTrain=num(tol["n_train"]),
             SynthTest=num(tol["n_test"]), SynthParentAcc=f(tol["test_tol"]["parent_acc_sigma0"], 2))


# ------------------------------------------------------------------------------------------------ corpus
def corpus(a, db):
    q = lambda s: pd.read_sql(s, db)  # noqa: E731
    art = q("SELECT outlet, COUNT(*) urls, SUM(fetch_status='ok') ok, "
            "SUM(fetch_status='ok' AND COALESCE(is_dup,0)=1) dup FROM articles GROUP BY outlet").set_index("outlet")
    art["used"] = art.ok - art.dup
    inst = q("SELECT a.outlet, COUNT(*) n FROM stories s JOIN articles a ON a.url=s.url GROUP BY a.outlet").set_index("outlet").n
    cfg = {o["id"]: o for o in yaml.safe_load(open(os.path.join(ROOT, "config", "outlets.yaml"), encoding="utf-8"))["outlets"]}
    order = art.used.sort_values(ascending=False).index
    rows = [[OUTLET[o], GROUP[cfg[o]["owner_group"]], num(art.urls[o]), num(art.ok[o]), num(art.used[o]), num(inst[o])]
            for o in order]
    rows.append(["\\textbf{Total}", ""] + [f"\\textbf{{{num(x)}}}" for x in (art.urls.sum(), art.ok.sum(), art.used.sum(), inst.sum())])
    table("tab_corpus.tex", "llrrrr", ["Outlet", "Ownership type", "URLs found", "With text", "After dedup.", "In stories"],
          rows, rules=[len(order) - 1])
    cr = q("SELECT url, target_id, target_kind FROM credits")
    txt = cr[cr.target_kind != "photo"]
    top = cr[cr.target_kind == "external"].target_id.value_counts()
    M.update(Urls=num(art.urls.sum()), Articles=num(art.ok.sum()), Used=num(art.used.sum()), Dups=num(art.dup.sum()),
             Credits=num(len(txt)), CreditArticles=num(txt.url.nunique()),
             CreditResolved=num((txt.target_kind != "unknown").sum()),
             CreditUnknown=num((txt.target_kind == "unknown").sum()),
             OutletCredits=num((cr.target_kind == "outlet").sum()), PhotoCredits=num((cr.target_kind == "photo").sum()),
             TopCredits=", ".join(f"{name('EXT:' + k)} ({num(v)})" for k, v in top.head(5).items()))
    pr = q("SELECT pair_id, cosine, cont_dst_in_src, p_derived, jaccard FROM pairs WHERE cosine IS NOT NULL")
    st = q("SELECT story_id, COUNT(*) n FROM stories GROUP BY story_id").n
    ed = q("SELECT edge_type, COUNT(*) n, SUM(credited) c FROM edges GROUP BY edge_type").set_index("edge_type")
    M.update(Pairs=num(len(pr)), PairsHighCont=num((pr.cont_dst_in_src >= 0.5).sum()),
             PairsP=num((pr.p_derived >= 0.5).sum()), PairsPShare=pct((pr.p_derived >= 0.5).mean()),
             Stories=num(len(st)), StoryArticles=num(st.sum()), StoryMax=num(st.max()), Edges=num(ed.n.sum()),
             EdgesRoot=num(ed.n["root"]), EdgesArt=num(ed.n["derived"]), EdgesExt=num(ed.n["external"]),
             EdgesArtCred=num(ed.c["derived"]), EdgesArtCredShare=pct(ed.c["derived"] / ed.n["derived"], 1))
    cross = pd.read_csv(os.path.join(ROOT, "data", "cross_outlet_dups.csv"))
    M["CrossDups"] = num(len(cross))

    days = q("SELECT outlet, date(published_at, '+7 hours') d, COUNT(*) n FROM articles WHERE fetch_status='ok' "
             "AND COALESCE(is_dup,0)=0 GROUP BY 1,2")
    piv = days.pivot(index="d", columns="outlet", values="n").fillna(0)[list(order)]
    x = pd.to_datetime(piv.index)
    fig, ax = plt.subplots(figsize=(6.3, 2.1))
    cols = ["#1C474B", TEAL, "#5B9093", "#93B9B8", SLATE, "#7E93AB", "#B4BFCB", OCHRE, ACCENT]
    ax.stackplot(x, piv.T.to_numpy(), colors=cols, labels=[OUTLET[o] for o in order], linewidth=0.3, edgecolor="white")
    ax.set_ylabel("articles per day")
    ax.set_xlim(x[0], x[-1])
    ax.xaxis.set_major_locator(matplotlib.dates.WeekdayLocator(byweekday=0))
    ax.xaxis.set_major_formatter(matplotlib.dates.DateFormatter("%-d %b"))
    ax.legend(loc="center left", bbox_to_anchor=(1.0, 0.5), fontsize=7.5, reverse=True, handlelength=1, labelspacing=0.35)
    save(fig, "corpus_days.pdf")

    s = pr.p_derived >= 0.5
    fig, axs = plt.subplots(1, 2, figsize=(6.3, 2.35), gridspec_kw=dict(wspace=0.5, width_ratios=[1.2, 1]))
    h = axs[0].hexbin(pr.cosine, pr.cont_dst_in_src, gridsize=34, bins="log", cmap=CMAP, mincnt=1, linewidths=0.1)
    cb = fig.colorbar(h, ax=axs[0], pad=0.02)
    cb.set_label("pairs per cell (log)", fontsize=7.5)
    cb.outline.set_linewidth(0.4)
    axs[0].axvline(make_pairs_v2.run.__defaults__[0], color=ACCENT, lw=0.9, ls="--")
    axs[0].set(xlabel="TF-IDF cosine", ylabel="containment $C(B,A)$", title="(a) Candidate pairs")
    bins = np.linspace(0, 1, 21)
    axs[1].hist(pr.p_derived, bins=bins, color=LTEAL, edgecolor="white", lw=0.4)
    axs[1].hist(pr.p_derived[s], bins=bins, color=TEAL, edgecolor="white", lw=0.4)
    axs[1].set_yscale("log")
    axs[1].set(xlabel="edge probability $p_e$", ylabel="pairs (log)", title="(b) Edge probabilities")
    save(fig, "pairs.pdf")


# ------------------------------------------------------------------------------------------------ gold set and edge model
def edge_model(a, db):
    g = json.load(open(os.path.join(a.results, "gold_eval.json")))
    em = json.load(open(os.path.join(a.results, "edge_model.json")))
    pa = g["pair_agreement"]
    pw = pd.DataFrame(pa["pairwise"])
    votes = ge.binary_targets(load_labels(db, include_agents=False, include_legacy=False,
                                          pair_ids=pd.read_csv(os.path.join(a.gold, "pairs_gold.csv")).pair_id))

    def cohen_range(t):
        w = votes.pivot_table(index="pair_id", columns="annotator", values=t)
        ks = []
        for x, y in itertools.combinations(w.columns, 2):
            d = w[[x, y]].dropna()
            if len(d) >= pa["n"]:
                ks.append(cohen_kappa_score(d[x], d[y]))
        return f"{min(ks):.2f} -- {max(ks):.2f}"

    rng = lambda c: f"{pw[c].min():.2f} -- {pw[c].max():.2f}"  # noqa: E731
    table("tab_agreement.tex", "lrr", ["Question on a pair", "Fleiss $\\kappa$", "Cohen $\\kappa$ (range)"],
          [["all five labels", f(pa["fleiss_5"]), rng("kappa_5")], ["same story?", f(pa["fleiss_same_story"]), cohen_range("same_story")],
           ["text propagation?", f(pa["fleiss_propagation"]), cohen_range("propagation")],
           ["derived?", f(pa["fleiss_derived"]), cohen_range("derived")]])
    sa = g["story_agreement"]
    so = [x["same_origin"] for x in sa["pairwise"]]
    M.update(KFive=f(pa["fleiss_5"]), KSame=f(pa["fleiss_same_story"]), KDer=f(pa["fleiss_derived"]),
             KProp=f(pa.get("fleiss_propagation")), StoryAgreeLo=pct(min(so)), StoryAgreeHi=pct(max(so)),
             StoryUnanimous=str(sa["unanimous"]), StoryShared=str(sa["n"]), PairsShared=str(pa["n"]))

    # population shares
    ps = {t: (v if isinstance(v, list) else [v, np.nan, np.nan]) for t, v in g["population_share"].items()}
    hi = g["p_ge_0.5"]
    rows = []
    for t in ("same_story", "propagation", "derived"):
        v = ps[t]
        cis = "" if np.isnan(v[1]) else f" [{100 * v[1]:.0f}, {100 * v[2]:.0f}]"
        rows.append([TARGET[t], pct(v[0]) + cis, pct(hi[t], int(hi[t] > 0.99))])
        M["Share" + {"same_story": "Same", "propagation": "Prop", "derived": "Der"}[t]] = pct(v[0])
        M["HiShare" + {"same_story": "Same", "propagation": "Prop", "derived": "Der"}[t]] = rows[-1][2]
    table("tab_population.tex", "lrr", ["Pair is \\dots", "all candidate pairs [95\\% CI]", "pairs with $p_e\\ge 0.5$"], rows)
    gl = g["gold_labels"]
    M["PopPairs"] = num(g["population_pairs"])
    M["GoldLabelCounts"] = ", ".join(f"{gl[k]} \\emph{{{n}}}" for k, n in (
        ("same_event", "same event"), ("unrelated", "unrelated"), ("near", "near copy"), ("rewrite", "rewrite"),
        ("verbatim", "verbatim")) if k in gl)

    # AUC table
    sc = [("p_derived", "$p_e$ (ours)"), ("cont_dst_in_src", "containment"), ("cosine", "cosine"), ("jaccard", "Jaccard")]
    rows = []
    for t in ("propagation", "derived", "same_story"):
        b = g["edge_model"][t]
        vals = bold_max([b[c]["unweighted"]["auc"] for c, _ in sc], 3)
        rows.append([f"{TARGET[t]} ({b['pos']} of {b['n']})"] + [
            f"{v} {{\\scriptsize {ci(b[c]['unweighted']['auc_ci'])}}}" for v, (c, _) in zip(vals, sc)])
        key = {"propagation": "Prop", "derived": "Der", "same_story": "Same"}[t]
        M[f"Pos{key}"] = str(b["pos"])
        for (c, _), k in zip(sc, ("Model", "Cont", "Cos", "Jac")):
            M[f"Auc{key}{k}"] = f(b[c]["unweighted"]["auc"], 3)
            M[f"WAuc{key}{k}"] = f(b[c]["weighted"]["auc"], 3)
    table("tab_auc.tex", "l" + "r" * len(sc), ["Target (positive pairs)"] + [n for _, n in sc], rows)
    rows = []
    for t in ("propagation", "derived", "same_story"):
        b = g["edge_model"][t]
        rows.append([TARGET[t]] + [f(b[c][w][m]) for c in ("p_derived", "cont_dst_in_src")
                                   for w in ("unweighted",) for m in ("precision", "recall", "f1")])
        key = {"propagation": "Prop", "derived": "Der", "same_story": "Same"}[t]
        for m in ("precision", "recall", "f1"):
            M[f"{key}{ {'precision': 'P', 'recall': 'R', 'f1': 'F'}[m]}"] = f(b["p_derived"]["unweighted"][m])
    table("tab_prf.tex", "lrrrrrr", " & \\multicolumn{3}{c}{$p_e\\ge 0.5$} & \\multicolumn{3}{c}{containment $\\ge 0.5$} \\\\\n"
          "\\cmidrule(lr){2-4}\\cmidrule(lr){5-7}\nTarget & P & R & $F_1$ & P & R & $F_1$ \\\\", rows)

    ss, tr = em["same_story_cv"], em["text_reuse_cv_on_human_legacy"]
    M.update(CvSameAuc=f(ss["auc"], 3), CvSameN=str(ss["n"]), CvSamePos=str(ss["pos"]), CvReuseAuc=f(tr["auc"], 3),
             CvReuseN=str(tr["n"]), CvReusePos=str(tr["pos"]), CvReuseP=f(tr["precision"]), CvReuseR=f(tr["recall"]),
             CvReuseContAuc=f(em["legacy_human_derived_cont_alone"]["auc"], 3), GoldGroups=str(em.get("n_groups", "--")))
    gp = pd.read_csv(os.path.join(a.gold, "pairs_gold.csv"))
    lab = load_labels(db, include_agents=False, include_legacy=False, pair_ids=gp.pair_id)
    maj = (ge.binary_targets(lab).groupby("pair_id")[list(ge.TARGETS)].mean() > 0.5).astype(int).reset_index()
    P = pd.read_sql("SELECT pair_id, p_derived, cont_dst_in_src, cosine, jaccard FROM pairs", db)
    oof = os.path.join(a.results, "edge_oof.csv")
    if os.path.exists(oof):
        P["p_derived"] = P.pair_id.map(pd.read_csv(oof).set_index("pair_id").p_derived_oof)
    else:
        print("WARNING: edge_oof.csv missing, ROC uses p_derived of the database")
    d = maj.merge(P.dropna(subset=["p_derived"]), on="pair_id")
    M.update(GoldPairs=str(len(gp)), GoldStories=str(g["story_gold"]["stories"]))
    fig, axs = plt.subplots(1, 3, figsize=(6.3, 2.5), gridspec_kw=dict(wspace=0.12), sharey=True)
    style = dict(p_derived=(ACCENT, 1.8, "-", "$p_e$ (ours)"), cosine=(TEAL, 1.3, "-", "cosine"),
                 cont_dst_in_src=(SLATE, 1.3, "--", "containment"))
    for ax, t, tag in zip(axs, ("propagation", "derived", "same_story"), "abc"):
        ax.plot([0, 1], [0, 1], color=GREY, lw=0.6, ls=":")
        for c, (col, lw, ls, lb) in style.items():
            fp, tp, _ = roc_curve(d[t], d[c].fillna(0))
            ax.plot(fp, tp, color=col, lw=lw, ls=ls, label=f"{lb}, {roc_auc_score(d[t], d[c].fillna(0)):.2f}")
        ax.set(title=f"({tag}) {TARGET[t]}", xlabel="false positive rate", xlim=(0, 1), ylim=(0, 1.01), aspect="equal")
        ax.set_xticks([0, 0.5, 1], ["0", "0.5", "1"])
        ax.legend(loc="lower right", fontsize=7, handlelength=1.5, title="score, AUC", title_fontsize=7)
    axs[0].set_ylabel("true positive rate")
    save(fig, "roc.pdf")

    co = pd.Series(em["story_coef"]).rename(FEATURE).iloc[::-1]
    fig, ax = plt.subplots(figsize=(3.6, 2.2))
    ax.barh(co.index, co, color=[TEAL if v >= 0 else ACCENT for v in co], height=0.65)
    ax.axvline(0, color=INK, lw=0.6)
    ax.set_xlabel("standardised coefficient")
    ax.tick_params(axis="y", length=0, labelsize=7.5)
    save(fig, "coef.pdf")
    tops = pd.Series(em["story_coef"])
    tops = tops.reindex(tops.abs().sort_values(ascending=False).index)
    M["TopCoefs"] = ", ".join(f"{FEATURE[k]} (${v:+.2f}$)" for k, v in tops.head(4).items())
    rc = em["reuse_coef"]
    M.update(CoefCont=f(rc["cont_dst_in_src"]), CoefSents=f(rc["shared_sents_log"]))

    # story origins
    s = g["story_gold"]
    use = s["usable"]
    origins = pd.Series(list(s["reachable_origins"].values()))
    ext = origins[origins.str.startswith("EXT:")].value_counts()
    txt = ", ".join(f"{name(k)} {v}" for k, v in ext.items())
    n_art = int((~origins.str.startswith("EXT:")).sum())
    if n_art:
        txt += f", {'one article' if n_art == 1 else str(n_art) + ' articles'}"
    rows = [["no single origin: independent reports or several events", str(s["unclear"])],
            ["one origin, not a node of the story graph", str(use - s["reachable"])],
            [f"one origin that is a node ({txt})", str(s["reachable"])]]
    if s.get("no_majority"):
        rows.append(["no majority between the votes", str(s["no_majority"])])
    table("tab_origins.tex", "lr", ["Majority label of the story", "Stories"], rows)
    M.update(Unclear=str(s["unclear"]), Usable=str(use), Reach=str(s["reachable"]), Unreach=str(use - s["reachable"]),
             Ceiling=f(s["reachable"] / use), ReachExt=str(int(ext.sum())), OriginExt=str(s["external"]))


# ------------------------------------------------------------------------------------------------ noise experiment
def noise(a):
    R = {"Synth": pd.read_csv(os.path.join(a.synth, "noise_experiment.csv")),
         "Gold": pd.read_csv(os.path.join(a.results, "noise_experiment.csv"))}
    # The same experiment run again with the `top_credit` baseline, as long as data/results_synth does not have it:
    #   noise_experiment.py --db data/test_graph.db --annotators synth --params data/results_synth/tree_params.json
    extra = os.path.join(HERE, "generated", "synth_noise_experiment.csv")
    if "top_credit" not in set(R["Synth"].method) and os.path.exists(extra):
        old, R["Synth"] = R["Synth"], pd.read_csv(extra)
        m = old.merge(R["Synth"], on=["sigma_min", "method"])
        assert len(m) == len(old) and np.allclose(m.acc1_x, m.acc1_y), "synthetic noise results differ"
    key = dict(first="First", first_credit="FirstCredit", top_credit="TopCredit", borda="Borda", pagerank="PageRank",
               hits="Hits", arborescence="Tree", arborescence_tol="TreeTol")
    val = {}
    M.update({f"{t}{k}{z}": "--" for t in R for k in key.values() for z in ("Zero", "Sixty")})   # methods not run yet
    for tag, r in R.items():
        for (s, m), x in r.groupby(["sigma_min", "method"]):
            val[tag, m, int(s)] = x.iloc[0]
            if s in (0, 60):
                M[f"{tag}{key[m]}{'Zero' if s == 0 else 'Sixty'}"] = f(x.acc1.iloc[0])
        M[f"{tag}N"], M[f"{tag}Reps"] = num(r.n_stories.iloc[0]), num(r.reps.iloc[0])
    get = lambda t, m, s, c="acc1": val[t, m, s][c] if (t, m, s) in val else np.nan  # noqa: E731
    cols = [("Synth", 0, "acc1"), ("Synth", 60, "acc1"), ("Gold", 0, "acc1"), ("Gold", 60, "acc1"), ("Gold", 0, "mrr")]
    body = {c: bold_max([get(c[0], m, c[1], c[2]) for m in METHOD], 2) for c in cols}
    rows = []
    for i, m in enumerate(METHOD):
        c = [body[k][i] for k in cols]
        for j, s in ((2, 0), (3, 60)):
            if ("Gold", m, s) in val:
                v = val["Gold", m, s]
                c[j] += f" {{\\scriptsize {ci((v.acc1_lo, v.acc1_hi))}}}"
        rows.append([METHOD[m]] + c)
    table("tab_noise.tex", "lrrrrr",
          f" & \\multicolumn{{2}}{{c}}{{Synthetic ($n={M['SynthN']}$)}} & \\multicolumn{{3}}{{c}}{{Gold ($n={M['GoldN']}$)}} \\\\\n"
          "\\cmidrule(lr){2-3}\\cmidrule(lr){4-6}\nMethod & $\\sigma=0$ & $\\sigma=60$ & $\\sigma=0$ & $\\sigma=60$ & MRR, $\\sigma=0$ \\\\",
          rows)
    st = dict(first=(GREY, "o", "-"), first_credit=(SLATE, "s", "-"), top_credit=(OCHRE, "D", "-"), pagerank=(LTEAL, "^", "-"),
              hits=("#C5C9CC", "v", "-"), arborescence=(TEAL, "o", "-"), arborescence_tol=(ACCENT, "o", "-"))
    fig, axs = plt.subplots(1, 2, figsize=(6.3, 2.45), gridspec_kw=dict(wspace=0.2))
    for ax, (tag, r) in zip(axs, R.items()):
        for m, (col, mk, ls) in st.items():
            x = r[r.method == m].sort_values("sigma_min")
            if len(x):
                ax.plot(x.sigma_min, x.acc1, color=col, marker=mk, ms=3.8, lw=2 if m.startswith("arb") else 1.3, ls=ls,
                        label=METHOD[m], zorder=5 if m.startswith("arb") else 3)
        big = "arborescence_tol" if (r.method == "arborescence_tol").any() else "arborescence"
        x = r[r.method == big].sort_values("sigma_min")
        ax.fill_between(x.sigma_min, x.acc1_lo, x.acc1_hi, color=st[big][0], alpha=0.14, lw=0)
        ax.set_xticks(sorted(r.sigma_min.unique()))
        ax.set(xlabel="noise $\\sigma$ on publish times (minutes)", ylim=(0, 1))
        ax.grid(axis="y")
    axs[0].set(ylabel="Acc@1", title=f"(a) Synthetic stories, $n={M['SynthN']}$")
    top = max(0.4, float(np.ceil(R["Gold"].acc1_hi.max() * 10) / 10))
    axs[1].set(title=f"(b) Gold stories, $n={M['GoldN']}$", ylim=(0, top))
    c = float(M["Ceiling"])
    axs[1].axhline(c, color=INK, lw=0.8, ls="--")
    axs[1].text(60, c + 0.008, f"ceiling {M['Ceiling']}", ha="right", va="bottom", fontsize=7.5)
    h, lb = {}, []
    for ax in axs:
        for hh, ll in zip(*ax.get_legend_handles_labels()):
            h.setdefault(ll, hh)
    fig.legend(h.values(), h.keys(), loc="upper center", bbox_to_anchor=(0.5, -0.06), ncol=4, fontsize=7.5, columnspacing=1.2)
    save(fig, "noise.pdf")


# ------------------------------------------------------------------------------------------------ link analysis
def links(a):
    rk = pd.read_csv(os.path.join(a.results, "outlet_ranking.csv")).set_index("node")
    e = pd.read_csv(os.path.join(a.results, "outlet_edges.csv"))
    out = [n for n in rk.index if not n.startswith("EXT:")]
    ext = [n for n in rk.index if n.startswith("EXT:")]
    show = [n for n in rk.index if n in out or n in ext[:3]]
    meas = [("pagerank", 3), ("authority", 2), ("hub", 2), ("deg_prestige_w", 3), ("prox_prestige_w", 4), ("betweenness", 3)]
    col = {c: bold_max([rk.at[n, c] for n in show], d) for c, d in meas}
    table("tab_rank.tex", "lrrrrrr", ["Node", "PageRank", "Authority", "Hub", "Degree prest.", "Proximity prest.", "Betweenness"],
          [[name(n) + (" (ext.)" if n in ext else "")] + [col[c][i] for c, _ in meas] for i, n in enumerate(show)])
    inner = e[~e.src_outlet.str.startswith("EXT:") & (e.src_outlet != e.dst_outlet)]
    from_ext = e[e.src_outlet.str.startswith("EXT:")].groupby("dst_outlet")["count"].sum()
    ins, outs = inner.groupby("dst_outlet")["count"].sum(), inner.groupby("src_outlet")["count"].sum()
    rows = []
    for n in out:
        rows.append([name(n), num(rk.n_stories[n]), f(rk.first_share[n]), f(rk.borda[n]), num(outs.get(n, 0)), num(ins.get(n, 0)),
                     num(from_ext.get(n, 0)), f(rk.cdi[n], 3), pct(rk.credit_rate_outlets[n], 1)])
    table("tab_outlets.tex", "lrrrrrrrr", " & & & & \\multicolumn{3}{c}{Tree edges} & & \\\\\n\\cmidrule(lr){5-7}\n"
          "Outlet & Stories & First-share & Borda & out & in & from ext. & CDI & Credits given \\\\", rows)
    cnt = e.set_index(["src_outlet", "dst_outlet"])["count"]
    fl = lambda s, d: num(cnt.get((s, d), 0))  # noqa: E731
    best_news = [n for n in out if n != "vietnamplus"][0]
    M.update(OutletNodes=num(len(rk)), ExtNodes=num(len(ext)), FlowTtxvnVnp=fl("EXT:ttxvn", "vietnamplus"),
             FlowVnpVtv=fl("vietnamplus", "vtv"), FlowVnpVov=fl("vietnamplus", "vov"), FlowVnpDantri=fl("vietnamplus", "dantri"),
             PrTop=f(rk.pagerank.iloc[0], 3), PrTopName=name(rk.index[0]), PrSecond=f(rk.pagerank.iloc[1], 3),
             PrSecondName=name(rk.index[1]), PrNews=f(rk.pagerank[best_news], 3), PrNewsName=name(best_news),
             PrNewsFirst=f(rk.first_share[best_news]), AuthTop=f(rk.authority.max()), AuthTopName=name(rk.authority.idxmax()),
             HubTop=f(rk.hub.max()), HubTopName=name(rk.hub.idxmax()), CdiMin=f(np.floor(rk.cdi.min() * 100) / 100, 2),
             FlowTiepZnews=fl("EXT:tienphong", "znews"))
    news = inner[~inner.src_outlet.isin(["vietnamplus"]) & ~inner.dst_outlet.isin(["vietnamplus"])].nlargest(4, "count")
    M["TopFlows"] = ", ".join(f"{name(r.src_outlet)}$\\to${name(r.dst_outlet)} ({num(r.count)})" for r in
                              news.rename(columns={"count": "count_"}).rename(columns={"count_": "count"}).itertuples(index=False))
    rc = pd.read_csv(os.path.join(a.results, "rank_correlations.csv")).set_index(["a", "b"])
    for k, b in (("First", "first_share"), ("Borda", "borda"), ("Prest", "deg_prestige_w")):
        r = rc.loc[("pagerank", b)]
        M[f"Tau{k}"], M[f"TauP{k}"] = f(r.kendall_tau), (f"={r.kendall_p:.2f}" if r.kendall_p >= 0.005 else "<0.01")

    ce = pd.read_csv(os.path.join(a.results, "community_eval.csv")).set_index("method")
    lbl = {"louvain": "Louvain", "girvan_newman": "Girvan--Newman, best level", "kernighan_lin": "Kernighan--Lin bisection",
           "owner_group (reference)": "Ownership types (reference)"}
    table("tab_comm.tex", "lrrrr", ["Partition", "Communities", "Modularity $Q$", "NMI", "ARI"],
          [[lbl[k], num(ce.n_communities[k]), f(ce.modularity[k], 3), f(ce.nmi_owner_group[k]), f(ce.ari_owner_group[k])] for k in lbl])
    cm = pd.read_csv(os.path.join(a.results, "communities.csv")).set_index("outlet")
    sets = lambda c: "; ".join("\\{" + ", ".join(name(o) for o in g.index) + "\\}" for _, g in cm.groupby(c))  # noqa: E731
    M.update(LouvainSets=sets("louvain"), KlSets=sets("kernighan_lin"), GnSets=sets("girvan_newman"),
             LouvainQ=f(ce.modularity["louvain"], 3), OwnerQ=f(ce.modularity["owner_group (reference)"], 3),
             LouvainNmi=f(ce.nmi_owner_group["louvain"]), LouvainAri=f(ce.ari_owner_group["louvain"]),
             LouvainK=num(ce.n_communities["louvain"]))

    # heat map of flows
    rows_ = ext[:4] + out
    H = np.array([[cnt.get((s, d), 0) if s != d else np.nan for d in out] for s in rows_], float)
    fig, ax = plt.subplots(figsize=(4.5, 3.3))
    ax.imshow(np.log10(H + 1), cmap=CMAP, aspect="auto")
    for i in range(H.shape[0]):
        for j in range(H.shape[1]):
            if not np.isnan(H[i, j]):
                ax.text(j, i, num(H[i, j]), ha="center", va="center", fontsize=6.8,
                        color="white" if np.log10(H[i, j] + 1) > 0.68 * np.nanmax(np.log10(H + 1)) else INK)
    ax.set_xticks(range(len(out)), [name(o) for o in out], rotation=35, ha="right", rotation_mode="anchor", fontsize=7.5)
    ax.set_yticks(range(len(rows_)), [name(o) for o in rows_], fontsize=7.5)
    ax.axhline(3.5, color="white", lw=2.5)
    ax.set(xlabel="receiving outlet $B$", ylabel="source $A$")
    ax.spines[:].set_visible(False)
    ax.tick_params(length=0)
    save(fig, "flows.pdf")

    # network
    core = out + ext[:3]
    ring = [o for o in ("vietnamplus", "znews", "vov", "vtv", "vnexpress", "vietnamnet", "thanhnien", "tuoitre", "dantri")]
    ang = np.radians(130) + np.linspace(0, 2 * np.pi, len(ring), endpoint=False)
    pos = {o: (np.cos(t), np.sin(t)) for o, t in zip(ring, ang)}
    pos.update({x: (-1.75, y) for x, y in zip(ext[:3], (0.9, 0.15, -0.6))})
    ed = e[e.src_outlet.isin(core) & e.dst_outlet.isin(core) & (e.src_outlet != e.dst_outlet)].nlargest(32, "count")
    mx = ed["count"].max()
    size = lambda n: 90 + 9500 * rk.pagerank[n]  # noqa: E731
    fig, ax = plt.subplots(figsize=(4.1, 3.2))
    for r in ed.sort_values("count").itertuples(index=False):
        c = r[ed.columns.get_loc("count")]
        is_ext = r.src_outlet.startswith("EXT:")
        ax.add_patch(FancyArrowPatch(pos[r.src_outlet], pos[r.dst_outlet], arrowstyle="-|>", mutation_scale=5 + 5 * (c / mx) ** 0.5,
                                     lw=0.35 + 5 * (c / mx) ** 0.75, color=ACCENT if is_ext else SLATE, alpha=0.75 if is_ext else 0.5,
                                     connectionstyle="arc3,rad=0.12", shrinkA=size(r.src_outlet) ** 0.5 / 2 + 1,
                                     shrinkB=size(r.dst_outlet) ** 0.5 / 2 + 1, zorder=1))
    fam = {k: i for i, k in enumerate(cm.louvain.value_counts().index)}
    for n in core:
        col_ = SAND if n in ext else [TEAL, SLATE, OCHRE, LTEAL, GREY][fam[cm.louvain[n]] % 5]
        ax.scatter(*pos[n], s=size(n), color=col_, edgecolor=INK if n in ext else "white", lw=0.8, zorder=3)
        x, y = pos[n]
        off = size(n) ** 0.5 / 2 + 4
        if n in ext:
            ax.annotate(name(n), (x, y), xytext=(-off, 0), textcoords="offset points", ha="right", va="center", fontsize=8)
        else:
            ax.annotate(name(n), (x, y), xytext=(off * x, off * y if n != "znews" else -off) if n != "vietnamplus" else (0, off), textcoords="offset points", fontsize=8,
                        ha="center" if abs(x) < 0.3 or n == "vietnamplus" else ("left" if x > 0 else "right"),
                        va="center" if abs(y) < 0.75 else ("bottom" if y > 0 else "top"), zorder=4,
                        bbox=dict(fc="white", ec="none", alpha=0.75, pad=0.6))
    ax.set(xlim=(-2.6, 1.6), ylim=(-1.25, 1.25))
    ax.axis("off")
    save(fig, "network.pdf")


# ------------------------------------------------------------------------------------------------ cascades
def cascades(a, db):
    s = pd.read_csv(os.path.join(a.results, "cascades_summary.csv")).set_index(["group_by", "group"])
    c = pd.read_csv(os.path.join(a.results, "cascades.csv"))
    g = {"All stories": ("all", "all"), "Article origin": ("origin_type", "article"), "External origin": ("origin_type", "external")}
    rows = []
    for k, i in g.items():
        r = s.loc[i]
        rows.append([k, num(r.n_stories), f(r.mean_size, 1), f(r.mean_cascade, 1), f(r.mean_depth_articles), f(r.mean_depth_articles_2plus),
                     pct(r.share_art_edges_credited, 1), f(r.median_t2_h, 1), f(r.median_t3_h, 1), f(r.median_t5_h, 1)])
        t = {"All stories": "All", "Article origin": "Art", "External origin": "Ext"}[k]
        M.update({f"Casc{t}N": num(r.n_stories), f"Casc{t}Size": f(r.mean_size, 1), f"Casc{t}Casc": f(r.mean_cascade, 1),
                  f"Casc{t}Depth": f(r.mean_depth_articles), f"Casc{t}DepthTwo": f(r.mean_depth_articles_2plus),
                  f"Casc{t}Cred": pct(r.share_art_edges_credited, 1), f"Casc{t}TwoH": f(r.median_t2_h, 1),
                  f"Casc{t}ThreeH": f(r.median_t3_h, 1), f"Casc{t}FiveH": f(r.median_t5_h, 1)})
    table("tab_cascades.tex", "lrrrrrrrrr", " & & \\multicolumn{2}{c}{Mean articles} & \\multicolumn{2}{c}{Relay steps} & Credited & "
          "\\multicolumn{3}{c}{Median hours to} \\\\\n\\cmidrule(lr){3-4}\\cmidrule(lr){5-6}\\cmidrule(lr){8-10}\n"
          "Origin & Stories & story & cascade & all & size $\\ge 2$ & art. edges & 2nd & 3rd & 5th outlet \\\\", rows, rules=[0])
    M.update(CascExtShare=pct(len(c[c.origin_type == "external"]) / len(c)), CascSingle=pct((c.cascade_size == 1).mean()),
             CascTen=pct((c.n_articles >= 10).mean(), 1), ViralityMean=f(c.structural_virality.mean()),
             ViralityMax=f(c.structural_virality.max(), 1), CascMax=num(c.cascade_size.max()),
             TtxvnOrigin=pct((c.origin == "EXT:ttxvn").sum() / (c.origin_type == "external").sum()))
    fig, axs = plt.subplots(1, 2, figsize=(6.3, 2.3), gridspec_kw=dict(wspace=0.3))
    for col, lb, color in (("n_articles", "story (all articles)", SLATE), ("cascade_size", "cascade (origin's subtree)", ACCENT)):
        x = np.sort(c[col].to_numpy())
        axs[0].step(x, 1 - np.arange(len(x)) / len(x), where="post", color=color, lw=1.6, label=lb)
    axs[0].set(xscale="log", yscale="log", xlabel="size $x$ (articles)", ylabel="$P(\\mathrm{size}\\geq x)$", title="(a) Size distribution")
    axs[0].set_xticks([1, 2, 5, 10, 20, 50], ["1", "2", "5", "10", "20", "50"])
    axs[0].xaxis.set_minor_locator(matplotlib.ticker.NullLocator())
    axs[0].legend(fontsize=7.5)
    for (o, ls) in (("article", "-"), ("external", "--")):
        for k, color in ((2, LTEAL), (3, TEAL), (5, INK)):
            v = np.sort(c.loc[c.origin_type == o, f"t{k}_h"].dropna().clip(lower=1 / 60))
            axs[1].plot(v, np.arange(1, len(v) + 1) / len(v), color=color, ls=ls, lw=1.3)
    axs[1].set(xscale="log", xlim=(0.05, 80), ylim=(0, 1), xlabel="hours after the first article", ylabel="share of stories",
               title="(b) Time to the $k$-th outlet")
    axs[1].set_xticks([0.1, 1, 10], ["0.1", "1", "10"])
    L = [plt.Line2D([], [], color=x, lw=1.5, label=f"$k={k}$") for k, x in ((2, LTEAL), (3, TEAL), (5, INK))]
    L += [plt.Line2D([], [], color=INK, lw=1.2, ls=x, label=k) for k, x in (("article origin", "-"), ("external origin", "--"))]
    axs[1].legend(handles=L, fontsize=7, loc="upper left", handlelength=1.8, labelspacing=0.3)
    save(fig, "cascades.pdf")

    # one real propagation tree: many outlets, external origin, depth >= 2, one independent report
    k = c[(c.origin == "EXT:ttxvn") & c.n_articles.between(7, 9) & (c.depth_articles >= 2) & (c.art_edges >= 3) & (c.n_independent == 1)
          & (c.n_ext == 1) & (c.span_h <= 30)]
    if k.empty:
        k = c[(c.origin_type == "external") & c.n_articles.between(6, 10) & (c.art_edges >= 2)]
    r = k.sort_values(["n_outlets", "art_edges", "story_id"], ascending=[False, False, True]).iloc[0]
    ed = pd.read_sql("SELECT src_node, dst_node, edge_type, credited FROM edges WHERE story_id=?", db, params=(int(r.story_id),))
    at = pd.read_sql("SELECT a.url, a.outlet, a.published_at FROM stories s JOIN articles a ON a.url=s.url WHERE s.story_id=?", db,
                     params=(int(r.story_id),))
    t = pd.to_datetime(at.published_at, utc=True)
    at["h"] = (t - t.min()).dt.total_seconds() / 3600
    at = at.sort_values("h").reset_index(drop=True)
    lanes = list(dict.fromkeys(at.outlet))
    span = at.h.max()
    xy = {u: (h, -lanes.index(o)) for u, o, h in zip(at.url, at.outlet, at.h)}
    extn = [n for n in ed.dst_node if n.startswith("EXT:")]
    xy.update({n: (-0.1 * span, 1 + i) for i, n in enumerate(extn)})
    root = set(ed[ed.edge_type == "root"].dst_node)
    fig, ax = plt.subplots(figsize=(6.0, 0.27 * (len(lanes) + len(extn)) + 0.6))
    for y in range(len(lanes)):
        ax.axhline(-y, color=SAND, lw=4, zorder=0, solid_capstyle="butt")
    for q in ed[ed.edge_type != "root"].itertuples():
        ax.add_patch(FancyArrowPatch(xy[q.src_node], xy[q.dst_node], arrowstyle="-|>", mutation_scale=9, lw=1.3, shrinkA=6, shrinkB=5.5,
                                     color=ACCENT if q.credited else SLATE, connectionstyle="arc3,rad=0.06", zorder=2))
    for u, (h, y) in xy.items():
        if u.startswith("EXT:"):
            ax.scatter(h, y, s=170, marker="s", color=ACCENT, zorder=3)
            ax.annotate(name(u), (h, y), xytext=(11, 0), textcoords="offset points", ha="left", va="center", fontsize=8.5)
        else:
            ax.scatter(h, y, s=62, color="white" if u in root else TEAL, edgecolor=TEAL, lw=1.6, zorder=3)
    ax.set_yticks([-i for i in range(len(lanes))], [name(o) for o in lanes])
    ax.tick_params(axis="y", length=0)
    ax.set(xlabel="hours after the first article", ylim=(-len(lanes) + 0.5, 0.5 + len(extn)), xlim=(-0.19 * span, 1.04 * span))
    ax.set_xticks([x for x in ax.get_xticks() if 0 <= x <= span])
    ax.spines[["left", "bottom"]].set_visible(False)
    save(fig, "real_tree.pdf")
    M.update(ExArticles=num(r.n_articles), ExOutlets=num(r.n_outlets), ExCasc=num(r.cascade_size), ExDepth=num(r.depth_articles),
             ExExt=name(r.origin))
    print("example story", int(r.story_id), r.n_articles, "articles")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--results", default=os.path.join(ROOT, "data", "results"))
    ap.add_argument("--synth", default=os.path.join(ROOT, "data", "results_synth"))
    ap.add_argument("--gold", default=os.path.join(ROOT, "data", "gold"))
    ap.add_argument("--db", default=os.path.join(ROOT, "data", "news_v2.db"))
    a = ap.parse_args()
    db = sqlite3.connect(f"file:{a.db}?mode=ro", uri=True)
    constants(a)
    corpus(a, db)
    edge_model(a, db)
    noise(a)
    links(a)
    cascades(a, db)
    with open(os.path.join(HERE, "generated", "numbers.tex"), "w", encoding="utf-8") as fh:
        fh.write("% written by make_numbers.py; do not edit\n")
        for k, v in sorted(M.items()):
            assert k.isalpha(), k
            fh.write(f"\\newcommand{{\\N{k}}}{{{v}}}\n")
    print(f"{len(M)} macros")


if __name__ == "__main__":
    main()
