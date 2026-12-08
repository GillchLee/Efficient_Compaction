from optlimit.controller import ControllerConfig, LimitController
from optlimit.estimator import GEstimator
from optlimit import cost_model as cm


def test_g_estimator_shrinks_to_prior_then_data():
    g = GEstimator(prior=1000, prior_weight=2)
    assert g.value == 1000
    for _ in range(20):
        g.add(2000)
    assert 1900 < g.value < 2000
    g.add(10 ** 6)  # clipped
    assert g.value < 3000


def test_controller_formula_triggers_and_tracks_windows():
    cfg = ControllerConfig(reread_cost=False, mode="formula", Lp=8300, alpha=12.5, g_prior=1400, g_prior_weight=1, min_window_turns=2)
    ctl = LimitController(cfg)
    key = "s"
    P = 900.0
    d = ctl.on_prompt(key, "main", P)
    assert d.L0 == 900 and not d.compact_now and d.limit is not None
    expect = cm.best_threshold(cm.Params(L0=900, Lp=8300, g=1400, alpha=12.5))
    assert abs(d.limit - expect) < 1
    fired = None
    for t in range(200):
        P += 1400
        d = ctl.on_prompt(key, "main", P)
        if d.compact_now:
            fired = (t, P, d.limit)
            break
    assert fired is not None
    assert fired[1] + 1400 >= fired[2] > fired[1]
    # harness compacts: summary call then a small prompt -> new window, g unaffected by the drop
    ctl.note_kind(key, "summary")
    d = ctl.on_prompt(key, "summary", P)
    assert d.reason == "summary"
    d = ctl.on_prompt(key, "main", 9000.0)
    assert d.window_start and d.window_idx == 1
    s = ctl.session(key)
    assert s.n_compactions == 1 and not s.pending_compact
    assert abs(s.g.value - 1400) < 1


def test_boundary_detected_from_prompt_drop_without_hint():
    ctl = LimitController(ControllerConfig(reread_cost=False, mode="off", g_prior=1000))
    for P in (1000, 2000, 3000, 30000, 31000):
        ctl.on_prompt("k", "main", float(P))
    d = ctl.on_prompt("k", "main", 9000.0)
    assert d.window_start


def test_no_prior_waits_for_first_growth_then_uses_observed_mean():
    ctl = LimitController(ControllerConfig(reread_cost=False, mode="formula", Lp=4400, alpha=10, beta=50, m=2, summary_out=4200,
                                           g_prior=5000, g_prior_weight=0, min_window_turns=2))
    d = ctl.on_prompt("k", "main", 1300.0)
    assert d.limit is None and d.reason == "no_g" and not d.compact_now
    d = ctl.on_prompt("k", "main", 2000.0)          # first observed increment: 700
    assert d.limit is not None and abs(d.g_hat - 700) < 1e-6
    expect = cm.best_threshold(cm.Params(L0=1300, Lp=4400, g=700, alpha=10, beta=50, m=2, summary_out=4200))
    assert abs(d.limit - expect) < 1
    P, fired = 2000.0, None
    for t in range(500):
        P += 700
        d = ctl.on_prompt("k", "main", P)
        if d.compact_now:
            fired = (P, d.limit)
            break
    assert fired is not None and fired[0] + 700 >= fired[1] > fired[0] - 700


def test_fixed_mode_lookahead():
    ctl = LimitController(ControllerConfig(reread_cost=False, mode="fixed", fixed_limit=20000, Lp=1000, g_prior=1000, g_prior_weight=1000,
                                           lookahead=1.0))
    ctl.on_prompt("k", "main", 500.0)
    assert not ctl.on_prompt("k", "main", 18500.0).compact_now
    assert ctl.on_prompt("k", "main", 19100.0).compact_now


def test_update_prices_moves_the_limit_and_is_recorded():
    cfg = ControllerConfig(reread_cost=False, mode="formula", Lp=3203, L0_mode="fixed", L0_fixed=1258, alpha=10, beta=50,
                           m=2.178, gamma=1.508, summary_out=4242, g_prior=717, g_prior_weight=5)
    ctl = LimitController(cfg)
    d1 = ctl.on_prompt("s", "main", 2000.0)
    assert d1.alpha == 10 and d1.beta == 50
    ctl.update_prices(25, 100, note="sonnet-5-5 ratios")
    d2 = ctl.on_prompt("s", "main", 2700.0)
    assert d2.alpha == 25 and d2.beta == 100
    # higher write/output premiums make each compaction dearer -> larger window
    assert d2.limit > d1.limit * 1.2
    assert ctl.price_updates[-1]["note"] == "sonnet-5-5 ratios"
    # gamma follows alpha only when learned from an uncached fraction; fixed otherwise
    assert d2.gamma == 1.508


def test_learned_terms_track_observed_compactions():
    base = dict(mode="formula", Lp=3203, L0_mode="fixed", L0_fixed=1258, alpha=10, beta=50,
                m=2.178, gamma=1.508, summary_out=4242, g_prior=717, g_prior_weight=5, learn_weight=1.0, learn_recent=0)
    fixed = LimitController(ControllerConfig(reread_cost=False, **base))
    learn = LimitController(ControllerConfig(reread_cost=False, **base, learn_lp=True, learn_summary_out=True, learn_gamma=True))
    for ctl in (fixed, learn):
        P = 2000.0
        ctl.on_prompt("s", "main", P)
        for _ in range(3):
            # run a window up to the limit, then a compaction whose hand-off is 10K (not 3.2K)
            for _ in range(200):
                P += 800
                d = ctl.on_prompt("s", "main", P)
                if d.compact_now:
                    break
            # summary calls: 2.178 reads of ~P, half of it uncached, 9000 output tokens
            ctl.note_summary_usage("s", prompt=2.178 * P, cached=0.5 * 2.178 * P, completion=9000)
            ctl.note_kind("s", "summary")
            P = 1258 + 10000
            d = ctl.on_prompt("s", "main", P, cached=1258)
            assert d.window_start
    df, dl = fixed.session("s").last_decision, learn.session("s").last_decision
    assert df.Lp == 3203 and df.summary_out == 4242 and df.gamma == 1.508
    assert 8000 < dl.Lp < 10000 and 7500 < dl.summary_out < 9000
    assert abs(dl.gamma - (1 + 9 * ((0.0564 + 3 * 0.5) / 4))) < 0.05   # prior uncached 5.6% w=1, then 3 x 50%
    assert dl.limit > df.limit * 1.3


def test_reacquisition_floor_raises_small_windows():
    base = dict(mode="formula", Lp=3203, L0_mode="fixed", L0_fixed=1258, alpha=1.5, beta=2.5,
                m=2.178, gamma=1.03, summary_out=4242, g_prior=1000, g_prior_weight=5)
    plain = LimitController(ControllerConfig(reread_cost=False, **base)).on_prompt("s", "main", 2000.0)
    floored = LimitController(ControllerConfig(reread_cost=False, **base, reacq_turns=1.5, reacq_eps=0.1)).on_prompt("s", "main", 2000.0)
    # cheap prices (GLM-like) give a ~10K window; 1.5 re-acquired turns per compaction at <=10% => K >= 15
    assert plain.limit < 1258 + 3203 + 1000 * 14
    assert floored.limit >= 1258 + 3203 + 1000 * 14 and floored.reason == "floor_min_window"
    # at Luna prices the charge for re-acquired turns moves L* up a little but the floor does not bind
    luna = dict(base, alpha=10, beta=50, gamma=1.508)
    a = LimitController(ControllerConfig(reread_cost=False, **luna)).on_prompt("s", "main", 2000.0)
    b = LimitController(ControllerConfig(reread_cost=False, **luna, reacq_turns=1.5)).on_prompt("s", "main", 2000.0)
    assert b.reason == "formula" and 1.02 < b.limit / a.limit < 1.2


def _run(cfg, incs, P0=2000.0):
    """Feed a prompt sequence; return the turn indices at which the controller fired."""
    ctl = LimitController(cfg)
    fired = []
    P = P0
    ctl.on_prompt("s", "main", P)
    boundary = False
    for t, inc in enumerate(incs, start=1):
        P += inc
        d = ctl.on_prompt("s", "main", P, window_start_hint=boundary)
        boundary = False
        if d.compact_now:
            fired.append(t)
            ctl.note_kind("s", "summary")
            P = 1258 + 3203
            d = ctl.on_prompt("s", "main", P, cached=1258)
            assert d.window_start
    return fired


def test_balance_rule_matches_formula_for_constant_growth_and_reacts_to_bursts():
    base = dict(Lp=3203, L0_mode="fixed", L0_fixed=1258, alpha=10, beta=50, m=2.178, gamma=1.508,
                summary_out=4242, g_prior=1000, g_prior_weight=1000, lookahead=1)
    const = [1000.0] * 120
    f_fired = _run(ControllerConfig(reread_cost=False, mode="formula", **base), const)
    b_fired = _run(ControllerConfig(reread_cost=False, mode="balance", **base), const)
    assert len(f_fired) >= 2 and len(b_fired) >= 2
    # same window length (+-1 turn) once both start from L0 + Lp: the balance rule reproduces
    # the closed-form optimum (the very first window starts lower, so compare the second)
    assert abs((f_fired[1] - f_fired[0]) - (b_fired[1] - b_fired[0])) <= 1
    # bursty growth: a 15K tool output early in the window. The level rule (formula) fires as
    # soon as the prompt passes L*, i.e. right after the burst; the balance rule waits until
    # the rent actually paid for re-reading it reaches C (DTAP: no bet on the future, 2-competitive)
    burst = [1000.0] * 3 + [15000.0] + [1000.0] * 116
    f_b = _run(ControllerConfig(reread_cost=False, mode="formula", **base), burst)
    b_b = _run(ControllerConfig(reread_cost=False, mode="balance", **base), burst)
    assert f_b[0] < b_b[0] < f_fired[0]
    # the decision record carries rent and C
    ctl = LimitController(ControllerConfig(reread_cost=False, mode="balance", **base))
    ctl.on_prompt("s", "main", 2000.0)
    d = ctl.on_prompt("s", "main", 3000.0)
    assert d.rent == 1000.0 and d.C is not None and d.C > 200000 and d.reason == "balance_ref"


def test_formula_base_window_start_shifts_limit_to_realized_start():
    base = dict(Lp=3203, L0_mode="fixed", L0_fixed=1258, alpha=10, beta=50, m=2.178, gamma=1.508,
                summary_out=4242, g_prior=1000, g_prior_weight=1000, lookahead=0)
    model = LimitController(ControllerConfig(reread_cost=False, mode="formula", **base))
    real = LimitController(ControllerConfig(reread_cost=False, mode="formula", formula_base="window_start", **base))
    # first window starts at 2K (no hand-off): same K*, limit lower by (L0 + Lp) - 2K
    dm = model.on_prompt("s", "main", 2000.0)
    dr = real.on_prompt("s", "main", 2000.0)
    assert abs((dm.limit - dr.limit) - (1258 + 3203 - 2000)) < 1e-6 and dr.reason.endswith("_ws")
    # a window that restarts at a 37K prompt (huge hand-off): the realized base raises L* by
    # 37K - (L0 + Lp) instead of firing after a couple of turns
    for ctl in (model, real):
        ctl.note_kind("s", "summary")
        ctl.on_prompt("s", "main", 37000.0, cached=1258.0)
    dm = model.on_prompt("s", "main", 38000.0)
    dr = real.on_prompt("s", "main", 38000.0)
    assert abs((dr.limit - dm.limit) - (37000 - (1258 + 3203))) < 1e-6
    assert dr.limit > 55000 and not dr.compact_now


def test_balance_hard_cap_fires_before_rent_reaches_C():
    base = dict(Lp=3203, L0_mode="fixed", L0_fixed=1258, alpha=10, beta=50, m=2.178, gamma=1.508,
                summary_out=4242, g_prior=1000, g_prior_weight=1000, lookahead=0)
    ctl = LimitController(ControllerConfig(reread_cost=False, mode="balance", hard_cap=20000, **base))
    fired = None
    p = 4461.0
    for t in range(60):
        d = ctl.on_prompt("s", "main", p)
        if d.compact_now:
            fired = (t, p, d.reason, d.rent, d.C)
            break
        p += 1000.0
    assert fired is not None and fired[2] == "hard_cap" and fired[1] >= 20000 and fired[3] < fired[4]


def test_rent_base_handoff_ignores_growth_below_L0_plus_Lp_in_first_window():
    base = dict(Lp=3203, L0_mode="fixed", L0_fixed=1258, alpha=10, beta=50, m=2.178, gamma=1.508,
                summary_out=4242, g_prior=1000, g_prior_weight=1000, lookahead=0)
    ws = LimitController(ControllerConfig(reread_cost=False, mode="balance", **base))
    ho = LimitController(ControllerConfig(reread_cost=False, mode="balance", rent_base="handoff", **base))
    for ctl in (ws, ho):
        ctl.on_prompt("s", "main", 2000.0)
    d_ws = ws.on_prompt("s", "main", 5000.0)
    d_ho = ho.on_prompt("s", "main", 5000.0)
    assert d_ws.rent == 3000.0
    assert d_ho.rent == 5000.0 - (1258 + 3203)


def test_learning_drops_the_prior_after_the_first_compaction_by_default():
    base = dict(mode="formula", Lp=2900, L0_mode="fixed", L0_fixed=12000, alpha=10, beta=50, m=1, gamma=1.0,
                summary_out=4500, g_prior=870, learn_lp=True, learn_summary_out=True, learn_gamma=True)
    recent = LimitController(ControllerConfig(reread_cost=False, **base))                      # default: learn_recent = 3
    shrunk = LimitController(ControllerConfig(reread_cost=False, **base, learn_recent=0))      # previous rule, prior weight 2
    assert recent.cfg.learn_recent == 3
    for ctl in (recent, shrunk):
        s = ctl.session("s")
        assert ctl.summary_out(s) == 4500 and ctl.Lp(s) == 2900
        s.so_obs.append(1300.0)
        s.lp_obs.append(1300.0)
    assert recent.summary_out(recent.session("s")) == 1300 and recent.Lp(recent.session("s")) == 1300
    assert abs(shrunk.summary_out(shrunk.session("s")) - (2 * 4500 + 1300) / 3) < 1e-6
    # only the last three observations count
    recent.session("s").so_obs.extend([1000.0, 2000.0, 3000.0])
    assert recent.summary_out(recent.session("s")) == 2000


# ------------------------------------------------------------ calibrated re-read options (2026-11-30)
import pytest  # noqa: E402

from optlimit.controller import config_from_spec  # noqa: E402


def test_reread_option_validation_and_defaults():
    c = ControllerConfig()
    assert (c.reread_rule, c.reread_scan, c.reread_agg) == ("file", "first", "mean")
    assert (c.reread_natural_rate, c.reread_prior_weight, c.reread_recent) == (0.0, 1.0, 0)
    assert ControllerConfig(reread_rule="broad").reread_rule == "broad"
    for bad in ({"reread_rule": "wide"}, {"reread_scan": "some"}, {"reread_agg": "median"}):
        with pytest.raises(ValueError):
            ControllerConfig(**bad)


def test_reread_agg_max_and_recent():
    ctl = LimitController(ControllerConfig(reread_turns=3.5, learn_recent=3, reread_agg="max"))
    s = ctl.session("s")
    assert ctl.reread_turns_hat(s) == (3.5, 0)
    for n in (2, 5, 1, 1):
        ctl.note_reread("s", n, 1000.0 * n)
    assert ctl.reread_turns_hat(s) == (5.0, 3)                 # max of the last 3 windows and the prior
    ctl.cfg.reread_prior_weight = 0.0
    ctl.cfg.reread_recent = 1
    assert ctl.reread_turns_hat(s) == (1.0, 1)                 # last window only, no prior floor
    ctl.cfg.reread_recent = 2
    assert ctl.reread_turns_hat(s) == (1.0, 2)
    ctl.cfg.reread_prior_weight = 1.0
    assert ctl.reread_turns_hat(s) == (3.5, 2)                 # the prior is a floor
    ctl.cfg.reread_agg = "mean"
    assert ctl.reread_turns_hat(s) == (pytest.approx((3.5 + 2) / 3), 2)
    ctl.cfg.reread_prior_weight = 2.0
    assert ctl.reread_turns_hat(s)[0] == pytest.approx((7 + 2) / 4)


def test_reread_agg_max_in_the_cost_term():
    ctl = LimitController(ControllerConfig(reread_turns=0.0, learn_recent=3, reread_agg="max"))
    s = ctl.session("s")
    ctl.on_prompt("s", "main", 10_000.0, 0.0)
    p = ctl.params(s)
    for cost in (4000.0, 9000.0, 1000.0):
        ctl.note_reread("s", 1, cost)
    assert ctl.reread_term(s, p) == pytest.approx(9000.0)


def test_natural_rate_is_subtracted_with_the_window_call_count():
    ctl = LimitController(ControllerConfig(reread_natural_rate=0.25))
    s = ctl.session("s")
    ctl.note_reread("s", 6, 600.0, window_turns=8)             # 6 - 0.25 * 8 = 4, cost scaled 4/6
    ctl.note_reread("s", 1, 100.0, window_turns=8)             # floored at 0
    ctl.note_reread("s", 6, 600.0)                             # no call count: unchanged
    assert s.rr_turn_obs == [4.0, 0.0, 6.0]
    assert s.rr_cost_obs == [pytest.approx(400.0), 0.0, 600.0]
    off = LimitController(ControllerConfig())
    off.note_reread("s", 6, 600.0, window_turns=8)             # rate 0 (default): unchanged
    assert off.session("s").rr_turn_obs == [6.0]


def test_prior_rows_carry_the_calibrated_reread_fields():
    c = config_from_spec({"prior": "codex-inkling-fcs-broad"})
    assert (c.reread_rule, c.reread_scan) == ("broad", "all")
    assert (c.reread_turns, c.reread_turn_out, c.reread_natural_rate) == (10.36, 377.0, 0.0)
    c = config_from_spec({"prior": "codex-inkling-fcs", "reread_rule": "broad"})   # explicit fields win
    assert (c.reread_rule, c.reread_scan, c.reread_turns) == ("broad", "all", 3.78)
    c = config_from_spec({"prior": "codex-inkling-deepswe"})                       # file rule, calibrated scan
    assert (c.reread_rule, c.reread_scan, c.reread_turn_out) == ("file", "all", 346.0)
    c = config_from_spec({"prior": "codex-inkling-deepswe-broad"})
    assert (c.reread_rule, c.reread_scan, c.reread_turns) == ("broad", "all", 18.67)


def test_decision_logs_the_assumed_reread_count():
    ctl = LimitController(ControllerConfig(reread_turns=3.0, learn_recent=3))
    d = ctl.on_prompt("s", "main", 10_000.0, 0.0)
    assert (d.reread_turns, d.reread_obs) == (3.0, 0)
    off = LimitController(ControllerConfig(mode="off"))
    d = off.on_prompt("s", "main", 10_000.0, 0.0)
    assert (d.reread_turns, d.reread_obs) == (None, None)
