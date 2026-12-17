# Master Duel Collection Studio 1.0.1

独立 Windows 卡牌库存截图识别器。无游戏内存读取、网络抓包、账号密码、AI API 或付费服务。非 KONAMI 官方工具；自动鼠标操作可能受游戏服务条款限制，请自行核对后使用。不要在对战或交易界面运行。

## 下载及运行

**普通用户：** 在 [Releases 发布页](https://github.com/shhsgff/-/releases) 下载 `MDCollectionStudio-1.0.1-Windows-Portable.zip`，或在 [Actions](https://github.com/shhsgff/-/actions) 下载 MDCollectionStudio-Windows-Portable 构建产物，完整解压至纯英文路径（例如 D:\MDCollectionStudio），双击 MDCollectionStudio.exe。请保留整个解压文件夹；不要只复制 EXE。便携包自带 Python 运行时、Tesseract OCR 和 eng.traineddata，不需要另行安装旧软件。下载源码 ZIP 不是下载便携软件。

游戏设为英文、窗口完整位于主屏幕，进入编辑卡组，筛选仅显示已拥有的卡牌，去除其他筛选，列表置顶，点击一张卡显示卡名和 0/0/1 等数量。按界面依次标定右侧列表、第一行第一张/最后一张、第二行第一张、左侧卡名和数量区域。只框完整卡牌，不含间隙，列表框不含滚动条。先测试卡名和数量；若不一致，重新标定。扫描时不移动游戏窗口或鼠标，不切换应用。Esc 或鼠标移至屏幕左上角停止。

## 扫描规则

- 卡名标准化（Unicode NFKC、忽略大小写及重复空白）作为库存字典索引；同一滚动位置不重复计数。
- 独立读取普通/闪/皇家三种持有数量。对同名近似相同卡图且数量一致的重复记录不叠加；同名不同卡图分别保存并标为需复核，估算总量为不同变体的数量之和，同时输出观察到的最大数量。游戏是否按异画分别显示持有数需要实际核对，不能保证自动合计准确。
- OCR 每张卡连续两次读取一致才保存；失败留诊断截图。不会把乱码强制模糊匹配成其他卡名。
- 滚动通过前后列表图像估算位移，连续两次滚动无变化后，对最后一张已确认且仍可见的卡连续点击三次，名称（标准化后严格等于）、数量、位置全部一致才允许结束。没有任何重复卡名数量阈值提前结束。
- 位移不可靠、窗口失焦、识别失败或手动停止，保留已有数据。报告 COMPLETE 仅说明程序的结束条件满足且未记录识别失败，不保证无遗漏（图像、OCR、空槽判断仍可能出错）。
- 每张卡识别后实时保存 CSV（原子替换）；中途退出不会丢失此前写入的数据。

## 输出

每次运行创建独立 exports 时间戳目录：
collection.csv（卡名、估计持有量、普通/闪/皇家数量、变体数、最大观察值、复核标记）、variants.csv（变体证据）、conflicts.csv、report.json、失败截图及错误日志。report.json 的 PARTIAL / REVIEW_REQUIRED 不是完整成功。

## 测试与构建

python -m unittest -v test_inventory
python -m py_compile app.py inventory.py test_inventory.py

Windows 构建需 Python 3.12、项目依赖、PyInstaller 与 Tesseract。GitHub Actions 在打包机上安装 OCR，复制引擎及英文模型到 dist/MDCollectionStudio/dependencies/tesseract，并用包内 OCR 实际识别测试图片；只有构建和测试成功才上传便携产物。源码构建使用 Build.bat（本地需已有 OCR）。尚未在实际游戏中验证扫描准确性。本仓库独立于原 ai-script-studio 项目；自动构建通过后发布 v1.0.1 测试版。发布附件提供 SHA256SUMS.txt 用于校验。第三方组件见 THIRD_PARTY_NOTICES.md。本项目尚未指定源码许可证。
