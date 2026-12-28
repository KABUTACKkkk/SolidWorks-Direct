# 0.9.0 项目、续建和迁移

沿用 [主参数任务](integrity.md) 和 [装配接口](assembly.md)。以下命令使用入口定义的 `$sw`。总装复杂或分阶段交付时用 project。单件 build、普通 assemble 不记录 project 检查点。

## 可直接验证的任务

另存为 UTF-8 `联动.json`。示例有一根阶梯轴的两个分离圆柱模块，用直径 D 和间隙 gap 联动。两个圆柱端面之间留 gap，在本例中属于定位演示。实际设备的轴向定位面和间隙需按设计修改。

```json
{
  "master":{"D":24,"gap":2},
  "derived":{"R":"D/2","R2":"R*0.75","offset":"gap+20"},
  "limits":{"D":[10,50],"gap":[0.5,5]},
  "positive":["R-R2"],
  "modeling_mode":"engineering","mode":"strict",
  "template":{
    "project":"双圆柱参数联动","file":"双圆柱.SLDASM",
    "parts":{
      "基座":{"ops":[["circle","外圆","=R"],["boss","基体","外圆",20]],"expect":{"size":["=D","=D",20]}},
      "轴段":{"ops":[["circle","轴径","=R2"],["boss","轴体","轴径",10]],"expect":{"size":["=2*R2","=2*R2",10]}}
    },
    "items":[["base","基座",0,0,0],["shaft","轴段",0,0,"=offset"]],
    "mates":[["concentric","base",["=R",0,0],"shaft",["=R2",0,0],true],
             ["distance","base",[20],"shaft",[0],{"value":"=gap"}]]
  }
}
```

```powershell
& $sw dependencies .\联动.json
& $sw validate .\联动.json
& $sw project .\联动.json
$root = 'D:\SW模型\双圆柱参数联动'  # 按返回的 folder 替换
& $sw stale "$root\task.json"
& $sw sync "$root\修改参数.json"
```

在项目目录复制 task.json 为 修改参数.json 并改 D 后再执行 sync。完成原版本存档，关闭同名文档。脚本按解析后的定义复用未改动、无外链的已核对零件，改动件重建，输出新版本。旧版始终保留，失败时继续使用旧版。既有 CAD 文件哈希改变会阻止 sync，先将人工设计变更合并到新任务再另建版本。

dependencies 返回计算顺序、直接依赖、各件涉及的传递参数和原生方程键。跨件的 `=R` 与 `{D}` 由 Python 在 project/sync 时展开。SW 文件内需要直接联动的尺寸用单件 equations，例如 `{"孔距":"{D}mm","D1@定位草图":"\"孔距\"/2"}`，并在 expectSI 给出预期米或弧度值。键必须匹配实际 SW 尺寸。程序按双引号引用预检循环和排序，求值后重建回读，出错恢复原表。只有文件内方程在 SW 中直接生效。外层规划字段和草图策略优先于 template 的同名字段。多部件不得通过全固定来满足验收。

## 连接中断及局部修复

```powershell
& $sw project "$root\task.json" --resume $root
& $sw repair .\修正任务.json --resume $root
```

- 根目录保留 task、progress、manifest 三份 JSON，方便沿用审计与 sync。详细日志在 .sw-direct，包括 planning、parameters、单件 audit、sketches、mass、flow 和 failure。旧项目仍可读取根目录 audit。
- progress 通过同目录临时文件和原子替换更新。包含 PID、目录、任务指纹、模式、参数、状态、步骤、最后保存路径、剩余文件、已完成特征与草图、组件、配合、干涉和派生文件校验。中断时以已写入的检查点为界。未保存的局部特征不会自动写盘。
- 保留异常现场。请先处理同名文档，妥善保留未保存的人工修改。恢复必须使用原目录、原任务、未完成状态。重连后逐件核对磁盘哈希和 SW 实际重建结果，包括特征、草图、体积、包围盒、显式尺寸、原生方程、命名实体检查。装配核对组件名、引用、姿态、配合、干涉和指定运动采样，不重插已确认组件。未登记的同名输出或变更文件会拦截自动续建。
- 需要修正操作、存在未登记产物或不便在原目录继续时用 repair。根据 failure 中的失败操作在独立任务中局部修正，保留原始验收要求。repair 对失败项目已登记的源文件核验哈希，在独立版本复制符合条件且设计未变的零件，重建故障零件和装配，重新验收。不会猜测并修改原始设计，也不会在半完成的未保存文档内自动重放特征。完成项目改用 sync。
- 分阶段检查覆盖草图与特征、实体及尺寸、插入及配合、子装与总装干涉、总装最终保存重开。间隙使用 motion.clearances 和 minimumGap，按给定采样角度测量，minimumGap 代表预期最小值，允许差小于 0.001 mm。静态或离散结果不能证明连续运动无碰撞。

## 交付和迁移

```powershell
& $sw pack $root
& $sw check-pack 'D:\迁移测试\解压目录'
```

pack 仅对已生成 manifest 的项目工作。检查源件、受管派生件哈希，在项目旁新建 -delivery.zip，封装清单文件及 task/progress/manifest，逐文件读回。压缩包可能含原路径和设计参数。未列入清单的文件及临时日志不会自动打包。保留原工程用于续建。完整解压到空目录，关闭同名模型并连接运行中的 SW，再用 check-pack 核对包内校验表、重复内容和 SW 解析的引用是否全部落在本包内。check-pack 拒绝缺失和外部引用，不改写引用路径。若仍指向原目录，运行 & $sw relocate 'D:\迁移测试\解压目录'。命令先核对清单，在旁边另建 _linked_ 随机后缀的独立交付副本，按唯一源文件名重定向，更新该副本的文件哈希并核对 SW 引用。对返回的 folder 再运行 check-pack，打开总装逐件复核。只处理已核对的普通同名本地文件，迁移结果用于交付，不在副本上续建。最后在目标 SW 中重开总装确认配置和配合。此检查不覆盖外部材料库、模板或宏依赖。
