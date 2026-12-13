"""Tests for analysis/gold_eval.py helpers and the story-origin vote used for evaluation."""
import os
import sys

import numpy as np
import pytest

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "analysis"))
import build_trees as bt  # noqa: E402
import db as dbm  # noqa: E402
from analysis.gold_eval import fleiss_kappa, prf  # noqa: E402


def test_fleiss_kappa():
    assert fleiss_kappa([[3, 0], [0, 3], [3, 0]]) == pytest.approx(1.0)
    assert fleiss_kappa([[2, 1], [1, 2]]) < 0                 # worse than chance


def test_weighted_prf():
    y, pred = np.array([1, 0, 1]), np.array([1, 1, 0])
    assert prf(y, pred, np.ones(3)) == pytest.approx((0.5, 0.5, 0.5))
    assert prf(y, pred, np.array([3.0, 1.0, 1.0]))[:2] == pytest.approx((0.75, 0.75))


def test_origin_votes_need_a_majority_and_skip_unclear(tmp_path):
    db = dbm.connect(str(tmp_path / "x.db"))
    rows = [(1, "human:a", "EXT:x"), (1, "human:b", "EXT:x"), (1, "human:c", "unclear"),
            (2, "human:a", "unclear"), (2, "human:b", "unclear"), (2, "human:c", "EXT:x"),
            (3, "human:a", "EXT:x"), (3, "human:b", "EXT:y"), (3, "human:c", "unclear"),
            (4, "human:a", "http://u"), (4, "agent:z", "EXT:x")]
    db.executemany("INSERT INTO story_origin(story_id, annotator, origin) VALUES (?,?,?)", rows)
    db.commit()
    assert bt.load_labels(db, ["human:*"]) == {1: "EXT:x", 4: "http://u"}
