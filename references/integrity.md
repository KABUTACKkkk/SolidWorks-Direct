# 0.8.0 参数、约束与验收

## 最短路径

```powershell
& $sw audit-sketches .\audit.json --mode engineering
& $sw validate .\task.json
& $sw project .\task.json
& $sw stale 'D:\SW模型\JetFan-55\task.json'
& $sw sync 'D:\SW模型\JetFan-55\task.json'
& $sw mass .\mass.json
& $sw databases 6061
```

audit-sketches 读取当前零件或装配内已解析文档，按路径去重，包括隐藏和吸收草图。未解析组件单列并判未通过。多配置零件只覆盖当前加载配置。输出文件需不存在。未通过退出码 2。项目内的受控翼型需有匹配的 task、progress、manifest，文件未修改且未脏才从记录复核。离开工程或手动改动后会保守标为未验证。外部关系包含与原点的关系，不一定是跨文件引用。dof 空值表示未取得可靠数值。

SW2024 类型库 swConstrainedStatus_e 的 1 至 7 依次为 unknown、under、full、over、no_solution、invalid、autosolve_off。读取失败同样记 unknown。冲突独立取 RelationManager 的 swOverDefining=2，悬空取 swDangling=1，外部取 swExternal=3，断裂取 swBroken=6。关系类型 17/74 表示固定或槽固定。尺寸 DrivenState 2 驱动、1 从动、0 未知。方程控制的尺寸可返回从动，另查 equation_dimensions 和方程依赖。原生状态与 SDK 可控性分别记录。

任务 mode 默认 engineering，普通机械轮廓要求 full；受控 foil 仅当点集可复算时允许欠定义例外，仍记 under。strict 拒绝全部欠定义，relaxed 仅用于初稿。三者都拒绝过定义、冲突、无解及未知。复杂 3D 路径需要补约束或显式选择初稿模式。0.7 模板在新策略下如有普通欠定义会被拦截，不能靠去掉检查交付。

## 约束补充

sketch 关系新增 collinear、equal、midpoint。尺寸项为 [选择列表,标注点,值,可选类型]，类型 length、horizontal、vertical、diameter、radius、angle。孔距选两个中心点。obround 传两端中心和宽。sketch 最后可再传预期闭合轮廓数。直线、弧、样条端点在 0.00001 mm 内归并输入坐标，原生重合关系、共享点与闭合轮廓要分别判断。预检拦截零段、反向重复直线和明显直线交叉，不能完整证明任意曲线不自交。

二维普通草图先添加指定关系和驱动尺寸，仍欠定义才按有限关系掩码调用 FullyDefineSketch，必要时再加原点重合、水平竖直或定位尺寸。空间基准点采用偏移面上的定位草图。样条不批量固定控制点。foil 的 frame 定义截面局部系，datum 设站位，offset 为周向与轴向偏移。leading、trailing 允许指定前缘和尾缘中点，同时指定时由两点覆盖弦长、角度和偏移。实际尾缘两点和采样摘要在 proof 内。普通样条仍需自行约束。

## 主参数任务

项目文件最外层为 master 数值、derived 表达式、limits、positive、template。template 是原 assemble JSON。limits 如 {"N":[2,80,1]}，第三位表示整数；positive 为必须大于零的表达式数组。支持 + - * /、括号和 sqrt，拒绝循环或任意代码。字符串以 = 开头则计算数值，{名称} 插入字符串。原生 equations 使用 SW 表达式和显式单位。示例见随模型交付的 task.json。

project 在新目录运行，已有目录加版本号。按零件验收保存，零件可指定 material、profiles、expectSI、cylinders（以局部 Z 轴为中心的圆柱面直径与片数）、outlet（Z 位置和出口直径）。总装可指定 minimumGap、omit（另导出临时压缩这些实例的简化 X_T）。命名要避免与已打开工程冲突。失败后先看 failure.json；仅同一任务及未改动的已完成文件可以 project 文件 --resume 绝对目录。中途留下未登记产物时拒绝覆盖，需人工检查。简化导出恢复原姿态后保存。

stale 对比磁盘原生源文件、参数、模板和派生 X_T 的哈希。保存后再查。sync 按同目录 manifest 判断，未过期只读返回。改主参数时，在工程目录另存同结构 JSON 并传给 sync，保留原始 task.json。关闭同名文件后运行。按解析后的零件定义复用无引用且未改动的独立 SLDPRT，其余重建，重新装配、验证并按 cavity 重新生成三域。不是后台监听。手工改动 CAD 导致源文件哈希变化时阻止自动覆盖，需先将修改同步进新参数模板，再 project 到新目录。不同文档的同名变量不会自动联动。

copyedit 先复制和重定向，事务临时备份仅覆盖本次写入目标。失败关闭本次副本、恢复备份并核对哈希。禁止改外链方程。独立尺寸用 mm，阵列数等无量纲量用 equations；expectSI 做真实回读，重建检查实体、草图退化及配合错误，多配置或无法关闭副本时需人工复核。

## 材料

material 填本机 SW 库准确名称。databases 传检索字符串，返回各库命中数；materials.databases(app,search) 取完整名称。mass 读取活动文档，详细 JSON 含 m³、m²、kg、kg/m³、m、kg·m²，质心在模型坐标系，惯量张量以质心为参考，方向按模型轴。统计按组件实例计入。缺材料、密度可疑、读取覆盖设置失败或被覆盖均标记，质量不予采信。简化电机等实体的质量只代表所选材料下的几何估值。
