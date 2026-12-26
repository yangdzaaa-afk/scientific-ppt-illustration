# One scientific identity per actual derived table, also on case-insensitive filesystems

Baseline: `847f25df461e3bd1fc82e47796cb55b13fda5a82`. The numerical job IDs were already distinct when case-folded. The problem was the *generated* panel IDs/CSV stems across jobs after suffix expansion. A case-sensitive cloud run could succeed yet emit a package that the actual downstream Origin batch planner rejects with “Use distinct, portable project IDs”. This downstream check was run without launching Origin. No Windows truncation, overwrite or OPJU was observed or claimed.

```sh
python scripts/scientific_ppt.py --brief --request '按这份任务配置只做数据分析，输出报告和派生表，不启动 Origin' --source inputs/map.json --execute --output new-results
```

Three distinct saved failure controls (CSV SHA-256 prefixes):

| Distinct jobs | Derived pair with same folded ID | Independent meaning |
|---|---|---|
| Series / Series_Map | Series_map.csv `e42b33055256` / Series_Map.csv `650ae0224fc7` | Raman intensity matrix vs mean with confidence half-width |
| Cal / Cal_Residual | Cal_residual.csv `1a67ddbd7d5c` / Cal_Residual.csv `7918c4747fb8` | Calibration residuals vs measured spectral traces |
| Step / Step_P2 | Step_p2.csv `51ffc60972a8` / Step_P2.csv `650ae0224fc7` | Second stability panel vs independent replicate summary |

The boundary now compares actual emitted stems before writing each staged CSV, keeping both original-cased identities in any conflict message. No renaming, lifetime reservation of hypothetical suffixes, or change to scientific models. An exact duplicate already rejected by exclusive file creation is also explained without leaking a temporary path. An existing package is not overwritten. This is a collision-specific check, not a blanket validator of all potential cross-platform filename rules.

Evidence includes ten original and eleven patched real CLI calls, with a fresh eleven-case replay. Map-first and map-last collisions and a collision after a complete earlier calibration job never published partial output. A deliberately disabled map, a map omitted for nonuniform conditions, similar but distinct names (Series_Maps), and uppercase/mixed-case job IDs all retained their exact identities and numerical values. The accepted examples also passed the downstream `origin_batch._panel_paths` reader; all files of the three shared accepted controls were byte-identical to the old results. Inputs remained pinned. Independent standard-library checks inspect CSV shapes/headers, transpose/reversal of the spectral matrix, signed residuals, and the exact three-replicate t half-width, not just filenames. 66 related tests passed.

Independent integration on `50093d4`: the complete eleven-case real CLI replay checked all three collision families, reversed/late ordering, exact duplicate and duplicate-job controls, four accepted cases, byte-identical common legal outputs and actual downstream panel-path acceptance. All seven invalid requests left no output; lawful names were preserved. Independently ran 42 tests including the newly published native grouping and Excel logical-value guards. No Windows or Origin host was used.
