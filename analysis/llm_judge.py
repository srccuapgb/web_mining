"""LLM judge for article pairs (Phase B, eval agent; decision D4).

Three subcommands:

  export  Write self-contained prompts as JSONL batches (no API call). An LLM agent (or a person)
          reads each record, answers, and writes one JSON line per pair to an answers file.
            python analysis/llm_judge.py export --pairs gold --out data/llm/batch_XX.jsonl --batch-size 25
          --pairs: 'gold' (data/gold/pairs_gold.csv), 'sample:N', 'all', 'ids:1,2,3', or a CSV path with a
          pair_id column (or src_url,dst_url). 'XX' in --out is replaced by 01, 02, ...
          Record: {"pair_id": 17, "prompt": "..."}  (prompt = instructions + few-shot + both articles)
          --shared-instructions writes the instructions once to <out>.instructions.txt and keeps only
          the two articles in each record (smaller batches for subagents).

  import  Parse answers into llm_labels (label vocabulary validated, invalid lines reported).
            python analysis/llm_judge.py import --in 'data/llm/answers_*.jsonl' --model agent:llm-1
          Each line: {"pair_id": 17, "label": "rewrite", "direction_hint": "src_to_dst", "evidence": "..."}
          or {"pair_id": 17, "response": "<raw model text ending with the JSON object>"}.
          --as-agent-labels also writes the labels to `labels` as annotator 'agent:<model>'.

  run     Call the Anthropic API directly. Runs ONLY if ANTHROPIC_API_KEY is set in the environment
          (never read from a file); otherwise exits with a message.
            python analysis/llm_judge.py run --backend anthropic --model claude-opus-5-5 --pairs gold

Answer vocabulary: label in verbatim|near|rewrite|same_event|unrelated;
direction_hint in src_to_dst|dst_to_src|common_source|unclear.
"""
import argparse
import glob
import json
import os
import random
import re
import sys
import time

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from analysis.db import connect  # noqa: E402
from analysis.agreement import LABELS, DIRECTIONS, common_source_tag  # noqa: E402

MAX_WORDS = 1500
GOLD_CSV = os.path.join("data", "gold", "pairs_gold.csv")

INSTRUCTIONS = """You are an expert annotator of Vietnamese online news. You compare two articles from
different outlets. Article A was published first, article B later. Decide whether B was derived from A
(copied, edited or rewritten from it) or is independent coverage. Read both texts fully.

Labels (choose exactly one):
- verbatim: most of B (about half or more of its sentences) is word-for-word identical to A.
- near: an edited copy; several long sentences/paragraphs are identical, but B changed the title,
  cut, added or reordered parts.
- rewrite: few identical sentences, but B clearly follows A's specific content and structure: same order
  of facts, same distinctive details (odd numbers, same quotes, same minor people, same closing) that
  independent reporting would be unlikely to share. Needs positive evidence of dependence.
- same_event: independent coverage of the same event (different sources, angles, quotes or details),
  OR both texts only reproduce the same common source (TTXVN/Vietnamplus wire, a government portal,
  a ministry/police press release, a foreign agency) with no sign that B used A.
- unrelated: different events (only the general topic is similar).
"derived" means verbatim, near or rewrite.

Rules:
1. When unsure between rewrite and same_event, choose same_event. When unsure between verbatim and near,
   choose near. Three or more identical long sentences means at least near.
2. A credit in B such as "Theo <A's outlet>" / "Nguồn: <A's outlet>" plus matching content means derived.
3. Common source: if both articles credit or clearly reproduce the same press release or wire story and the
   overlap is limited to that shared material, label same_event with direction_hint "common_source".
   If B also copies A's own wording or structure (A's own intro, title, additions, mistakes), it is derived
   even when A credits TTXVN; then direction_hint is "src_to_dst".
4. direction_hint: "src_to_dst" (B derives from A), "dst_to_src" (A appears to derive from B, e.g. the
   publish times look wrong), "common_source" (both from a shared source), "unclear" (no dependence or
   cannot tell). For same_event without a shared source and for unrelated, use "unclear".
5. Ignore boilerplate (outlet names, photo captions, "Xem thêm", author lines) when judging overlap.

Answer format: first 1-4 short lines of evidence (shared exact sentences, shared distinctive details,
credits, details found in only one article; you may quote at most 15 words per quote). Then, as the LAST
line, one JSON object on a single line:
{"label": "<label>", "direction_hint": "<direction>", "evidence": "<one-sentence summary>"}"""

FEW_SHOT = [
    {
        "a": ("dantri", "2026-11-18T02:10:00+00:00", "Xe khách lật trên đèo Bảo Lộc, 5 người bị thương",
              "Khoảng 5h sáng 18/11, xe khách 45 chỗ mang biển số Đồng Nai chạy từ TP HCM đi Đà Lạt "
              "bị lật khi qua khúc cua số 7 trên đèo Bảo Lộc. Tài xế Trần Văn Lộc (41 tuổi) cho biết "
              "xe bị mất phanh khi đổ dốc. Năm hành khách bị thương được đưa đến Bệnh viện II Lâm Đồng. "
              "Anh Lê Minh Tú, hành khách ngồi ghế số 12, kể nghe tiếng nổ lớn trước khi xe nghiêng."),
        "b": ("vietnamnet", "2026-11-18T04:40:00+00:00", "Lật xe khách ở đèo Bảo Lộc, tài xế nói xe mất phanh",
              "Rạng sáng 18/11, một xe khách 45 chỗ đi Đà Lạt bị lật tại khúc cua số 7 đèo Bảo Lộc. "
              "Theo tài xế Lộc (41 tuổi), xe mất phanh lúc xuống dốc. Một hành khách ngồi ghế 12 kể "
              "đã nghe một tiếng nổ lớn rồi xe nghiêng hẳn. 5 người bị thương đã được chuyển viện."),
        "answer": "- No long identical sentences, but B reuses A's distinctive details: curve no. 7, driver "
                  "Loc 41, passenger in seat 12 hearing a loud bang.\n- Same order of facts; B adds no own "
                  "source or detail.\n"
                  '{"label": "rewrite", "direction_hint": "src_to_dst", "evidence": "B rephrases A and '
                  'reuses its distinctive details (curve 7, seat 12, driver aged 41) without new sources."}',
    },
    {
        "a": ("vietnamplus", "2026-11-20T01:00:00+00:00", "Thủ tướng chủ trì phiên họp Chính phủ thường kỳ tháng 11",
              "Sáng 20/11, tại trụ sở Chính phủ, Thủ tướng chủ trì phiên họp Chính phủ thường kỳ tháng 11. "
              "Phiên họp đánh giá tình hình kinh tế - xã hội 11 tháng, tăng trưởng tín dụng đạt 14,2%. "
              "Thủ tướng yêu cầu các bộ ngành đẩy mạnh giải ngân vốn đầu tư công. (TTXVN)"),
        "b": ("tuoitre", "2026-11-20T03:30:00+00:00", "Chính phủ họp thường kỳ, bàn giải ngân đầu tư công",
              "Sáng 20/11, Thủ tướng chủ trì phiên họp Chính phủ thường kỳ tháng 11. Theo báo cáo, "
              "tăng trưởng tín dụng đạt 14,2%. Trao đổi với Tuổi Trẻ, một chuyên gia kinh tế cho rằng "
              "điểm nghẽn giải ngân nằm ở khâu giải phóng mặt bằng. Theo TTXVN, Thủ tướng yêu cầu đẩy "
              "mạnh giải ngân vốn đầu tư công."),
        "answer": "- Shared facts (14.2% credit growth, request on public investment) come from the TTXVN "
                  "wire, which both articles credit.\n- B adds its own expert interview; nothing specific to "
                  "A's wording beyond the wire text.\n"
                  '{"label": "same_event", "direction_hint": "common_source", "evidence": "Both reproduce '
                  'the TTXVN report; B adds its own interview and shows no sign of using A."}',
    },
    {
        "a": ("thanhnien", "2026-11-21T07:00:00+00:00", "Giá vàng nhẫn tăng vọt, vượt 150 triệu đồng/lượng",
              "Chiều 21/11, giá vàng nhẫn tại các doanh nghiệp lớn tăng thêm 1,2 triệu đồng mỗi lượng, "
              "lên trên 150 triệu đồng. Chênh lệch giữa giá mua và bán được nới rộng lên 3 triệu đồng. "
              "Nhiều người dân xếp hàng từ sớm tại các cửa hàng trên phố Trần Nhân Tông, Hà Nội."),
        "b": ("znews", "2026-11-21T09:15:00+00:00", "Vàng nhẫn vượt 150 triệu đồng/lượng",
              "Chiều 21/11, giá vàng nhẫn tại các doanh nghiệp lớn tăng thêm 1,2 triệu đồng mỗi lượng, "
              "lên trên 150 triệu đồng. Chênh lệch giữa giá mua và bán được nới rộng lên 3 triệu đồng. "
              "Nhiều người dân xếp hàng từ sớm tại các cửa hàng trên phố Trần Nhân Tông, Hà Nội. "
              "Giới phân tích dự báo giá còn biến động mạnh trong tuần tới."),
        "answer": "- All three sentences of A appear word for word in B; B only changes the title and adds "
                  "one closing sentence.\n"
                  '{"label": "near", "direction_hint": "src_to_dst", "evidence": "B copies A\'s full text '
                  'verbatim with a new title and one added sentence."}',
    },
]


# ---------------------------------------------------------------- prompt building
def truncate_words(text, max_words=MAX_WORDS):
    text = text or ""
    spans = [m.end() for m in re.finditer(r"\S+", text)]
    if len(spans) <= max_words:
        return text
    return text[:spans[max_words - 1]] + " [...truncated]"


def format_article(tag, outlet, published_at, title, body, max_words=MAX_WORDS):
    return (f"### Article {tag}\nOutlet: {outlet}\nPublished (UTC): {published_at or 'unknown'}\n"
            f"Title: {title or ''}\nBody:\n{truncate_words(body, max_words)}\n")


def _example_block():
    parts = ["## Examples (synthetic)"]
    for i, ex in enumerate(FEW_SHOT, 1):
        parts.append(f"--- Example {i} ---")
        parts.append(format_article("A (earlier)", *ex["a"]))
        parts.append(format_article("B (later)", *ex["b"]))
        parts.append(f"Answer:\n{ex['answer']}\n")
    return "\n".join(parts)


def instructions_text():
    return INSTRUCTIONS + "\n\n" + _example_block()


def pair_text(row, max_words=MAX_WORDS):
    return ("## Pair to judge\n"
            + format_article("A (earlier)", row["src_outlet"], row["src_published"], row["src_title"],
                             row["src_body"], max_words)
            + "\n"
            + format_article("B (later)", row["dst_outlet"], row["dst_published"], row["dst_title"],
                             row["dst_body"], max_words)
            + "\nAnswer:")


def build_prompt(row, max_words=MAX_WORDS, with_instructions=True):
    body = pair_text(row, max_words)
    return instructions_text() + "\n\n" + body if with_instructions else body


def load_pair_rows(db, pair_ids):
    if not pair_ids:
        return []
    q = f"""SELECT p.pair_id, p.src_url, p.dst_url,
                   COALESCE(p.src_outlet, a.outlet) AS src_outlet, a.published_at AS src_published,
                   a.title AS src_title, a.body AS src_body,
                   COALESCE(p.dst_outlet, b.outlet) AS dst_outlet, b.published_at AS dst_published,
                   b.title AS dst_title, b.body AS dst_body
            FROM pairs p JOIN articles a ON a.url = p.src_url JOIN articles b ON b.url = p.dst_url
            WHERE p.pair_id IN ({','.join('?' * len(pair_ids))})"""
    cur = db.execute(q, list(pair_ids))
    cols = [c[0] for c in cur.description]
    rows = {r[0]: dict(zip(cols, r)) for r in cur.fetchall()}
    missing = [p for p in pair_ids if p not in rows]
    if missing:
        print(f"warning: {len(missing)} pair_ids without both articles skipped: {missing[:10]}", file=sys.stderr)
    return [rows[p] for p in pair_ids if p in rows]


def select_pair_ids(db, spec, seed=42, gold_csv=GOLD_CSV):
    spec = str(spec)
    if spec == "gold":
        return pd.read_csv(gold_csv).sort_values("order").pair_id.astype(int).tolist()
    if spec == "all":
        return [r[0] for r in db.execute("SELECT pair_id FROM pairs ORDER BY pair_id")]
    if spec.startswith("ids:"):
        return [int(x) for x in spec[4:].split(",") if x.strip()]
    if spec.startswith("sample:"):
        n = int(spec.split(":", 1)[1])
        ids = [r[0] for r in db.execute("SELECT pair_id FROM pairs ORDER BY pair_id")]
        return sorted(random.Random(seed).sample(ids, min(n, len(ids))))
    df = pd.read_csv(spec)
    if "pair_id" in df.columns:
        return df.pair_id.dropna().astype(int).tolist()
    idx = {(s, d): p for p, s, d in db.execute("SELECT pair_id, src_url, dst_url FROM pairs")}
    out = []
    for s, d in zip(df.src_url, df.dst_url):
        p = idx.get((s, d)) or idx.get((d, s))
        if p:
            out.append(p)
    return out


def done_ids(db, model):
    return {r[0] for r in db.execute("SELECT DISTINCT pair_id FROM llm_labels WHERE model=?", (model,))}


# ---------------------------------------------------------------- answer parsing
_LABEL_ALIASES = {
    "verbatim": "verbatim", "copy": "verbatim", "exact_copy": "verbatim",
    "near": "near", "near_copy": "near", "nearcopy": "near", "near_duplicate": "near", "edited_copy": "near",
    "rewrite": "rewrite", "rewritten": "rewrite", "paraphrase": "rewrite",
    "same_event": "same_event", "sameevent": "same_event", "independent": "same_event",
    "unrelated": "unrelated", "different_event": "unrelated",
}
_DIR_ALIASES = {"src_to_dst": "src_to_dst", "a_to_b": "src_to_dst", "dst_to_src": "dst_to_src",
                "b_to_a": "dst_to_src", "common_source": "common_source", "common": "common_source",
                "unclear": "unclear", "none": "unclear", "unknown": "unclear", "": "unclear"}


def _key(x):
    return re.sub(r"[\s\-]+", "_", str(x or "").strip().lower())


def normalize_label(x):
    return _LABEL_ALIASES.get(_key(x))


def normalize_direction(x):
    return _DIR_ALIASES.get(_key(x))


def extract_json(text):
    """Last top-level {...} object in a model response that parses as JSON."""
    text = str(text or "")
    ends = [i for i, c in enumerate(text) if c == "}"]
    for end in reversed(ends):
        depth = 0
        for start in range(end, -1, -1):
            if text[start] == "}":
                depth += 1
            elif text[start] == "{":
                depth -= 1
                if depth == 0:
                    try:
                        obj = json.loads(text[start:end + 1])
                        if isinstance(obj, dict):
                            return obj
                    except json.JSONDecodeError:
                        pass
                    break
    return None


def validate_answer(rec):
    """Return (clean dict, None) or (None, error message)."""
    if not isinstance(rec, dict):
        return None, "not a JSON object"
    try:
        pid = int(rec.get("pair_id"))
    except (TypeError, ValueError):
        return None, "missing/invalid pair_id"
    ans = rec
    if "label" not in rec:
        raw = rec.get("response") or rec.get("output") or rec.get("text") or rec.get("answer")
        ans = extract_json(raw) if isinstance(raw, str) else (raw if isinstance(raw, dict) else None)
        if ans is None:
            return None, f"pair {pid}: no JSON answer found"
    label = normalize_label(ans.get("label"))
    if label is None:
        return None, f"pair {pid}: invalid label {ans.get('label')!r} (allowed: {', '.join(LABELS)})"
    direction = normalize_direction(ans.get("direction_hint", "unclear"))
    if direction is None:
        return None, f"pair {pid}: invalid direction_hint {ans.get('direction_hint')!r} (allowed: {', '.join(DIRECTIONS)})"
    return {"pair_id": pid, "label": label, "direction_hint": direction,
            "evidence": str(ans.get("evidence") or "")[:2000]}, None


def store_answers(db, answers, model, as_agent_labels=False):
    """answers: list of (clean dict, raw record). Replaces earlier rows of the same model."""
    known = {r[0] for r in db.execute("SELECT pair_id FROM pairs")}
    ok = [(a, raw) for a, raw in answers if a["pair_id"] in known]
    unknown = [a["pair_id"] for a, _ in answers if a["pair_id"] not in known]
    db.executemany("DELETE FROM llm_labels WHERE model=? AND pair_id=?", [(model, a["pair_id"]) for a, _ in ok])
    db.executemany(
        "INSERT INTO llm_labels(pair_id, model, label, direction_hint, evidence, raw_json) VALUES (?,?,?,?,?,?)",
        [(a["pair_id"], model, a["label"], a["direction_hint"], a["evidence"],
          json.dumps(raw, ensure_ascii=False)) for a, raw in ok])
    if as_agent_labels:
        ann = model if model.startswith("agent:") else f"agent:{model}"
        now = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())
        db.executemany("DELETE FROM labels WHERE annotator=? AND pair_id=?", [(ann, a["pair_id"]) for a, _ in ok])
        db.executemany(
            "INSERT INTO labels(pair_id, annotator, label, created_at, note) VALUES (?,?,?,?,?)",
            [(a["pair_id"], ann, a["label"], now,
              (common_source_tag() + " " if a["direction_hint"] == "common_source" else "")
              + f"llm direction={a['direction_hint']}") for a, _ in ok])
    db.commit()
    return len(ok), unknown


# ---------------------------------------------------------------- commands
def _batch_paths(out, n_batches, start=1):
    if "XX" in out:
        return [out.replace("XX", f"{start + i:02d}") for i in range(n_batches)]
    if n_batches == 1:
        return [out]
    root, ext = os.path.splitext(out)
    return [f"{root}_{start + i:02d}{ext or '.jsonl'}" for i in range(n_batches)]


def export(db, pair_ids, out, batch_size=25, max_words=MAX_WORDS, shared_instructions=False, start=1):
    rows = load_pair_rows(db, pair_ids)
    batches = [rows[i:i + batch_size] for i in range(0, len(rows), batch_size)] or []
    paths = _batch_paths(out, len(batches), start)
    for path, batch in zip(paths, batches):
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            for r in batch:
                rec = {"pair_id": int(r["pair_id"]),
                       "prompt": build_prompt(r, max_words, with_instructions=not shared_instructions)}
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    if shared_instructions and paths:
        ipath = re.sub(r"(_?XX)?(\.jsonl)?$", "", out) + ".instructions.txt"
        with open(ipath, "w", encoding="utf-8") as f:
            f.write(instructions_text())
        print("instructions ->", ipath)
    return paths


def read_answers(paths):
    answers, errors = [], []
    for path in paths:
        with open(path, encoding="utf-8") as f:
            for ln, line in enumerate(f, 1):
                line = line.strip()
                if not line:
                    continue
                try:
                    raw = json.loads(line)
                except json.JSONDecodeError as e:
                    errors.append(f"{path}:{ln}: bad JSON ({e.msg})")
                    continue
                clean, err = validate_answer(raw)
                if err:
                    errors.append(f"{path}:{ln}: {err}")
                else:
                    answers.append((clean, raw))
    return answers, errors


def cmd_export(args, db):
    ids = select_pair_ids(db, args.pairs, args.seed, args.gold_csv)
    if args.skip_done:
        done = done_ids(db, args.skip_done)
        ids = [p for p in ids if p not in done]
    if args.limit:
        ids = ids[:args.limit]
    paths = export(db, ids, args.out, args.batch_size, args.max_words, args.shared_instructions, args.start)
    print(f"{len(ids)} pairs -> {len(paths)} batch file(s)")
    for p in paths:
        print("  ", p)


def cmd_import(args, db):
    paths = sorted(glob.glob(args.inp)) or ([args.inp] if os.path.exists(args.inp) else [])
    if not paths:
        raise SystemExit(f"no answer files match {args.inp}")
    answers, errors = read_answers(paths)
    n, unknown = store_answers(db, answers, args.model, args.as_agent_labels)
    print(f"{n} answers stored in llm_labels (model={args.model}); "
          f"{len(errors)} invalid; {len(unknown)} unknown pair_id")
    for e in errors[:50]:
        print("  invalid:", e)
    if unknown:
        print("  unknown pair_ids:", unknown[:20])
    if errors and args.strict:
        sys.exit(1)


def cmd_run(args, db):
    if args.backend != "anthropic":
        raise SystemExit(f"unknown backend {args.backend}")
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise SystemExit("ANTHROPIC_API_KEY is not set. The 'run' backend calls a paid API and only runs when "
                         "you export the key yourself. Without a key use 'export' + 'import' (decision D4).")
    try:
        import anthropic
    except ImportError:
        raise SystemExit("the 'anthropic' package is not installed: .venv/bin/pip install anthropic")
    client = anthropic.Anthropic()
    ids = select_pair_ids(db, args.pairs, args.seed, args.gold_csv)
    done = done_ids(db, args.model)
    ids = [p for p in ids if p not in done][: args.limit or None]
    rows = load_pair_rows(db, ids)
    print(f"{len(rows)} pairs to judge with {args.model}")
    system = instructions_text()
    for i, r in enumerate(rows, 1):
        kwargs = dict(model=args.model, max_tokens=4000, system=system,
                      output_config={"effort": args.effort},
                      messages=[{"role": "user", "content": pair_text(r, args.max_words)}])
        try:
            if args.fallback:
                resp = client.beta.messages.create(betas=["server-side-fallback-2026-07-01"],
                                                   fallbacks="default", **kwargs)
            else:
                resp = client.messages.create(**kwargs)
        except anthropic.RateLimitError:
            print("rate limited after retries; stopping (rerun to continue)")
            break
        except anthropic.APIStatusError as e:
            print(f"pair {r['pair_id']}: API error {e.status_code}: {e.message}")
            continue
        except anthropic.APIConnectionError:
            print("network error; stopping (rerun to continue)")
            break
        if resp.stop_reason == "refusal":
            print(f"pair {r['pair_id']}: refused")
            continue
        text = "".join(b.text for b in resp.content if b.type == "text")
        clean, err = validate_answer({"pair_id": r["pair_id"], "response": text})
        if err:
            print("  invalid:", err)
            continue
        store_answers(db, [(clean, {"pair_id": r["pair_id"], "response": text})], args.model,
                      args.as_agent_labels)
        print(f"[{i}/{len(rows)}] pair {r['pair_id']}: {clean['label']} ({clean['direction_hint']})")
        time.sleep(args.sleep)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=None)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def pair_args(p):
        p.add_argument("--pairs", default="gold", help="gold | sample:N | all | ids:1,2 | path.csv")
        p.add_argument("--gold-csv", default=GOLD_CSV)
        p.add_argument("--seed", type=int, default=42)
        p.add_argument("--limit", type=int, default=0)
        p.add_argument("--max-words", type=int, default=MAX_WORDS)

    e = sub.add_parser("export")
    pair_args(e)
    e.add_argument("--out", default=os.path.join("data", "llm", "batch_XX.jsonl"))
    e.add_argument("--batch-size", type=int, default=25)
    e.add_argument("--start", type=int, default=1, help="first batch number")
    e.add_argument("--skip-done", default="", metavar="MODEL", help="skip pairs already in llm_labels for MODEL")
    e.add_argument("--shared-instructions", action="store_true")
    i = sub.add_parser("import")
    i.add_argument("--in", dest="inp", required=True, help="answers JSONL path or glob")
    i.add_argument("--model", required=True)
    i.add_argument("--as-agent-labels", action="store_true", help="also write labels as agent:<model>")
    i.add_argument("--strict", action="store_true", help="exit 1 if any line is invalid")
    r = sub.add_parser("run")
    pair_args(r)
    r.add_argument("--backend", default="anthropic")
    r.add_argument("--model", default="claude-opus-5-5")
    r.add_argument("--effort", default="low", choices=["low", "medium", "high", "xhigh", "max"])
    r.add_argument("--no-fallback", dest="fallback", action="store_false",
                   help="do not use server-side refusal fallback")
    r.add_argument("--sleep", type=float, default=0.0)
    r.add_argument("--as-agent-labels", action="store_true")
    args = ap.parse_args(argv)
    if args.cmd == "run" and not os.environ.get("ANTHROPIC_API_KEY"):
        cmd_run(args, None)  # exits with the message before touching the database
    db = connect(args.db)
    {"export": cmd_export, "import": cmd_import, "run": cmd_run}[args.cmd](args, db)


if __name__ == "__main__":
    main()
