# 批处理、原生参数和交付

- ops 可混入 {"each":[{"i":1,"r":5},{"i":2,"r":8}],"ops":[["circle","S{i}","$r"]]}。任务 params 为默认值，each 局部覆盖。$key 替换完整值，{key} 插入名称。Python 做坐标推导和循环。
- 原生 equations 为有序对象，例如 {"Length":"12mm","D1@Base":"\u0022Length\u0022"}。先变量后关联尺寸。expectSI 如 {"D1@Base":0.012}，角度用弧度。diameter 如 ["TrimSketch",25] 给指定半径的既有圆加直径尺寸。跨文件变量不会自动同步。parameters.graph(doc) 返回方程依赖，equations(owner,table,expect) 自动重建，失败恢复旧式并删除新增式。set_mm 支持单实体正长度修改。勿改外链方程。
- assemble 的 parts 可将独立零件定义替换为 {"reuse":"绝对路径.SLDPRT","sha256":"完整文件哈希"}。仅复制无依赖文件到新目标，要求磁盘内容已保存，目标名不能与打开文档冲突。局部改参数优先用 copyedit。
- copyedit 直接运行，无需 validate。源文件已保存且当前激活，directory 必须全新。对外部引用用新前缀复制文件，再通过 ReplaceReferencedDocument 逐项改写并检查磁盘依赖和实际装配引用。拒绝同名歧义、缺失或越界引用。仅用于普通已解析本地零件和装配。虚拟、PDM、外部表格及多配置联动不在覆盖范围。失败副本不作交付，重新运行换目录。
```json
{"source":"C:\\path\\to\\Demo\\Base.SLDPRT","directory":"C:\\path\\to\\Demo_copy","changes":{"Base.SLDPRT":{"mm":{"D1@Base":14},"suppress":{"Chamfer1":true}}}}
```
changes 键为原文件名，可传 equations、expectSI、mm、suppress。false 解压缩。日志为新根文件旁的 .changes.json。副本写入目标由事务日志保护，详见[参数与审计](integrity.md)。
- build、assemble 与 parts 支持 exports 数组，如 ["x_t","step","stl","igs",{"ext":"stp","ap":242}]。STEP 默认 AP214，242 走 PublishSTEP242File，需对应 MBD 许可。平面 DXF 限保存过的零件，如 {"ext":"dxf","face":{"plane":[[0,0,1],0]}}。导出拒绝覆盖并恢复 STEP 设置。装配 STL 分件行为受本机设置影响。
- assemble 可传 views 字典，键为图片名不带扩展名，值含 standard 标准视图编号，rotate 为若干 [水平轴角,竖直轴角]，hide 为实例名数组，section 取 0/1/2 对应前/上/右基准面。零件 image 填视图编号。
- cavity 含 file、ops、tools、可选 split。ops 生成带封口的空流道实体，tools 为依次扣除的总装实例路径，默认取各零件首个实体。split 如 {"origin":[0,0,5],"axis":[0,0,1],"radius":25.35,"height":21.8}。结果为派生实体和 X_T，检查实体、体积、Check3、分区交集和合并后双向差集。断开腔体报错。SDK domains.envelope 创建轴对齐包络，operate 在临时体上布尔运算，derived 可导出单独实体。没有网格、边界条件或求解。
- Python 3.12，pywin32 312、Pillow 13。scripts 目录加入 sys.path 后 import solidworks_direct。test_offline.py 不连接 SW。

