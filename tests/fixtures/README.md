# Phase 0 contract fixtures

`contract_cases.json` contains reviewed design.2 syntactic fixtures: 97 model
roundtrips, 47 refusal cases and 11 positive local-relation regressions. They
were frozen from the previously submitted self-authored design protocol, then
validated against the independently imported native package.

All values, references, task states, trial counts and confidence bounds in this
file are synthetic interface test inputs. No fixture represents an actual M9
run, a task sufficiency result, an executable authorization, or research data.
The file is not part of the benchmark dataset. Original M1 policy tests and
their expected labels remain unchanged in `sources/` and are not executed as
detection tests in Phase 0.
