# 目的、拆分和运行

复杂任务由当前模型先列设备组成、用途、拆分原因、多实体与子装、采购单元、标准件、主参数和从属关系、装配基准、安装面与配合、已知值与估算值及来源、运动自由度、顺序、验收方法。用户指定拆分和字段优先。只有影响关键结果的歧义才追问。plan 不读取 CAD。示例文件均在 examples 下。

|modeling_mode|意图与分组原则|同一六段设备示例|
|---|---|---|
|schematic|论文插图、设备布局、示意图、展示模型、大概外形、原理展示、简单画一下。按展示单元合并，保留所需内部、运动、单独控制和拆装关系|schematic.json，支座至法兰一件，轴及电机外形一件|
|engineering|默认。设计一下、按照图纸建模、画个装配体、结构优化、设备改造、安装验证。按功能、焊接、维修和运动拆分，采购件保留接口和安装面|engineering.json，固定支座、封头和筒体合件，另有法兰、轴、电机|
|manufacturing|拿去加工、实际生产、出零件图、加工图纸、生产制造、完整 BOM。按加工和采购单元管理，焊件可用切割清单|manufacturing.json，六个单独文件，仍是包络测试件|

200 L 釜可在展示时合并筒、夹套、保温筒和封头。工程阶段分出可拆釜盖、搅拌机构、电机、减速机和阀。生产时按真实毛坯、焊缝、切割清单和图号细分。示例不作为通用结构模板。三模式均应保留用户要求的精度、参数和约束。

## 调用

以下命令从技能根目录运行。项目文件名在当前 SW 实例内须唯一，示例复用前先检查输出目录。
```powershell
$sw = ".\scripts\sw.ps1"
& $sw plan .\examples\engineering.json
& $sw validate .\examples\engineering.json
& $sw assemble .\examples\engineering.json --pid 1234
& $sw plan .\examples\group.json --output .\合件任务.json
& $sw build .\合件任务.json --pid 1234
```

- intent 放原始意图。显式 modeling_mode 优先。混合意图未指明时关键词依次检查制造、示意、工程，否定或复杂语境由当前模型复核。parts 内可单独指定 modeling_mode。显式 parts 和 items 保留原拓扑，不擅自合并文件。
- structure.components 是逻辑组件字典。单件可给 kind、reason、solids、modeling_mode、display_group、weld_group、manufacturing_unit、purchase（采购单元名）、moving、service、independent。split_as 强制指定输出分组。structure 可另给 known、estimated、datums、interfaces、acceptance 等描述。
- plan --output 对 group.json 类片段进行实际分组，要求同组坐标以同一原点表达、名称唯一、每段独立。自动把后续首个凸台/放样/旋转/扫描改为不合并操作，累加实体数。跨实体布尔、不同坐标、作用范围及复杂工艺由当前模型显式编排再验收。多文件须给 file、按分组名提供 items 和真实配合。输出是编译后的独立任务，拒绝覆盖。复杂主参数任务保留原 master 模板，编译展开后的常量不能代替参数关联。
- 草图 mode 默认 engineering，明确要求全部草图全定义用 strict。precision 记录工程要求，实际判定用 expect、expectSI、bodyCheck、geometry_checks 和具体公差，程序不会把精度描述自动转换为全部验收规则。示意模式不会放松这些规则。
- visualization 为 visible、balanced（默认）、batch。用户说全程可见或就在当前 SW 窗口时指定可见实例和 PID。visible 逐步刷新、缩放，拒绝隐藏视图，禁止批量插入。balanced 使用正常界面和阶段性刷新；batch 优先减少刷新，批量放置需显式 bulk=true（默认配置），走 AddComponents3 并核对每件变换。单进程一次任务只连接一次，不常驻持有 COM。
- 默认 window_limit=2，按本次项目窗口计，不含原有文档。逐件建模验收保存后先关独立窗口，插入时按需加载，释放后检查组件实际引用，最后保留总装。设 1 时装配需 bulk，visible 建议至少 2。装配引用可在无独立窗口时仍加载。原有窗口、文档数、系统资源和 Python 接口计数分别记录，不能相互替代。
- .sw-direct 下 JSONL 存窗口、已加载文档、CPU（相邻样本按逻辑核归一，首样为空）、工作集 MiB、GDI、USER、句柄、Python 接口数、响应、采样 COM 耗时、保存及重开用时。resource_limits 可按实测给 rss_mb、cpu_pct、gdi、user、handles、com_ms 上界。采样触发后保留现场，已提交的 project 检查点可以恢复。无未验证的系统危险阈值。同步 COM 阻塞期间不能强制中断，另用 diagnose 排查前台、PID、会话、提升状态、ROT 和疑似弹窗；未注册、启动中和失联可能需要人工区分。

