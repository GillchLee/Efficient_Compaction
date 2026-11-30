# Inkling 2 Mini + Codex on DeepSWE v1.1: formula / native / fixed-limit comparison

Copied from the probe directory used for the runs (2026-11-27 .. 11-29). It expects the layout of that
directory: `optlimit/` of this repository on `PYTHONPATH`, job outputs under `jobs/`, proxy logs under
`jobs/logs/<job>.proxy.jsonl`, the dataset under `data/_dl/deepswe/deep-swe-1-1`.

- `RESULTS_formula_2026-11-26.md` — results and notes (Korean).
- `configs/deepswe_tiers.json` — nested task sets S25 ⊂ S50 ⊂ S99 and the 14 calibration tasks.
- `configs/sweep/qf_cmp_*.yaml` — 90-minute arms: f3 formula, n2 native, x* fixed 61K, y* fixed 80K.
- `configs/sweep/qf_b20_*.yaml` — $0.20-per-task budget arms (need `OPTLIMIT_COST_BUDGET_USD=0.20`,
  `OPTLIMIT_BUDGET_PRICES=0.015,0.075,0.30` and a dataset copy whose collect command commits pending work).
- `configs/inkling_rows.json` — the prior and price rows the configs refer to.
- `cmp3.py`, `cmp_arms.py`, `why_fixed.py`, `lim_by_task.py`, `turn_breakdown.py`, `long_status.py`,
  `cc_accuracy.py`, `cc_noprior_replay.py`, `rr_online_replay.py`, `qf_summary.py`,
  `mk_cand.py` — analysis and config helpers (usage in the first lines of each file).
- `calib_reread.py` moved to `analysis/calib_reread.py` (2026-11-30, with the broad re-read rule).
- `runs/chain_cmp_*.sh` — the launch chains. The host address and the directory were replaced by
  `OPTLIMIT_PROXY_HOST` / `PROBE_DIR`; the scripts were not run again after that edit.

On a host with many Docker networks start jobs with `OPTLIMIT_PROXY_HOST` set: `scripts/run_harness_job.sh`
otherwise takes the first address of `hostname -I`, which can be the bridge of one trial's network.
