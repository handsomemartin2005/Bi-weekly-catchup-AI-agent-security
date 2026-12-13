# Engineering verification records

`gate.json` and its `all-tests.xml` are the authoritative current full-gate evidence. Check the implementation/configuration hashes and timestamps before using a report. The documentation synchronizer refuses a passing gate from a different code/configuration snapshot.

`g1-*`, `g2-*`, and `g3-*` preserve stage-scoped engineering evidence. Other XML/log files are targeted or intermediate development runs; some preserve failures corrected later. A failed intermediate run is not a passing gate, and counts from separate runs must not be added as independent samples.

All episodes in this directory are bounded synthetic engineering checks, not the formal calibration/baseline/ablation/statistical matrix. Formal experiment results remain NOT_RUN. Canary mappings, encryption keys, raw private traces, and production credentials are not public report artifacts.
