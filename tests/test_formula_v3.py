"""Formula v3 / v5 options: pooled re-read turns net of the natural rate, natural-rate prior, growth shrink."""
import json

from optlimit.controller import ControllerConfig, LimitController


def _ctl(tmp_path=None, **kw):
    base = dict(mode="formula", Lp=5000, L0_mode="fixed", L0_fixed=12000, alpha=5, beta=20, m=1, summary_out=6000,
                g_prior=1500, reread_charge=True, reread_productive=True, reread_pool=True, reread_mix=True,
                reread_natural_segment=10, reread_natural_rate=0.25, reread_natural_weight=50, reread_turns=8,
                reread_prior_weight=2)
    base.update(kw)
    return LimitController(ControllerConfig(**base))


def test_natural_rate_is_measured_and_pooled_over_sessions():
    ctl = _ctl()
    assert ctl.natural_rate() == 0.25                      # prior only
    ctl.note_natural("a", 10, 100)
    ctl.note_natural("b", 20, 50)
    assert abs(ctl.natural_rate() - (50 * 0.25 + 30) / (50 + 150)) < 1e-9


def test_pooled_reread_turns_use_the_mix_formula():
    ctl = _ctl(reread_natural_segment=0, reread_natural_rate=0.2)      # rho fixed at 0.2
    ctl.note_reread("a", 20, 1e5, 50)
    ctl.note_reread("b", 10, 1e5, 30)
    r, n = ctl.pooled_reread_turns()
    net = (30 - 0.2 * 80) / (1 - 0.2)                                  # r = (n - rho K) / (1 - rho), summed
    assert n == 2 and abs(r - (2 * 8 + net) / (2 + 2)) < 1e-9
    # every session of the controller sees the same count
    assert ctl.reread_turns_hat(ctl.session("c"))[0] == r


def test_pool_file_is_shared_between_controllers(tmp_path):
    f = str(tmp_path / "pool.json")
    a = _ctl(reread_pool_file=f)
    a.note_reread("a", 20, 1e5, 50)
    b = _ctl(reread_pool_file=f)
    assert b.pooled_reread_turns() == a.pooled_reread_turns()
    assert json.load(open(f))


def test_natural_rate_prior_scales_the_prior_turns():
    ctl = _ctl(reread_turns_per_natural=41)
    assert abs(ctl.prior_reread_turns() - 41 * 0.25) < 1e-9
    ctl.note_natural("a", 5, 100)
    assert abs(ctl.prior_reread_turns() - 41 * ctl.natural_rate()) < 1e-9


def test_more_reread_turns_raise_the_limit():
    lo, hi = _ctl(reread_turns=4, reread_pool=False), _ctl(reread_turns=20, reread_pool=False)
    lims = []
    for ctl in (lo, hi):
        p = 12000
        for _ in range(12):
            p += 1500
            d = ctl.on_prompt("s", "main", p, cached=p - 1500)
        lims.append(d.limit)
    assert lims[0] < lims[1]


def test_growth_shrink_without_pairs_changes_nothing():
    a, b = _ctl(), _ctl(g_shrink_weight=10)
    for ctl in (a, b):
        p = 12000
        for _ in range(12):
            p += 1500
            d = ctl.on_prompt("s", "main", p, cached=p - 1500)
        ctl.last = d.limit
    assert a.last == b.last
