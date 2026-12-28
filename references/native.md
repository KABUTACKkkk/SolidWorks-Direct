# 原生草图与机械特征

沿用 ["操作","唯一名",参数…]，以下省略名称。所有轴向与点坐标遵循右手系。可选参数按顺序传，必要时用空数组或 null 占位。

|操作|参数及含义|
|---|---|
|datum|基础面、偏移 mm、可选轴名。有轴时第二参数改为绕轴角度 °。基础面可用 XY、XZ、YZ 或先前基准面名|
|plane3 / normal|分别为三点 A B C，或原点、法向、可选局部 X 提示。生成辅助三维点草图和基准面|
|direction / coordinates|原点、方向向量，或原点、XYZ 欧拉角数组。后者创建 SW 坐标系|
|sketch|面、图元数组、关系数组、尺寸数组、局部框架、连接点、用于方向检查的轮廓采样。后五项可选。面也可为正 Z 偏移数值或 3D|
|foil|面、参数字典、可选局部框架。生成贯穿上下表面的插值样条，尾缘有厚度时补直线|
|loft / hollow|依次给截面名数组、可选引导曲线名数组。实体或切除。连接点默认首条实体曲线起点。闭合轮廓需有相容拓扑|
|revolve / revolveCut|草图、轴、角度 360、反转 false|
|fillet / chamfer|相邻面过滤器对的数组、半径或距离、倒角可选夹角 °。匹配所有对应边，零匹配或创建失败会报错|
|pattern|单个种子名或特征名数组、轴、数量|
|sweep / sweepCut|轮廓、路径、可选引导数组。路径为 2D、3D 草图或螺旋线。起点要与轮廓面相交|
|helix|圆草图、螺距、圈数、顺时针 true、反向 false、起角 0|
|shell / thin|壁厚、可选移除面过滤器数组、向外 false，或轮廓名、拉伸长度、壁厚|
|linear / reflect|种子、轴、数量、节距、可选反向，或种子、镜像面|
|wizard|面上点、tap/bore/sink/clearance、规格字符串、孔深、可选 ISO 紧固件枚举、可选最多 12 个 SW 原生 Value 参数（SI）。依赖本机孔库，公制示例 M6x1.0|
|separate / combine|草图、深度（不合并拉伸），或 add/subtract/intersect、主体名、工具实体名数组。用任务 solids 指定预期实体数|

## 图元

每项也是数组，点为 [x,y] 或 [x,y,z]。point 点，line 和 center 两端点，poly 和 loop 一组点，rect 两角，centerRect 中心和角，polygon 中心/半径/边数/可选初角，circle 圆心和半径，ellipse 中心/长轴端点/短轴端点。arc3 依次起点、终点、弧上点。arc 圆心、起点、终点、方向 ±1。mirror 镜轴两点、子图元数组，生成反射几何，原图另给。多环直接并列。

spline 依次为点数组或 CSV/TXT/JSON 路径、变换字典、闭合布尔值。文本无表头，每行 2 或 3 个数，支持空格、逗号、分号和 # 注释行。JSON 为点数组。变换支持 scale、angle、axis、offset，先缩放再转动平移。样条按整组双精度坐标调用 COM，折线逐段写入并关闭即时显示。2D 坐标默认采用 SW 面内系，plane3 和 normal 自动使用构造框架，也可显式传 [原点,法向,X提示]，实测面变换后拒绝离面点。

关系如 [["horizontal",0],["coincident",[0,"End"],[1,"Start"]]]，索引从 0 开始，矩形等展开后计数。支持 vertical、parallel、perpendicular、tangent、concentric、symmetric、fixed。尺寸如 [[[0],[3,2],4]]，表示选择第 0 个图元，在 [3,2] 标注 4 mm。约束模式、闭合数、尺寸类型和 obround 见[参数与审计](integrity.md)。关系由求解器处理，必要时另核对关系数量及尺寸。

```json
[["datum","P","YZ",15],["foil","A","P",{"chord":10,"thickness":0.13,"angle":35,"offset":[0,12],"camber":0.03,"peak":0.4,"edge":0.02},[[15,0,0],[1,0,0],[0,1,0]]]]
```

foil 的 chord 为弦长，thickness 为厚弦比，angle 相对局部 X，offset 定位半弦，camber 和 peak 为相对弯度和位置，edge 增加尾缘相对厚度，n 为每侧分段。可传 sides=[上侧点列,下侧点列] 替代解析曲线，均从前缘到尾缘，归一化 x，y 乘 thickness 再乘弦长。SDK geometry.section 返回两侧，joins 检查衔接，Frame.world/local 互转。轮廓按采样点检查面积、明显相交和相邻弦向，最终检查重建、实体类型和 Check3。不能穷举曲面奇异点。

过滤器可组合 feature、radius、cylinder=[轴上一点,方向]、plane=[法向,沿单位法向的有符号距离]。例如 ["fillet","Blend",[[{"radius":15},{"plane":[[0,0,1],12]}]],0.5]。


## 0.9 原生多实体

将实体预期数写入单件任务的 solids，未写仍严格检查 1 个，参数编辑及回滚沿用最近一次验收的数量。每次创建特征即读错误和警告，重建后复核特征、草图、实体有效性。独立 build 在保存重开后再验。不要把图元数量当作实体数量。

```json
{
  "project":"双体演示09",
  "file":"试样.SLDPRT",
  "solids":2,
  "ops":[
    ["circle","左截面",8],
    ["boss","左拉伸","左截面",10],
    ["body","红色筒","左拉伸",{"rgb":[1,0,0],"transparency":0.2}],
    ["circle","右截面",5,25],
    ["separate","右拉伸","右截面",10],
    ["body","蓝色筒","右拉伸",{"rgb":[0,0,1]}],
    ["bodyCheck","右筒定位","蓝色筒",{"bounds":[[20,-5,0],[30,5,10]],"on_surface":[[25,0,10]],"projections":[[[0,0,1],0,10]]}]
  ]
}
```

实体按当前名称查找，找不到名称才按特征的所有面反查唯一实体。特征跨多个实体、被后续操作完全消耗或已改名时，必须重新定位。布尔运算先按原名查找全部参与体，再按最终结构重新执行 body。镜像、分割、切除可能导致名称变化，建议最后命名及赋外观。

|操作|名称后的参数|
|---|---|
|separateRevolve、separateLoft、separateSweep|和对应的 revolve、loft、sweep 相同，关闭合并|
|scopeCut、scopeBoss|轮廓名、实体名数组、深度、可选 reverse。切除 null 深度贯穿。默认沿原 boss/cut 方向，反向传 true|
|body|源实体名或唯一特征名、可选属性字典。操作名作为实体新名字，rgb 和 transparency 为 0..1，可给 material 和材料库 database。材料通过 IBody2 设置，外观另行回读|
|bodyMove|实体名数组、平移向量 mm、额外复制数 0、XYZ 旋转角数组 °、旋转中心 mm。平移与旋转分两步|
|bodyMirror|实体名数组、面名、可选是否合并，默认 false|
|bodyLinear、bodyPattern|实体名数组、轴名、含种子的总数、线性节距 mm 或圆周总角度 °（默认 360）、可选反向|
|split|切割基准面、拆分后的总实体数。原件内保留分割体，不写出外部文件|
|bodyCheck|实体名、验收字典、是否在最终重建后复验（默认 true），只验中间状态传 false|
|sketchNormal|平面草图名、预期正法向、可选角度容差 °（默认 0.001）|

bodyCheck 的 bounds 为三个方向的极小点和极大点，projections 按带符号轴给出预期最小和最大投影，on_surface 为必须落在实体表面的点。三者共用 tol mm，默认 0.001。旋转和封头凹凸方向要在非对称部位选多个辨向点，同时检查轴向投影，中心对称体单看包围盒无法辨向。另可给 volume（mm³）、volume_tol、material、rgb、transparency、mass_kg、mass_tol_kg。体积之和与总量交叉核对，材料及作用范围无法核实时不把默认密度当作实测质量。

## 0.9 草图与制造

- sketch 的 closed 后可附 auto_define=false，禁用自动补约束，仅靠显式关系和尺寸求解。默认兼容旧任务，仅在普通二维草图欠定义时补约束。禁止批量固定。草图 mode=strict 要求原生全定义，样条控制数据不能抵消欠定义。
- 关系新增 coradial、horizontalPoints、verticalPoints、alongX、alongY、alongZ、mergePoints、pierce。选择可用 "origin"、[0,"Center"]、[0,"Major"]、[0,"Minor"]、[0,"Spline",1]。如 [["coincident",[0,"Center"],"origin"]]。三维方向关系使用 alongX 等。几何关系依赖选中对象类型，完成后检查审计记录中的关系数和求解结果。
- 尺寸可写 [[0],null,16,"diameter","内径"]。位置 null 时根据几何边界和已有标注布置外侧标注，不能保证字体外框完全无碰撞。已有驱动尺寸可执行 ["nameDimension","管长","D1@筒身"]，后续按 管长@筒身 引用。
- 样条图元可写 ["spline",[[0,0],[4,1],[8,0]],{},false,{"points":{"1":[4,2]},"handles":{"1":{"radial":30,"polar":90,"radius":12}}}]。points 使用 SW ModifyControlPoint 索引，handles 使用 SW 返回的 SplinePointNumber，角度 °、曲率半径 mm。控制点改变后必须按实际截面重新核对连接点、闭合与引导线。
- folder 接收连续特征名称数组，以原生特征树文件夹分组。properties 接收文本字典，仅新增文档属性。不要填入未经确认的制造参数。
- weldment 无参数，创建原生焊件标记。sectionMember 接收骨架草图名、本机绝对 SLDLFP 路径、端部枚举、角度、是否合并。cutList 无参数，更新自动切割清单并将分组名称和实体名写入 events。
- sheetBase 接收草图名、厚度、内弯半径、拉伸长度、K 因子、是否翻转。仅用已知工艺参数。展开应另对照折弯表和实际展开尺寸。
- SDK 在已保存且未修改的 Part 上调用 solidworks_direct.bodies.export_flat(part, 新DXF绝对路径, bend_lines=True) 输出单实体钣金展开。save_body(part, 实体名, 新SLDPRT绝对路径) 用 SaveToFile3 生成带外部引用的派生件，可能激活新文档，调用后重新检查活动文档与引用。整件中性格式导出仍用 exports。

以上列出执行接口，实际验证范围以当前版本报告为准。原生方法签名依据本机 2024 Interop，选择标记可对照 [镜像](https://help.solidworks.com/2024/english/api/sldworksapi/solidworks.interop.sldworks~solidworks.interop.sldworks.ifeaturemanager~insertmirrorfeature2.html)、[拉伸作用范围](https://help.solidworks.com/2024/English/api/sldworksapi/SOLIDWORKS.Interop.sldworks~SOLIDWORKS.Interop.sldworks.IFeatureManager~FeatureExtrusion3.html)、[移动复制](https://help.solidworks.com/2019/English/api/sldworksapi/SolidWorks.Interop.sldworks~SolidWorks.Interop.sldworks.IFeatureManager~InsertMoveCopyBody2.html)。
