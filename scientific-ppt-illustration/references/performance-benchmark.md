# Performance and token benchmark

Run `docs/benchmarks/workflow_measure.py` to measure cold subprocess and warm in-process costs for capability lookup, semantic palette planning, evidence-aware layout, Graphical Abstract assembly, native annotations, path text and VESTA planning.

The report stores wall-clock medians, Python version, commit and a source-token estimate. If `tiktoken` with `o200k_base` is available, it records that exact tokenizer. Otherwise it records a UTF-8 character estimate. Model billing tokens remain `null` because local execution has no model invoice.

The benchmark does not claim desktop Origin, PowerPoint, Word or VESTA startup time unless those hosts are explicitly launched by a separate validation run.
