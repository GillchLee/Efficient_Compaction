"""Re-read estimation of the limit controller: how many extra calls a compaction causes and what they cost.

Split out of controller.py (2026-12-09), behaviour unchanged.  `RereadPool` holds the sums shared by the
sessions of one workload; `RereadEstimateMixin` gives `LimitController` the estimate itself:

* natural rate rho (calls a tracker flags without any compaction; `reread_natural_*`),
* re-read calls per compaction r, net of rho, pooled over sessions (`reread_pool`) or per session,
* Re-read Charge R: productive charge r * W / (K - r) (`reread_productive`) or the measured cost.

The mixin expects `self.cfg` (ControllerConfig), `self.pool` (RereadPool), `self.sessions` and `self.session(key)`.
"""
from __future__ import annotations

import math
from dataclasses import replace
from typing import TYPE_CHECKING

from .cost_model import Params, best_threshold, f

if TYPE_CHECKING:
    from .controller import SessionState


class RereadPool:
    """Sums over sessions for the pooled re-read estimate: natural flags / calls of window 0 (nat_f, nat_t),
    flagged calls / calls / count of the windows that followed a compaction (n, k, w).  With a path the sums
    live in a JSON file (read-add-write under a lock), so several controllers of one workload share them."""
    KEYS = ("nat_f", "nat_t", "n", "k", "w", "n2", "nk", "k2",    # n2, nk, k2: sums of n*n, n*k, k*k (spread)
            "gn", "gx", "gy", "gxx", "gxy")                       # growth shrink: pairs and their sums

    def __init__(self, path: str | None = None):
        self.path = path or None
        self.v = {k: 0.0 for k in self.KEYS}
        self._mtime = None
        if self.path:
            self._load()

    def _load(self) -> None:
        import json, os
        try:
            mt = os.stat(self.path).st_mtime_ns
            if mt == self._mtime:
                return
            with open(self.path) as fh:
                d = json.load(fh)
            self.v = {k: float(d.get(k) or 0.0) for k in self.KEYS}
            self._mtime = mt
        except (OSError, ValueError):
            pass

    def add(self, **delta: float) -> None:
        if not self.path:
            for k, x in delta.items():
                self.v[k] += float(x)
            return
        import fcntl, json, os
        os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
        with open(self.path + ".lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self._mtime = None
            self._load()
            for k, x in delta.items():
                self.v[k] += float(x)
            tmp = f"{self.path}.{os.getpid()}.tmp"
            with open(tmp, "w") as fh:
                json.dump(self.v, fh)
            os.replace(tmp, self.path)
            try:
                self._mtime = os.stat(self.path).st_mtime_ns
            except OSError:
                self._mtime = None

    def get(self) -> dict:
        if self.path:
            self._load()
        return self.v



class RereadEstimateMixin:
    def note_reread(self, key: str, turns: float, cost: float, window_turns: float | None = None) -> None:
        """Re-read calls of a window that followed a compaction, and their cost in read units.

        With `reread_natural_rate` > 0 and the window's model-call count given, the calls the agent
        would have repeated anyway (rate * window_turns) are taken out, the cost in proportion."""
        s = self.session(key)
        if self.cfg.reread_pool and window_turns:
            n_, k_ = float(turns), float(window_turns)
            self.pool.add(n=n_, k=k_, w=1.0, n2=n_ * n_, nk=n_ * k_, k2=k_ * k_)   # raw counts: rho may still move
        if window_turns:
            s.rr_raw.append((float(turns), float(window_turns)))
        turns, cost = self._net_reread(turns, cost, window_turns)
        s.rr_turn_obs.append(turns)
        s.rr_cost_obs.append(cost)
        s.rr_live = None      # the window is finished: its final count replaces the running one
        s.rr_live_raw = None

    def note_natural(self, key: str, flagged: float, turns: float) -> None:
        """Calls of a session's window 0 that the tracker's virtual windows flagged (reread_natural_segment)."""
        self.session(key).nat_live = None      # final count of the window: replaces the running one
        if self.cfg.reread_natural_segment > 0 and turns > 0:
            self.pool.add(nat_f=float(flagged), nat_t=float(turns))

    def note_natural_live(self, key: str, flagged: float, turns: float) -> None:
        """Running natural count of a session still in window 0 (used only with reread_natural_live)."""
        if self.cfg.reread_natural_live and self.cfg.reread_natural_segment > 0:
            self.session(key).nat_live = (float(flagged), float(turns))

    def natural_rate(self) -> float:
        """rho: flagged calls per call without a compaction (configured, or measured and pooled)."""
        c = self.cfg
        if c.reread_natural_segment <= 0:
            return c.reread_natural_rate
        v = self.pool.get()
        nf, nt = v["nat_f"], v["nat_t"]
        if c.reread_natural_live:
            for s in self.sessions.values():
                if s.nat_live is not None:
                    nf += s.nat_live[0]
                    nt += s.nat_live[1]
        den = c.reread_natural_weight + nt
        rho = (c.reread_natural_weight * c.reread_natural_rate + nf) / den if den > 0 else c.reread_natural_rate
        return min(max(rho, 0.0), 0.8)

    def prior_reread_turns(self) -> float:
        """Prior of the re-read turns per compaction: `reread_turns`, or reread_turns_per_natural * rho."""
        c = self.cfg
        if c.reread_turns_per_natural > 0 and c.reread_natural_segment > 0:
            return c.reread_turns_per_natural * self.natural_rate()
        return c.reread_turns

    def _net_reread(self, turns: float, cost: float, window_turns: float | None) -> tuple[float, float]:
        turns, cost = float(turns), float(cost)
        nat = self.natural_rate()
        if nat > 0 and window_turns and turns > 0:
            net = max(turns - nat * float(window_turns), 0.0)
            if self.cfg.reread_mix:
                net /= (1.0 - nat)
            cost *= net / turns
            turns = net
        return turns, cost

    def pooled_reread_turns(self) -> tuple[float, int]:
        """(re-read turns per compaction over all sessions, windows behind it): reread_pool."""
        c = self.cfg
        v = self.pool.get()
        rho = self.natural_rate()
        net = v["n"] - rho * v["k"]
        if c.reread_mix:
            net /= (1.0 - rho)
        den = c.reread_prior_weight + v["w"]
        prior = self.prior_reread_turns()
        r = (c.reread_prior_weight * prior + net) / den if den > 0 else prior
        return max(r, 0.0), int(v["w"])

    def reread_spread(self, r: float, own: int) -> float:
        """var / (K - r): what the uncertainty about one session's re-read count adds to it (reread_spread_margin)."""
        c = self.cfg
        v = self.pool.get()
        w = v["w"]
        if w < 4 or c.reread_pool_weight <= 0:
            return 0.0
        rho = self.natural_rate()
        d = (1.0 - rho) if c.reread_mix else 1.0
        mean = (v["n"] - rho * v["k"]) / d / w
        sq = (v["n2"] - 2.0 * rho * v["nk"] + rho * rho * v["k2"]) / (d * d)
        kb = v["k"] / w
        var = (sq - w * mean * mean) / (w - 1.0)
        var -= rho * max(kb - max(mean, 0.0), 0.0) / d            # natural flags: binomial noise of one window
        if var <= 0:
            return 0.0
        pw = c.reread_pool_weight
        post = var * pw / ((pw + 1.0) * (pw + own))
        return post / max(kb - r, float(c.min_window_turns), 1.0)

    def note_reread_live(self, key: str, turns: float, cost: float, window_turns: float | None = None) -> None:
        """Re-read calls so far of the window in progress (a window that followed a compaction).

        Used only with `reread_live`: the running count is treated as the most recent window."""
        if self.cfg.reread_live:
            s = self.session(key)
            s.rr_live = self._net_reread(turns, cost, window_turns)
            s.rr_live_raw = (float(turns), float(window_turns)) if window_turns else None

    def _rr_obs(self, s: SessionState) -> tuple[list[float], list[float]]:
        """(re-read calls, costs) of the session's windows, the window in progress last when reread_live."""
        if self.cfg.reread_live and s.rr_live is not None:
            return s.rr_turn_obs + [s.rr_live[0]], s.rr_cost_obs + [s.rr_live[1]]
        return s.rr_turn_obs, s.rr_cost_obs

    def _reread_recent(self, obs: list[float]) -> list[float]:
        n = int(self.cfg.reread_recent or self.cfg.learn_recent or 0)
        return obs[-n:] if n > 0 else obs

    def _reread_agg(self, s: SessionState, prior: float, obs: list[float]) -> float:
        """Prior and the session's recent windows combined (reread_agg, reread_prior_weight, reread_prior_windows)."""
        c = self.cfg
        if not obs:
            return max(prior, 0.0)
        # re-reads per window vary a lot (0 .. 10+), so by default the prior keeps the weight of one window
        w = 0.0 if self._reread_prior_dropped(s) else float(c.reread_prior_weight)
        if c.reread_agg == "max":
            return max(list(obs) + ([prior] if w > 0 else []) + [0.0])
        if w <= 0:
            return max(sum(obs) / len(obs), 0.0)
        return max((w * prior + sum(obs)) / (w + len(obs)), 0.0)

    def reread_turns_hat(self, s: SessionState) -> tuple[float, int]:
        """(re-read calls per compaction currently assumed, number of own windows in the mean)."""
        c = self.cfg
        if c.reread_pool:
            r, nw = self.pooled_reread_turns()
            if c.reread_pool_weight > 0:
                own = s.rr_raw + ([s.rr_live_raw] if (c.reread_live and s.rr_live_raw is not None) else [])
                k = int(c.reread_recent or c.learn_recent or 0)
                own = own[-k:] if k > 0 else own
                if own:
                    # not clipped per window: the noise of single windows has to cancel in the mean
                    rho = self.natural_rate()
                    net = sum(n_ - rho * k_ for n_, k_ in own)
                    if c.reread_mix:
                        net /= (1.0 - rho)
                    r = max((c.reread_pool_weight * r + net) / (c.reread_pool_weight + len(own)), 0.0)
                if c.reread_spread_margin > 0:
                    r += c.reread_spread_margin * self.reread_spread(r, len(own))
            return r, nw
        tobs = self._reread_recent(self._rr_obs(s)[0])
        return self._reread_agg(s, self.prior_reread_turns(), tobs), len(tobs)

    def reread_term(self, s: SessionState, p: Params) -> float:
        """Re-read Charge: R, what the re-reads after one compaction cost (read units)."""
        c = self.cfg
        if not c.reread_charge or c.mode in ("off", "fixed"):
            return 0.0
        if c.reread_productive:
            r, _ = self.reread_turns_hat(s)
            E = self.refetch_premium(s)
            return E + self.productive_charge(replace(p, summary_fixed=p.summary_fixed + E) if E > 0 else p, r)
        L = best_threshold(p)
        per_turn = (f(L, p) if L is not None and math.isfinite(f(L, p)) else p.L0 + p.Lp) + c.beta * c.reread_turn_out
        prior = self.prior_reread_turns() * per_turn
        return self._reread_agg(s, prior, self._reread_recent(self._rr_obs(s)[1]))

    def _reread_prior_dropped(self, s: SessionState) -> bool:
        n = int(self.cfg.reread_prior_windows or 0)
        return n > 0 and len(s.rr_cost_obs) >= n

    def refetch_premium(self, s: SessionState) -> float:
        """Re-fetch premium: (alpha - 1) * W, W = tokens re-read calls brought back per window (read units)."""
        c = self.cfg
        if not c.reread_premium or not s.rr_w_obs:
            return 0.0
        n = int(c.learn_recent or 0)
        obs = s.rr_w_obs[-n:] if n > 0 else s.rr_w_obs
        return max(c.alpha - 1.0, 0.0) * sum(obs) / len(obs)

    def productive_charge(self, p: Params, r: float) -> float:
        """Productive-turn Charge: R = r * (cost per productive turn at the optimum), read units.

        Fixed point of R -> r * (f(L*(R)) + beta * out): with R inside C, f(L*) + beta * out is
        (W + R) / K = W / (K - r) when R = r * W / (K - r).  Converges at rate ~ r / K."""
        c = self.cfg
        if r <= 0:
            return 0.0
        R = 0.0
        for _ in range(60):
            q = replace(p, summary_fixed=p.summary_fixed + R)
            L = best_threshold(q)
            v = f(L, q) if L is not None else math.inf
            if not math.isfinite(v):
                v = p.L0 + p.Lp
            new = r * (v + c.beta * c.reread_turn_out)
            if abs(new - R) < 1.0:
                return new
            R = new
        return R
