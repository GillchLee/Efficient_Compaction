# Limit that a prior row alone gives (no observation of the run): python probe/inkling_frontiercs/static_limit.py <prior row> <prices row>
# Used for the "calibration" arm: the value goes to make_harness_config.py --proxy-fixed N.
import sys
from optlimit.controller import LimitController, config_from_spec

prior, prices = sys.argv[1], sys.argv[2]
c = LimitController(config_from_spec({"mode": "formula", "prior": prior, "prices": prices}))
s = c.session("x")
limit, _ = c.limit(s)
print(f"prior {prior}, prices {prices}: limit {round(limit)} tokens, compaction cost C {round(c.compaction_cost(s))} read units")
