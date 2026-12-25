# Performance and token benchmark

Run `docs/benchmarks/workflow_measure.py` to measure cold subprocess and warm in-process costs for capability lookup, semantic palette planning, evidence-aware layout, Graphical Abstract assembly, native annotations, path text and VESTA planning.

The report stores wall-clock medians, Python version, commit and a source-token estimate. If `tiktoken` with `o200k_base` is available, it records that exact tokenizer. Otherwise it records a UTF-8 character estimate. Model billing tokens remain `null` because local execution has no model invoice.

The benchmark does not claim desktop Origin, PowerPoint, Word or VESTA startup time unless those hosts are explicitly launched by a separate validation run.

`scripts/workflow_benchmark.py --repeats 3` appends a `unified_entry` section measured on five goal requests (XRD auto-labelling with reference phases, JACS body+SI formatting, paper-wide sample colour unification, Ag K-edge XANES near-edge zoom, Figure 3c replacement across text/SI). It records capability catalog cold read vs cached read, route miss/hit latency, in-process `plan_request` latency, subprocess `--brief` cold start and source-token estimates of the plan/route/brief JSON. Catalog validation snapshots track the catalog and referenced implementation, examples and evidence files. Callers get independent nested records; repeated routes recheck the catalog generation as well as journal/XRD asset stamps before reusing a plan. Cached reads and hot routes are in-process measurements; the first call in a fresh process still pays the cold cost.
