"""The forest's split search is one sweep per feature, and it builds the same trees as before (T0389).

The owner's house, 2026-12-16: with the learned model on, Home Assistant's watchdog restarted it 6 times in 2 hours.
One training on the house's 1318 points took 58 s on a desktop, in pure Python, and each new automatic point started
another. The old split search walked every index again for each candidate threshold, O(n^2) per feature. The sweep
over the sorted values, with running sums, is O(n log n). The trees stay the same: the best split is taken by the
old rule, its exact gain from the old formula, so a test against the old search finds no difference.
"""

from __future__ import annotations

import random
import time

from padspan_engine import random_forest as RF
from padspan_engine.random_forest import MISSING_RSSI, RandomForestLocator, _DecisionTree, _Node


class _OldTree(_DecisionTree):
    """The split search before T0389, kept here as the reference: each threshold re-partitions every index."""

    def _build(self, X, y, indices, depth):
        node = _Node()
        node.indices = indices
        vals = [y[i] for i in indices]
        node.value = sum(vals) / len(vals) if vals else 0.0
        if depth >= self.max_depth or len(indices) < 2 * self.min_leaf:
            return node
        mean = node.value
        var = sum((v - mean) ** 2 for v in vals)
        if var < 1e-10:
            return node
        n_feat = max(1, int(self.n_features * self.max_features))
        feat_candidates = self._rng.sample(range(self.n_features), min(n_feat, self.n_features))
        best_gain, best_feat, best_thresh, best_left, best_right = 0.0, -1, 0.0, [], []
        for f in feat_candidates:
            real_vals = [X[i][f] for i in indices if X[i][f] > MISSING_RSSI + 1]
            if len(real_vals) < self.min_leaf:
                continue
            fvals = sorted(set(X[i][f] for i in indices))
            if len(fvals) < 2:
                continue
            for vi in range(len(fvals) - 1):
                if fvals[vi] <= MISSING_RSSI + 1:
                    continue
                thresh = (fvals[vi] + fvals[vi + 1]) / 2.0
                left_idx = [i for i in indices if X[i][f] <= thresh]
                right_idx = [i for i in indices if X[i][f] > thresh]
                if len(left_idx) < self.min_leaf or len(right_idx) < self.min_leaf:
                    continue
                lvals = [y[i] for i in left_idx]
                rvals = [y[i] for i in right_idx]
                lmean = sum(lvals) / len(lvals)
                rmean = sum(rvals) / len(rvals)
                gain = var - sum((v - lmean) ** 2 for v in lvals) - sum((v - rmean) ** 2 for v in rvals)
                if gain > best_gain:
                    best_gain, best_feat, best_thresh, best_left, best_right = gain, f, thresh, left_idx, right_idx
        if best_feat < 0:
            return node
        node.feature, node.threshold = best_feat, best_thresh
        node.left = self._build(X, y, best_left, depth + 1)
        node.right = self._build(X, y, best_right, depth + 1)
        return node


def _house(n: int, sources: int, seed: int) -> tuple[list[list[float]], list[float]]:
    """Readings like a house's: whole dBm values (many ties), and some receivers that do not hear a point."""
    rng = random.Random(seed)
    X, y = [], []
    for _ in range(n):
        x_m = rng.uniform(0, 20)
        row = []
        for s in range(sources):
            if rng.random() < 0.25:
                row.append(MISSING_RSSI)
            else:
                row.append(float(round(-40 - 2.5 * abs(x_m - 2 * s) + rng.gauss(0, 3))))
        X.append(row)
        y.append(x_m)
    return X, y


def _shape(node):
    if node is None:
        return None
    return (node.feature, node.threshold, sorted(node.indices), round(node.value, 9), _shape(node.left), _shape(node.right))


def test_the_sweep_builds_the_same_trees_as_the_old_search() -> None:
    for seed in range(6):
        X, y = _house(160, 6, seed)
        new, old = _DecisionTree(rng=random.Random(seed)), _OldTree(rng=random.Random(seed))
        new.fit(X, y)
        old.fit(X, y)
        assert _shape(new.root) == _shape(old.root), seed


def _points(n: int, sources: int, seed: int) -> list[dict]:
    X, y = _house(n, sources, seed)
    return [{"x_m": yi, "y_m": 1.0, "room": "A" if yi < 10 else "B", "floor_id": "f",
             "scanner_readings": [{"source": f"s{j}", "mean_rssi": v} for j, v in enumerate(row) if v > MISSING_RSSI]}
            for row, yi in zip(X, y)]


def test_a_house_size_training_takes_seconds_not_a_minute() -> None:
    # 1300 points from 10 receivers, as the owner's house had: 58 s with the old search on a desktop.
    pts = _points(1300, 10, 1)
    rf = RandomForestLocator()
    t0 = time.perf_counter()
    rf.train(pts, frozenset())
    took = time.perf_counter() - t0
    assert rf.is_trained and took < 15, f"{took:.1f} s"


def test_the_forest_predicts_the_same_with_the_sweep() -> None:
    pts = _points(300, 6, 2)
    new = RandomForestLocator()
    new.train(pts, frozenset())
    saved = RF._DecisionTree
    try:
        RF._DecisionTree = _OldTree
        old = RandomForestLocator()
        old.train(pts, frozenset())
    finally:
        RF._DecisionTree = saved
    for p in pts[:40]:
        q = {r["source"]: r["mean_rssi"] for r in p["scanner_readings"]}
        assert new.predict(q) == old.predict(q)
