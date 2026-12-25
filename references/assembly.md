# 装配任务

用 assemble 读取单份 JSON。再次生成需更换项目和输出文件名，避免与已打开文档重名。

- project 和可选 directory 沿用零件规则，file 为新 .SLDASM。parts 按名称映射到含 ops 的[零件定义](jobs.md)，可加 0 到 1 的 RGB 数组 color。组件与总装同目录。
- items 每项为 [实例键,零件或子装配名称,x,y,z]，单位 mm，所有初始姿态同向。固定首件。subassemblies 按生成顺序提供子装配名到 items、mates 的映射。
- mates 每项 [类型,实例A,定位A,实例B,定位B,可选锁转]。concentric 通过局部 [半径,轴心x,轴心y] 匹配 Z 轴圆柱面，coincident 通过局部 [z] 匹配水平面。同一候选组优先最大面积，不适用于需区分同位置多面的场景。lock 用两个空数组固定相对位姿。子装配的零件用 实例键/零件名 指定，子件名称须唯一。
- 先给出目标坐标，再用配合约束。核对重开后的坐标、约束状态、配合错误及原生静态干涉。需要联动的轴系用刚性子装配。可选 rotating 列出中心 Z 轴转子实例及随动子件，首项为总装级驱动者。以初始单位姿态转动 15° 后还原，检查列出的子件及所有顶层组件。该项不代表整圈扫掠或动力学分析。
- 交付 SLDASM 时保留所有引用文件。原生干涉检测忽略重合接触面。失败可能留下部分生成件，不自动删除。
## 空间姿态与验证

items 可加第六项，为 3×3 右手正交行向量矩阵、9 个行主序数值或 {"axis":[0,1,0],"deg":45}。平移单位 mm。插入后核对位置，给定姿态时同时核对方向。任意面可用[过滤器](native.md)，在零件局部坐标下须唯一，不依赖边号。

配合仍为 [类型,A,面A,B,面B,选项]。新增 parallel、perpendicular、distance、angle、limitAngle。选项可为 {"value":15,"min":0,"max":30,"align":2,"flip":false}，距离 mm，角度 °，普通角度和距离只给 value。限制角走 AddMate5 上下限，已验证限位字段，未做端点运动测试。锁转沿用布尔值。固定首件，刚性联动优先放入子装配。

可选 motion 取代 rotating，例如 {"driver":"Group","followers":["Group/Shaft"],"axis":[0,0,1],"origin":[0,0,0],"start":0,"end":40,"step":10,"clearances":[["Group/Shaft","Base"]]}。角度相对初始姿态，含末值。核对所有顶级件及列出子件位姿，记录每个角度的原生静态干涉组件与体积，可选最短距离。最后恢复并验证。报告 samples，interference 为各角命中数之和。此接口不做连续碰撞或动力学。motion.dofs 返回原生方向状态，motion.distance 返回最短距离和两点。versioned=true 时已有目录自动改用 _v2 等，仍需避免打开同名文档。

