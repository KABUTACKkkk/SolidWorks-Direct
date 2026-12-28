# 图纸辅助与生产交付

由当前模型理解机械结构、视图对应、缺失尺寸和建模决策。程序只做本地读图、标定、记录和验证，无云端识别。图片使用 Pillow。PDF 可选 PyMuPDF 1.25.5，Python ≥3.9，本机 Python 3.12 测试。该包采用 AGPL-3.0 或商业双许可，安装 ZIP 不含该依赖。本机通过 scripts/pdf.local 读取已有库目录。迁移后可在专用环境安装适用许可版本，或在同名文件写入受信任包的父目录绝对路径，不从任务 JSON 加载 Python 模块。

运行 `& $sw drawing 图纸.json`。源文件要存在，输出必须是新目录。
```json
{
 "source":"D:\\图纸\\设备.pdf","output":"D:\\图纸\\分析01",
 "renders":{"主视":{"page":1,"dpi":400},"细节":{"page":1,"clip_pt":[10,10,110,80],"dpi":600}},
 "views":{
   "主视":{"calibration":{"points":[[0,0],[400,0]],"value":100,"unit":"mm"},
     "dimensions":[{"name":"外径","points":[[25,20],[385,20]],"note":"主视估算"}]},
   "俯视":{"dimensions":[{"name":"外径","value":90,"note":"第1页标注 Ø90"}]}
 },
 "tolerance_mm":0.1
}
```
页码从 1 开始，PDF 裁剪用页面点，文字框和矢量直线是整页坐标，旋转页需按 rotation 和裁剪偏移复核。analysis.json 中 candidates 仅为含数字的词。图片分区用 clip_px 与 zoom。标定、测量点必须在同一张导出图的像素系；每个视图独立标定。单位 mm、cm、m、in、inch、μm。value 作为标注值；只有 points 时记录估算。标注冲突不自动选用，无标注时交由当前模型判断。原文件、页码、坐标、note 和各次标定保留在结果里。

build 添加 "standard_views":{"正视":1,"右视":4,"俯视":5}。assemble 或 project 用 views。将参考图与投影按同一比例和原点配准后，drawing 可加 "compare":{"正视差异":{"reference":"参考.png","projection":"正视.png"}}。只接受等大图片，输出灰度绝对差和平均值，不能替代尺寸核验。

## 生产信息

在 build 或 parts 添加 "custom_properties":{"零件编号":"A01","类别":"机加工件"}。材料与体级属性见 native 和 integrity。制造任务明确区分机加工、钣金、焊件、型材、铸造、标准和采购单元。按实际需求填写材料、公差、热处理和焊接信息，切勿默认补确认值。按图纸逐面复核刀具进退、装夹空间、孔深、基准、装配顺序和公差链，必要时建立刀具或安装包络做干涉检查。

激活已保存且引用干净的原生零件或装配，运行 `& $sw production 生产.json --pid 1234`。
```json
{"source":"D:\\SW模型\\示例\\装配.SLDASM","output":"D:\\SW模型\\示例\\出图01","estimates":["安装间距"],"confirmed":{},"drawing":false}
```
按文件及配置统计已解析叶件数量，写 BOM.csv 和 review.json，含文档属性、材料质量诊断和已有切割清单。采购子装按采购单元另核，不自动处理排除 BOM、轻化、压缩或多配置切换。confirmed 可列 tolerances、materials、heat_treatment、weld、critical_dimensions、tool_access、assembly_space、holes、fits、interference 的人工核对依据。released 始终为 false。drawing=true 时尝试从当前模型新建第三角法标准视图 SLDDRW，可指定 template 绝对路径。每个需独立出图的零件分别运行。标注、形位、标题栏和工艺要求仍需完善。STEP、X_T、DXF 等见 engineering。
