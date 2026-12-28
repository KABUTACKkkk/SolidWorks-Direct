# v0.9.0 — 2026-12-28

## 更新内容

- 三种原生建模模式：**示意建模、工程设计（默认）、生产加工**，按任务选择零件拆分及装配细节。
- 支持多实体零件，分别命名并设置颜色和透明度。
- 原生拉伸、切除、旋转、扫描、放样，配合草图审计与重建检查。
- 真实装配配合、嵌套子装配体、大规模装配的批量组件插入。
- 已保存项目的断点续建，共享参数修改后跨零件同步并生成独立版本。
- 已验证样件的原生工程图、BOM 输出，支持正交视图和轴测预览。
- 工程打包、迁移引用修复、保存及重开核验。

### 实测性能

测试环境：SolidWorks 2024 SP5，使用独立新建样件，通过原生 COM 执行。五档测试均通过草图全定义、配合检查、静态干涉、保存重开及引用完整性检查。

| 独立零件文件 | 组件实例 | 配合 | 项目窗口峰值 | 总耗时 |
|---:|---:|---:|---:|---:|
| 10 | 10 | 18 | 2 | 77.8 秒 |
| 30 | 30 | 58 | 1 | 40.9 秒 |
| 50 | 50 | 98 | 1 | 65.2 秒 |
| 100 | 100 | 198 | 1 | 138.5 秒 |
| 10 | 201 | 400 | 1 | 177.5 秒 |

58/58 项离线测试通过，12/12 项示例及旧任务语法检查通过。30 件及以上使用原生参数族和批量插入流程，以上为本次样件实测耗时。详见[验收记录](reports/verification.md)。

## English release notes

- Three native modeling workflows: **schematic**, **engineering** (default), and **manufacturing**. Choose the level of part separation and assembly detail for the job.
- Multi-body parts with individually named bodies, colors and transparency.
- Native extrusion, cuts, revolved features, sweeps and lofts, with sketch audits and rebuild checks.
- Real assembly mates, nested subassemblies, and batch component insertion for large assemblies.
- Checkpoint-based continuation of saved projects and synchronized changes to shared parameters in a separate project version.
- Native drawing and BOM output for tested sample parts; orthographic views and isometric previews.
- Project packaging, reference relocation and reopening verification.

### Benchmarks

SOLIDWORKS 2024 SP5, local native COM tests on independent sample projects. All five scale tests passed sketch audits, mate checks, static interference checks, save/reopen and reference verification.

| Distinct part files | Component instances | Mates | Peak project windows | Total time |
|---:|---:|---:|---:|---:|
| 10 | 10 | 18 | 2 | 77.8 s |
| 30 | 30 | 58 | 1 | 40.9 s |
| 50 | 50 | 98 | 1 | 65.2 s |
| 100 | 100 | 198 | 1 | 138.5 s |
| 10 | 201 | 400 | 1 | 177.5 s |

58/58 offline tests passed; 12/12 sample and legacy task syntax checks passed. The 30+ file cases used the native parameter-family and bulk insertion workflow; these timings are individual measured samples. See [verification report](reports/verification.md).

