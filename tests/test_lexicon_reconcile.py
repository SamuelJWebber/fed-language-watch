"""Permutation checks in the lexicon reconciliation must not depend on
float rounding (and so on the Python version)."""
from fractions import Fraction
from pathlib import Path

from fedwatch import lexicon_reconcile as lr

REPO = Path(__file__).resolve().parents[1]


def _exact_r_squared(xs, ys):
    xs = [Fraction(str(x)) for x in xs]
    ys = [Fraction(str(y)) for y in ys]
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    cov = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    vx = sum((x - mx) ** 2 for x in xs)
    vy = sum((y - my) ** 2 for y in ys)
    return cov * cov / (vx * vy)


def test_mathematical_tie_counts_as_at_least_as_extreme():
    # A shuffle with exactly the observed |r|. In floating point it comes
    # out one or two units in the last place smaller on some Python
    # versions, which a bare >= would not count.
    xs = [1, -2, 2, 1, 0]
    observed = [1.5, -4.2, -6.2, -6.3, 2.3]
    shuffled = [-4.2, 1.5, 2.3, -6.2, -6.3]
    assert _exact_r_squared(xs, shuffled) == _exact_r_squared(xs, observed)
    assert lr.at_least_as_extreme(lr.raw_pearson(xs, shuffled),
                                  lr.raw_pearson(xs, observed))


def test_clearly_smaller_statistic_is_not_counted():
    assert not lr.at_least_as_extreme(0.30, 0.31)
    assert lr.at_least_as_extreme(-0.40, 0.31)  # two-sided


def test_reconciliation_reproduces_committed_file(tmp_path):
    lr.run_offline(REPO / "results", tmp_path)
    name = "lexicon_reconciliation_2026-11-26.json"
    assert (tmp_path / name).read_bytes() == (REPO / "results" / name).read_bytes()
