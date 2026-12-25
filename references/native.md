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

