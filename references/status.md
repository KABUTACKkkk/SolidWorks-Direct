# 0.8.0 功能验证

开发验证环境：SOLIDWORKS 2024 SP5。以下为原始本机开发记录中已经执行的验证项目。

| 功能 | 验证记录 |
|---|---|
| 参数化项目 | 一次端到端生成 7 种零件、子装配和总装，并生成几何导出文件。跨文件参数由 SDK 同步。 |
| 草图审计 | 验证常规草图约束状态及复杂曲线状态读取。 |
| 原生特征 | 验证螺旋扫描、旋转切除、参考面、镜像、线阵及孔特征。 |
| 独立副本与回滚 | 验证重建、方程恢复及副本回滚。 |
| 装配与位姿 | 验证装配配合、位姿检查与重建。 |
| 材料和几何 | 验证材料属性读取、零件与总装质量检查和导出几何一致性。 |
| 离线检查 | 验证数学运算、轮廓、参数依赖和过期检测。 |

发布副本离线测试：13 项通过。

## 实现参考

本项目依据本机 SOLIDWORKS 类型库和 API 开发，以下项目为方法参考。原始开发记录注明未拼接其外部代码。

- [CAD-Agent-Hub](https://github.com/Cai-aa/CAD-Agent-Hub)（MIT）：类型库查验及引用作用域。
- [solidworks_mcp](https://github.com/rockandsalt/solidworks_mcp)（AGPL-3.0）：草图和关系操作思路；本项目不加载其加载项。
- [claude-code-engineering-skills](https://github.com/cyounghabs/claude-code-engineering-skills)：API 方法参考。

Python 依赖：[pywin32](https://github.com/mhammond/pywin32)、[Pillow](https://github.com/python-pillow/Pillow)。