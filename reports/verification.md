# SolidWorks Direct 0.9.0 — verification / 验收记录

Environment: SOLIDWORKS 2024 SP5.0, Windows x64, Python 3.12 with pywin32 312 and Pillow 13.0.0.

- Offline suite: 58/58 passed with optional PDF module available.
- Legacy and sample task validation: 12/12 syntax checks passed.
- Native sample runs: loft and through-cut (3/3 sketches fully defined), revolve (1/1), sweep (2/2), separate colored solids (2/2), nested assembly, saved checkpoint continuation and shared-parameter synchronization.
- Saved project packaging and reference relocation: verified by opening the relocated copy and resolving both internal references.
- Basic native drawing and one-row BOM produced for an independent sample.

## Three modeling modes / 三种模式

Same six simplified envelope solids; same combined volume and overall bounding box, with no static interference.

| Mode | Part files | Solids | Mates | Total time (s) |
|---|---:|---:|---:|---:|
| Schematic | 2 | 6 | 2 | 31.584 |
| Engineering | 4 | 6 | 6 | 41.925 |
| Manufacturing | 6 | 6 | 10 | 52.012 |

## Scale tests / 装配规模测试

| Distinct files | Instances | Fully defined sketches | Mates | Peak project windows | Total (s) |
|---:|---:|---:|---:|---:|---:|
| 10 | 10 | 10/10 | 18 | 2 | 77.81 |
| 30 | 30 | 30/30 | 58 | 1 | 40.93 |
| 50 | 50 | 50/50 | 98 | 1 | 65.16 |
| 100 | 100 | 100/100 | 198 | 1 | 138.51 |
| 10 | 201 | 10/10 | 400 | 1 | 177.53 |

Each listed sample passed static interference, mate, save/reopen and resolved-reference checks. The first row used individual creation; later rows used a native disk parameter family and bulk insertion. Window counts are for the test project, not the entire application. Results are from development-time sample runs, not identical-workload speed comparisons.

