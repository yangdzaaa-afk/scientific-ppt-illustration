# Evidence-aware Figure layout

Use `scripts/evidence_layout.py` when a multi-panel Figure has an explicit scientific reading order or evidence relationship. The planner accepts caller-provided roles such as `design`, `structure`, `characterization`, `performance`, `theory`, `mechanism`, `operando`, and `summary`.

For an existing native PPTX, pass the same descriptors in `figure_reflow.reflow` as `evidence_layout.panels`. Their IDs must match the direct panel names in `reflow.panels`. The resulting report contains reading order, column weights, paired relationships and shared-axis groups, and the existing reflow engine applies the order without dropping any panel.

Roles and relationships must be supplied by the user or an upstream manuscript map. The planner does not infer scientific conclusions, remove unfavorable data, or decide that one result is more credible. Weights guide available layout space and do not change data values.
