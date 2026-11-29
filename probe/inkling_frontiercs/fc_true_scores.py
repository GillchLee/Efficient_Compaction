# Frontier-CS: per-problem scores from the judge submission logs, filtered by problem_id.
#   python probe/inkling_frontiercs/fc_true_scores.py jobs/<job> [jobs/<job2> ...]
# Needed because the Harbor adapter mounts ${HOST_ARTIFACTS_PATH}/judge/proxy and, when that variable is
# empty, every trial of the host shares one submission log: the verifier's "best submission" can then be a
# submission to another problem.  Each trial's own problem is read from its config.json; only submissions
# to that problem and made between the trial's start and end are counted.
import collections, datetime, glob, json, os, sys

def ts(x):
    try:
        return datetime.datetime.fromisoformat(str(x).replace("Z", "+00:00")).timestamp()
    except Exception:
        return None

for job in sys.argv[1:]:
    for d in sorted(glob.glob(os.path.join(job, "*__*"))):
        rp, sp = os.path.join(d, "result.json"), os.path.join(d, "verifier", "submissions.jsonl")
        if not (os.path.exists(rp) and os.path.exists(sp)):
            print(f"{os.path.basename(d):45s} no result or no submissions.jsonl")
            continue
        r = json.load(open(rp))
        task = json.load(open(os.path.join(d, "config.json")))["task"]["path"].rstrip("/").split("/")[-1]
        pid = task.rsplit("-", 1)[-1]
        t0, t1 = ts(r.get("started_at")), ts(r.get("finished_at"))
        subs = []
        for line in open(sp):
            try:
                x = json.loads(line)
            except ValueError:
                continue
            if str(x.get("problem_id")) != pid:
                continue
            t = ts(x.get("ts") or x.get("time") or x.get("timestamp"))
            if t is not None and t0 and t1 and not (t0 - 5 <= t <= t1 + 5):
                continue
            subs.append(x)
        done = [x.get("score") or 0 for x in subs if x.get("status") == "done"]
        final = [x.get("score") or 0 for x in subs if x.get("submission_role") == "final" and x.get("status") == "done"]
        rec = ((r.get("verifier_result") or {}).get("rewards") or {}).get("reward")
        print(f"{task:32s} submissions {len(subs):3d}  own best {max(done or [0]):.4f}  final {final[-1] if final else float('nan'):.4f}  result.json {rec}")
