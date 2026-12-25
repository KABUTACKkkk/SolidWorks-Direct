# 一次提交一个独立零件

长度 mm，角度 °，半径参数均为半径。示例为六孔法兰。

```json
{"project":"六孔法兰","file":"Flange.SLDPRT","ops":[
 ["circle","OD",50],["boss","Base","OD",8],
 ["circle","ID",15],["cut","Bore","ID"],
 ["axis","Spin"],["circle","Pin",3,40],
 ["cut","Drill","Pin"],["pattern","Holes","Drill","Spin",6]
],"expect":{"size":[100,100,8],"cylinders":[[6,6],[30,1]]}}
```

每行首项是操作，第二项为唯一名称，后续按下列顺序。下列 circle、slot 位于前视面或正 Z 偏移面，引用先前名称。
- circle 半径、可选 x、y、z，默认 0
- slot [圆心x,圆心y]、中心线半径、全宽、起始角、结束角、可选 z。角跨度小于180°
- boss 草图名、深度。cut 草图名、可选切深，省略贯穿
- axis 创建中心 Z 轴。pattern 种子特征、轴名、总数，整周等分
- loft 或 hollow 传一个有序圆草图名称数组，分别做实体或切除放样
- 可选 edits 为 {"D1@Base":10}，只改长度，expect 按最终尺寸检查
- expect.size 指 XYZ 轴向尺寸，cylinders 每项为 [直径,完整或部分圆柱面数量]，不区分凸台和孔。两类检查均为可选，按模型选用。单实体、草图、特征及重开核验默认执行。
- 用户给定目录时加绝对路径 directory，默认按 project 分目录。file 必须是独立文件名，避免重名。JSON 不执行任意 Python。原生图片和诊断与零件同目录。
