# SolidWorks Direct

[English](README.md) · **v0.8.0**

我是一个 SolidWorks 爱好者，平时的学习和工作中经常用到 SolidWorks，所以做了这个 Skill，希望让 AI 能直接操作 SolidWorks，把常用的建模工作自动化。

它通过 Python 和 SolidWorks COM API 调用本机软件，生成可以继续编辑的原生模型，无需额外安装 SolidWorks 加载项。

## 已实现并验证的功能

验证环境：SolidWorks 2024 SP5。

- 原生参数化零件建模、装配体生成。
- 草图约束、驱动尺寸、全局变量及方程式。
- 草图状态审计与特征重建检查。
- 装配配合、位姿检查、干涉检查、材料及质量属性读取。
- 已有模型的独立副本修改，保留原始文件。
- CAD 几何导出与几何一致性检查。
- 自动提取流体域并导出流体域几何模型，用于 CFD 流体仿真。

## 降低 AI 额度消耗

将重复建模操作交给本地 Python 工具执行，减少 AI 重复编写代码和读取大量工具输出的开销。

2026 年 12 月 24 日的两次开发实测中，Codex 5 小时额度消耗由 7 个百分点降至 4 个百分点，观察到的消耗降幅约为 **43%**；输出 Token 从 11,039 降至 4,935，降幅约为 **55%**。

| 开发阶段 | 5 小时额度消耗 | 输出 Token |
|---|---:|---:|
| 第四阶段 | 7 个百分点 | 11,039 |
| 第五阶段 | 4 个百分点 | 4,935 |

以上为两次不同开发任务的实际统计，非同一任务的严格对照实验。

## 使用方法

运行环境：Windows、SolidWorks 2024、Python 3.12。

克隆仓库，将 Skill 文件夹放到 AI Agent 的本地技能目录中。Codex 的目录为 `~/.codex/skills/solidworks-direct`。在仓库目录运行以下命令：

```powershell
py -3.12 -m venv "$HOME\.codex\venvs\solidworks-direct"
& "$HOME\.codex\venvs\solidworks-direct\Scripts\python.exe" -m pip install -r requirements.txt
```

先打开 SolidWorks，再在 Agent 中调用 `$solidworks-direct`。具体操作见 [SKILL.md](SKILL.md)，验证记录见 [功能验证](references/status.md)。

默认输出到用户 Documents 文件夹下的 SolidWorks-Direct 目录。

## 关于项目

这是我结合自己的日常使用习惯做的个人项目，欢迎交流。

SolidWorks 为其权利人商标，本项目为独立开发项目。