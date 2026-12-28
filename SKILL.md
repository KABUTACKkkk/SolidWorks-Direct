---
name: solidworks-direct
description: 使用本机 SolidWorks 2024 与 Python COM 按示意、工程或制造目的规划结构，原生参数化建模、装配、审计、续建、图纸辅助和独立副本修改。
---

# SolidWorks Direct 0.9.0

PowerShell 入口为 `$sw="$HOME\.codex\skills\solidworks-direct\scripts\sw.ps1"`。先用 `& $sw diagnose` 和 `& $sw inspect --pid 1234` 确认用户会话、实例、活动文档和资源。沙箱隔离 ROT 时在本机用户会话执行。只连接现有实例，不模拟输入。指定窗口时核对 PID，串行操作，弹窗或忙碌先保留现场。未启动时告知用户打开。

1. 先读[模式与执行](references/modes.md)。复杂任务先由当前模型明确功能、拆分、运动、基准、已知和估算尺寸，再用 plan 复核。默认 engineering。明确拆分优先。modeling_mode、草图 mode、精度和 visualization 各自独立。用户要看过程时用 visible。
2. 使用 UTF-8 JSON。先 `& $sw validate .\job.json`，再用 build 或 assemble。单件看[基础](references/jobs.md)和[原生操作](references/native.md)，装配看[配合与阵列](references/assembly.md)。复杂项目优先 project，续建、repair、sync、stale、pack 见[项目流程](references/workflow.md)。
3. [参数与审计](references/integrity.md)说明方程、audit-sketches 和 mass。[工程操作](references/engineering.md)说明 copyedit、导出和流体域。[图纸与制造](references/drawing.md)说明 drawing、production。按需加载，常规任务无需读源码。
4. 默认 D:\SW模型\项目名\，用户指定目录优先。拒绝覆盖，已有模型只改独立副本。保留预先打开、未保存及来源不明文档。中断后核对真实文件和 SW 状态。详细诊断存本地，只返回关键结果及路径。
5. 原生建模采用 mm、°，API 转 SI。语义命名，优先几何关系、驱动尺寸与原生方程。禁止全固定。常规草图全定义，严格任务 mode=strict。固定首个基准件，优先机械配合。逐阶段检查实体、方向、配合、自由度、干涉、引用及重开。未验证材料和估算尺寸不得作为生产值。

安装与回退见 [README](README.md)，验证范围见[测试和限制](references/qualification.md)。
