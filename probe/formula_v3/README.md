# Formula v3 / v5: Inkling 2 Mini + Codex on DeepSWE and Frontier-CS (2026-12-02 .. 12-08)

Question: can the formula limit (`L* = P_s + sqrt(2 g C)`) cost less than the best fixed limit of each
benchmark, with nothing calibrated per benchmark?

## What changed in `optlimit/`

All options default to off; earlier specs behave as before (checked: same limits as the probe controller
on random call sequences for the v3, v5, fixed and older formula specs).

| option (spec key) | meaning |
|---|---|
| `reread_productive` | productive charge: re-read turns r shorten the useful window, `R = r W / (K - r)` (fixed point) |
| `reread_pool`, `reread_pool_file` | re-read turn count pooled over all sessions of the workload (one session has too few compactions) |
| `reread_natural_segment`, `reread_natural_rate`, `reread_natural_weight` | natural flag rate rho measured in window 0 (virtual windows of N calls), pooled |
| `reread_mix` | net count `(n - rho K) / (1 - rho)` |
| `g_first_scale` | growth of window 0 scaled (0.7) before it is used for later windows |
| `reread_turns_per_natural`, `reread_natural_live` (v5) | prior of r from rho, known before the first compaction |
| `g_shrink_weight` (v5) | session growth shrunk towards the pooled growth as far as it fails to predict the next window |
| `reread_live`, `reread_pool_weight`, `reread_spread_margin` | tried (v4), no gain |

v3 spec: `configs/sweep/qf_cmp_q1.yaml` (DeepSWE), `qf_fc_qx1.yaml` (Frontier-CS).  v5: `qf_cmp_vq1.yaml`.

## Results

DeepSWE, 112 tasks, cost relative to fixed 90K (paired, standard error in brackets):

| arm | mean limit | cost vs 90K | solved | fail-to-pass | timeouts | compactions |
|---|---|---|---|---|---|---|
| fixed 100K | 100.0K | -2.3% (3.7) | 36 | 0.744 | 8 | 303 |
| fixed 110K | 110.0K | -0.6% (5.0) | 39 | 0.776 | 4 | 253 |
| formula broad (v1) | 89.9K | -0.3% (4.4) | 40 | 0.789 | 5 | 375 |
| fixed 90K | 90.0K | 0 | 41 | 0.754 | 8 | 379 |
| **formula v3** | 94.1K | +0.8% (3.1) | 42 | 0.802 | 5 | 351 |
| fixed 80K | 80.0K | +6.9% (3.7) | 38 | 0.734 | 10 | 521 |
| native | - | +13.2% (4.3) | 38 | 0.786 | 6 | 58 |
| fixed 61K | 61.0K | +16.4% (4.4) | 28 | 0.654 | 20 | 952 |

Second run of fixed 100K (97 tasks done so far): -4.3% (5.3) against -3.2% (4.0) for the first run on
the same tasks, solved 34 against 32 -- the run-to-run spread is as large as the gaps between 90K, 100K,
110K and v3.

Frontier-CS, 96 tasks, cost relative to fixed 100K: fixed 60K -6.0% (6.6), v3 -1.0% (6.6); final score
v3 32.1, fixed 60K 32.0, fixed 100K 31.4.

Reading:

- v3 ties the best fixed limit on both benchmarks and does not beat it.  The cost curve is flat near its
  bottom (90K-110K on DeepSWE), so choosing the limit better cannot gain more than the noise.
- A fixed limit has to be found per benchmark (100K on DeepSWE, 60K on Frontier-CS; 60K costs +15% on
  DeepSWE).  v3 reaches both from the same spec.
- Growth inside a window is linear (median R^2 0.96-0.98), so the linear-rent assumption holds.
- The session growth estimate predicts the next window on Frontier-CS (Spearman 0.66, half of the
  variance is between sessions) and not on DeepSWE (0.21).
- Re-read turns after a compaction: DeepSWE 18.6 net per compaction, Frontier-CS 5.7.  Only fewer re-read
  turns (File Carry-over) can lower the floor: x0.75 turns gives -11% (DeepSWE), -8% (Frontier-CS) in the
  model.  Not run yet (`configs/sweep/qf_cmp_cv1.yaml` is prepared).
- Rejected: two-phase growth model, end-of-task discount, compaction timing, spread margin.

## Files

- `analysis/`: `psim.py`, `psim_data.py` (policy simulator), `cmp_v2.py`, `cross_agg.py`, `fc_cmp2.py`,
  `fc_sum.py` (arm comparison), `why_dearer.py`, `dsw_vs100.py`, `cost_vs_pass.py`, `lam_parts.py`,
  `r_value.py` (cost breakdown), `rr_types.py`, `rho_r_all.py`, `carry_replay.py` (re-reads), `g_src.py`,
  `g_lin.py`, `g_shrink.py`, `two_phase.py` (growth).  They read `jobs/` of the probe directory, which is
  not in the repository.
- `configs/sweep/`: one config per arm (the other task shards differ only in the task list).
- `runs/`: queue worker and chain scripts used for the runs.
- `NOTES_analysis_log.txt`: running log of the analyses, in order.
