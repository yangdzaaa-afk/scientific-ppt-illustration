# Research flow diagrams from declared steps and directed branches

Cloud Linux, base `083b5bbfce8139e7b5c4c4d26d3ed3e3a258f380`. Two synthetic examples; no scientific or experimental data inferred. The names, directed endpoints, conditional outcomes, and acceptance checks were frozen before implementation (manifest SHA-256 `be1db38a5d92276d2b4f32c12c949e1535ab32144d822ba43166981cfeca379f`).

Both original CLI requests selected `reference_figure_reconstruction` and asked for an image, even though the authors supplied the entire relationship in text. No picture or unstated process was needed. The revised bounded path uses the existing scientific PPT entry, Canvas and native attached connector implementation. Each node carries its own text; the condition captions are separate native objects with explicit edge ownership. The advanced C043 port/contour graph remains available and unchanged.

| Input to scientific_ppt.py --execute --brief | Saved graph | CLI elapsed / shown bytes |
| --- | --- | --- |
| 请把以下步骤画成一页原生可编辑的研究流程图：“取样”→“过滤”→“留样”。 | Three text-bearing steps, two attached directional connectors, no filled cards | 1.003 s / 1,154 B |
| 请把以下关系画成一页原生可编辑的科研流程图：输入“样品谱”→步骤“扣除背景”；输入“空白谱”→“扣除背景”；“扣除背景”→判断“残差达标”；“残差达标”[达标]→输出“保存结果”；“残差达标”[未达标]→输出“标记复核”。 | Six steps, five native connectors and two condition labels. Both inputs merge before the decision; the decision branches to the two specified outcomes. | 0.962 s / 1,492 B |

No sources or raster art were passed. CLI times are individual cloud runs, not Desktop selection or token estimates. The bare short chain 取样→过滤→留样 is also accepted. Edges crossing unrelated edges, undeclared or duplicate decision labels, ambiguous extra actions, cycles, disconnected components, extra assets and overwrite attempts are refused. This is **not** general natural-language inference or unconstrained DAG layout. Explicit quoted names match by identity; distinct stages need distinct names. A cycle or non-adjacent rank needs an authored routing plan. Long or unsupported glyph runs cannot silently shrink, wrap or lose a scientific subscript.

## Independent readback of exported files

PPTX files were reopened using python-pptx. The assertion looks up the *actual* OOXML source/target shape IDs, their text, actual connector start/end coordinates, terminal triangle, conditional caption geometry and all authored truth edges. There were 5 and 13 native shapes respectively, no media, no gradients/shadows. Moving a node in disposable copies, refreshing native connector endpoints with the existing API, and saving/reopening preserved every edge. Changing the “达标” caption to “未达标”, deleting a branch, or reassigning its real target ID in independent negative copies fails the semantic oracle. This does not certify PowerPoint's interactive movement or caption repositioning after user edits.

LibreOfficeDev 26.8, Noto Sans CJK SC: both pages exported to PDF and were visually inspected at 100 dpi. The simple rendering contains only the three nodes and two arrows. The second uses vertical lanes for input merge and output split, a diamond for the choice, and labelled conditions on opposite edges. No unrelated crossings, captions obscuring arrow strokes, prose panels or color-only decision cues in these two cases. Output is a diagram-sized new one-slide file, not a fixed-size slide from an existing presentation.

197 focused test cases passed plus 44 contained subtests; counts overlap and are not summed. This included the explicit process-graph and SceneCompiler legacy suites under the already provisioned cloud test fonts. No Windows/macOS/PowerPoint session, live Desktop selection, or real manuscript used. Re-run `tests/test_declared_method_flow.py` for the narrow integration and semantic negatives.

Parent integration verification: the exact patch was applied on d2bcce8 after the independently released crystal corrections. Replayed both frozen source-free CLI requests, actual 5 and 13 native shapes including all 2 / 5 authored attached edges; movement/reopen and condition/target negative tests passed. The parent viewed both supplied LibreOffice exports and reran 75 related tests (35 subtests) across flow, Word review and cylinder geometry. No native Office host.
