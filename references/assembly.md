# 原生装配 0.9.0

以 `& $sw assemble .\job.json` 生成新总装。需断点恢复时用 project，并保留任务、检查点和全部引用。执行前以新的目录、文件名试验。旧例 [Aero12](aero12.json) 保留其显式锁定和转动约定。

## 任务字段

- project、directory 和 file 遵循[基础](jobs.md)，file 用 .SLDASM。parts 从名称映射到零件定义，含 ops、可选 params、solids、color（RGB 各 0 至 1）、material 和 custom_properties。已有独立零件可用含 reuse（绝对路径）、sha256、可选 solids 和 modeling_mode 的定义，复制后核验，不改源件。
- items 每项为 [实例键,零件或子装配名,x,y,z,可选旋转]。平移 mm，旋转用右手行向量 3×3 矩阵、9 个行主序数或 {"axis":[0,1,0],"deg":45}，缺省为单位矩阵。subassemblies 按依赖顺序提供子总成名到 items、mates 等的映射。首件固定，后续按设计配合。多个实例直接引用同一名称。configurations 可映射实例键到已有配置名，按面配合需要文档激活配置与引用一致。
- mates 每项 [类型,A,面A,B,面B,可选参数]。A、B 为实例键，子件用 总装实例键/子件文件名（不含后缀）或 SW 实例名，逐层解析，重名拒选。局部 [半径,轴心x,轴心y] 匹配 Z 向圆柱，[z] 匹配水平面，相同参数取最大面。区分同位置多面或任意姿态用[面过滤器](native.md)，必须唯一。
- 装配前逐件保存和释放，插入时按需载入，插入后释放独立窗口并检查引用。只释放本任务中保存且干净的文件。若有脏引用或用户切换活动文件，停止检查。保留引用文件、相对位置和后续检查所需日志。

## 机械配合

优先用 joints 编译常用面组，再酌情补充 mates，不能重复约束。以下是可直接建模的最小例，柱销与基座端面接触并同心锁转。

```json
{
  "project":"柱销试装09","file":"柱销总装09.SLDASM",
  "parts":{
    "基座09":{"ops":[["circle","端面",20],["boss","座","端面",4]]},
    "销09":{"ops":[["circle","端面",3],["boss","轴","端面",12]]}
  },
  "items":[["A","基座09",0,0,0],["B","销09",0,0,4]],
  "joints":[{"type":"shaft","a":"A","b":"B","axis":[[20,0,0],[3,0,0]],"end":[[4],[0]],"lock_rotation":true}],
  "mates":[]
}
```

- shaft 用同心和端面定位。如允许自转，请声明运动。bolt 默认锁转。flange 和 motor 再以 orientation 给出定位面组做平行配合，禁止重复锁转。support 用 planes 三组互相独立的 [面A,面B,可选距离]。对称支座用 width 或 symmetric。刚性焊接整体优先多实体或子装配。
- coincident、concentric、parallel、perpendicular、tangent、distance、angle、limitDistance、limitAngle 走 AddMate5。同心末项可直接给布尔值锁转。参数示例 {"value":15,"min":0,"max":30,"align":2,"flip":false}。距离 mm、角度 °，限位须给上下界，常值只给 value。初始位姿须与目标一致。lock 以空数组代替面，写 {"reason":"焊接后刚性联动"}，旧任务无理由时报告待复核，程序不自动降级为锁定。
- gear 选两圆柱并给 {"ratio":[20,40],"reverse":false}，screw 给 {"pitch":2,"reverse":false}（每圈 mm），symmetric 给 {"plane":["中板",[0]]}，width 给 {"width2":[30],"tab2":[10]}，A 是槽，B 是凸片，补充两者各自另一侧面，默认居中。四者使用 CreateMateData 和 CreateMate，仍须单独验证实际传动、行程及方向。

## 原生阵列和镜像

patterns 为数组。先对种子建立真实配合。count 包含种子。圆周给基准轴名或带同轴圆边的圆柱面，angle 为总角度。线性用平面等指定方向，spacing 为间距 mm。reverse 反向。孔驱动和特征驱动引用已有可驱动阵列的特征名。镜像仅复用同文件并按组件原点对齐，不创建相反手性派生零件。例子各自独立，填入已存在的实例和特征。

```json
[
  {"type":"linear","seed":"支座","direction":["底板",{"plane":[[1,0,0],100]}],"count":3,"spacing":50},
  {"type":"circular","seed":"耳座","axis":["筒体","中心轴"],"count":4,"angle":360},
  {"type":"hole","seed":"螺栓","feature":["法兰","孔阵列"],"count":20},
  {"type":"feature","seed":"销","feature":["导轨","线阵列"],"count":6},
  {"type":"mirror","seed":"挡块","plane":["底板",[0]],"orientation":0}
]
```

可加 name 和 expected。expected 为除种子外各实例 [x,y,z,旋转] 数组，按位姿集合回查。关键部位务必提供。缺省仅检查数量、引用、配置、约束、特征、重开前后位姿一致性，不能证明阵列方向符合意图。重复识别使用真实路径、配置、平移、旋转、镜像和实例名，不以同原点合并。报告 components 为显式实例，pattern_members 为新增阵列成员，instance_count 是该层总计。

## 位姿、自由度和碰撞

- 静态要求全约束。回查配合数、重建、错误、警告和压缩状态。allowed_motion 可用 {"滑台":{"tAxis1":[1,0,0]}} 约束返回的自由轴，支持 rAxis1、rAxis2、tAxis1、tAxis2。若只填 {"滑台":"待调试的单向导轨"}，只要求欠定义并记录原始 DOF，不证明自由度数量或方向。运动态与展示态分别用独立版本，展示态增加必要定位后取消运动声明。无自动配置切换。
- motion 示例 {"driver":"Group","followers":["Group/Shaft"],"axis":[0,0,1],"origin":[0,0,0],"start":0,"end":40,"step":10,"clearances":[["Group/Shaft","Base",0.2]]}。默认为相对初态旋转 °，kind 设为 translation 时改为沿轴平移 mm。clearances 可附最小、最大间隙 mm。含末值，验证显式顶层件和列出的从件，再恢复。rotating 兼容旧单位姿态绕 Z 轴试转 15°。静态检测忽略重合接触，离散采样有干涉不通过。两者均无法证明全程无碰撞。
- geometry_checks 示例 [{"normal":["A",{"plane":[[0,0,1],4]}],"expected":[0,0,1]},{"coaxial":[["A",{"radius":20}],["B",{"radius":3}]]},{"gap":["A","B"],"min":0,"max":0.001}]。按零件局部面定位，用总变换检查世界法向、同轴及间隙。可选 tol_deg、tol_mm 和 same_sense。封头方向另用 bodyCheck 实测极值和特征点。
- SDK 的 solidworks_direct.frames.Transform.plane(o,n,x) 定义局部系，child.then(parent) 按行向量复合。point、vector、inverse 分别变换点、向量、反求变换。Transform.sw(ArrayData) 转换 SW 米制刚体变换，array() 反向转换，mirrored 识别负行列式。插入时仅接受右手旋转，镜像单独处理。

## 验证边界

见 [0.8 实测](status.md) 与本次验收报告。新增接口以本机 2024 互操作库和枚举为依据。离线运行 python -B -m unittest test_assembly09，含历史任务和模拟 API 调用。实际配合求解、参数方向、配置、生成阵列的约束状态和引用均以本机实测为准。参考 [原生组件状态](https://help.solidworks.com/2024/English/api/sldworksapi/SOLIDWORKS.Interop.sldworks~SOLIDWORKS.Interop.sldworks.IComponent2~GetConstrainedStatus.html)、[线性组件阵列](https://help.solidworks.com/2024/English/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.ILocalLinearPatternFeatureData.html)、[圆周组件阵列](https://help.solidworks.com/2024/English/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.ILocalCircularPatternFeatureData.html)。


