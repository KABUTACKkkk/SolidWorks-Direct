---
name: solidworks-direct
description: 使用本机 SolidWorks 2024 和 Python COM 进行原生参数化机械建模、草图审计、装配、独立副本修改、材料质量检查及仿真几何交付。
---

# SolidWorks Direct 0.8.0

连接用户会话中已运行的 SW，沙箱看不到 ROT 时用本机用户会话。未启动请用户打开。无需加载项、MCP 或窗口模拟。优先复用本机原生能力、已有 SDK 和许可合适的成熟实现。

PowerShell 设 `$sw="$HOME\.codex\skills\solidworks-direct\scripts\sw.ps1"`。用 `& $sw inspect` 读取状态，按需加 --full、--pid。UTF-8 任务先 `& $sw validate .\job.json` 再执行。脚本策略受限时用 `& "$HOME\.codex\venvs\solidworks-direct\Scripts\python.exe" -B -X utf8 "$HOME\.codex\skills\solidworks-direct\scripts\run.py" inspect` 替换末尾命令。

- build 看[基础](references/jobs.md)和[建模](references/native.md)，assemble 看[装配](references/assembly.md)。copyedit 及导出看[工程操作](references/engineering.md)。
- project、sync、stale、audit-sketches、mass、databases 看[参数与审计](references/integrity.md)。按需看[实测范围](references/status.md)，常规任务无需读源码。

默认原生参数化，mm、°，COM 统一转 SI。特征及关键草图语义命名，优先几何关系和驱动尺寸，关键值用全局变量和方程，多件共用主参数。常规草图须完全定义。复杂曲线分别报告 SW 约束状态和参数控制方式。禁止全固定冒充参数化。检查欠定义、过定义、冲突和无解，修改后重建验收。装配核对配合、自由度、干涉和采样范围。材料缺失、密度异常或质量覆盖须说明，不能把默认质量当真。几何变化后检查派生仿真数据时效。

默认用户 Documents\SolidWorks-Direct\项目名\，拒绝覆盖。已有模型限定授权范围，修改独立副本。不要切换活动文档。优先本地日志、简短摘要和局部复验。
