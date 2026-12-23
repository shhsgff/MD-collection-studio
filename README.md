# Master Duel Collection Studio 1.1.1

Windows 便携版。程序用游戏画面和鼠标逐格采集，每次扫描从空库开始。以游戏显示的卡名建立条目，保留每格原图和数量。无需导入卡名库，无需 API。

**[直接下载 Windows 单文件版 EXE](https://github.com/shhsgff/MD-collection-studio/releases/download/v1.1.1/MDCollectionStudio-1.1.1-Windows-x64.exe)**

[下载 Windows 便携包](https://github.com/shhsgff/MD-collection-studio/releases/download/v1.1.1/MDCollectionStudio-1.1.1-Windows-Portable.zip) · [版本说明和校验文件](https://github.com/shhsgff/MD-collection-studio/releases/tag/v1.1.1)

## 选择下载文件

- **单文件 EXE** 适合直接使用。英文 OCR、Python 和三张定位图已放入程序。运行时会先解包到临时目录，启动可能需要几秒。
- **Windows-Portable.zip** 适合保留完整文件夹。完整解压后运行里面的 MDCollectionStudio.exe，保留 templates、dependencies 和 _internal。
- **Source code 或 Code → Download ZIP** 是开发用源码，包含 app.py 和 Start.bat，需要另外准备 Python 依赖与 Tesseract。ocr_engine.py 只负责调用引擎。若出现「未找到 OCR 引擎」，建议直接下载上方单文件 EXE，无需重装依赖或重新框选。若已有完整的便携包，也能在设置中选择其中的 dependencies/tesseract/tesseract.exe。

## 首次使用

1. 把单文件版放在可写目录，双击 `MDCollectionStudio-1.1.1-Windows-x64.exe`。原有库存文件可在「打开旧表格」中读取。
2. 打开英文版 Master Duel，在 Deck → Edit Deck 中只显示已拥有的卡牌，清空其他条件，滚到顶部。让游戏窗口完整显示在主屏幕，关闭弹窗。
3. 点 **试扫第一张**。程序切回游戏，倒数 3 秒后自动点击首个有图案的卡位。若 Windows 没有切换窗口，请在倒数时切回游戏。核对结果中的卡名和普通、闪卡、皇家数量，例如 3/0/0。试扫不会作为全量库存。
4. 点 **开始自动扫描**。扫描期间让程序控制鼠标。屏幕中央显示进度。按 **Esc** 可提前结束并查看已保存结果。切出游戏或将鼠标移至屏幕角落也会触发保护。
5. 在结果窗口查看 **卡名汇总**、**逐卡记录** 或 **运行记录**。双击逐卡记录看详情图。点 **打开本次目录** 可找到文件。可打开原版导出工具的 CSV，编辑汇总后另存 CSV 或 Excel 副本。

## 原版分区和窗口变化

沿用 [Master Duel Collection Exporter](https://github.com/fenn7/Master-Duel-Collection-Exporter/tree/02a4e0f07a93778bad780f8502358c37d968fbef) 的三张定位图和分区算法。

| 游戏区域 | 用途 |
| --- | --- |
| 右侧 Text Search 和筛选栏 | 由 header.PNG 定位。取原版 2% 边距、93.5% 宽度，按 6 列和 5 个可见行区间估计卡位中心。 |
| 左上角详情栏 | 由 card_header.PNG 定位。分别提取卡名、属性图标、持有量、可分解数量和详情截图。 |
| 数字上方的三角指针 | 由 count_header.png 辅助定位。优先读取三项数量。只有指针下的单项读数时保留为待核。 |
| 中间卡组编辑区 | 仅用于显示进度，不参与卡牌定位和翻页判断。 |

基准尺寸为 1600×900。程序按游戏客户区的实际像素缩放，排除标题栏和识别到的对称黑边。窗口位置或尺寸变化时，先停止点击，重新定位并核对对应位置的卡图。只有确认仍在同一屏才按原来的行进度继续。自动定位失败时请查看提示，设置中仍可选用旧手动布局。

**查看定位图** 中的绿色网格表示估算的列表，黄点是点击中心，左侧框显示各识别区域。排查时先检查这些位置。截图仅保存在本机。

## 扫描为何会停

- 每个新卡位点击一次。左侧效果文字滚动不会触发右侧翻页。移动卡名最多取三帧，只有明确的词语重叠才尝试拼接并标为待核，无法拼接则保留截图。
- 只用右侧网格测量滚动。对亮度变化、重复行、往返页面、模糊位移和未新增卡位设置保护。若连续 10 格读不到卡名、连续 5 屏没有新卡位或返回近期页面，停止并展示部分结果。同名卡本身不会触发停止。
- 连续两次滚动未动后，在最后一个有图案的卡位再点击三次。位置、标准化卡名和三项数量必须与原记录完全一致。验证点击不入库。末张读不清时不会改用前一张。
- COMPLETE 表示通过上述终点检查。REVIEW_REQUIRED 表示已到末端，存在同名或待核记录。PARTIAL 表示提前停止。PREVIEW 仅试扫首张。ERROR 表示未能启动。请查看具体原因。

## 数据与限制

每次运行使用独立的 `exports/时间戳` 目录，便携包不上传扫描记录。扫描大量卡牌会产生较多 PNG，请留意磁盘空间。

| 文件 | 内容 |
| --- | --- |
| scans.jsonl、scans.csv、cards | 逐格追加记录，保留同名卡、待核卡、卡图、属性与详情。JSONL 每条写入后刷盘。 |
| library.json、collection.csv | 以首个识别到的卡名为库名。仅归一化大小写、空白和 Unicode 兼容形式。不查外部库。首条、每 60 条及退出时刷新。 |
| variants.csv、conflicts.csv | 卡图变体和冲突的辅助记录。 |
| report.json、layout.json、layout.png | 本次状态、原因和开始时的自动定位。出现程序异常时可能生成 traceback.txt。 |

同名多格保留每次观察。相同的三项持有量只计一次，互相矛盾或缺失的数量留空待核。属性图用于人工核对，不改变库名。效果文字仅保留当前可见截图。程序无法保证所有动态图、异画、长卡名或空槽都识别准确，结束状态不证明库存无遗漏。

本工具非 KONAMI 官方软件，仅使用屏幕截图和鼠标操作。请先确认游戏规则允许，勿在对战、购买或交易界面运行。测试版未签名。

## 开发与验证

使用 Python 3.12，安装 `requirements.txt` 后运行 `python -m unittest discover -v`。在 Windows 上使用 `Build.bat` 构建需预装 Tesseract。GitHub Actions 自动打包，分别把单独一个 EXE 和解压的便携包放到含中文与空格的目录，隔离系统 OCR，以 `--self-test` 启动打包后的程序验证界面恢复、读取模板、英文 OCR、CSV 和 Excel。测试使用合成画面和原版定位图，尚未在真实游戏内完成全库存实测。第三方来源见 THIRD_PARTY_NOTICES.md。
