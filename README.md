# ReadTrans 英语精读与翻译

面向英语学习者的 Windows 桌面精读工具：支持导入自己的文章（TXT / Markdown / DOCX / DOC / PDF），中间专注阅读，右侧划词即查、选中即译、一键生成中文全文译文。本仓库不内置任何受版权保护的文章原文与参考译文。

- 版本：V1.1.4
- 运行平台：Windows 10 / 11（64 位）
- 作者：user-lwl
- 主页：<https://www.user-lwl.cn/>
- GitHub：<https://github.com/user-lwl>

## 功能特性

- **文章导入与管理**：支持导入 `.txt`、`.md` / `.markdown`、`.docx`、`.doc`、`.pdf` 格式的英文文章，并可编辑、删除自己的文章；PDF 解析使用宽松许可的 `pypdf`（BSD-3-Clause）。
- **专注阅读**：纸张风格阅读区，启动后默认不自动打开文章，展示空状态引导；支持字号调节、左侧目录显隐、右侧面板显隐、全文搜索过滤，并自动保存字号、面板与窗口等界面设置。
- **划词精读**：选中单词立即查询内置离线词典（ECDICT 精简版，约 6.2 万词条），显示音标、释义、标签，可一键加入生词本并在上下文中复习；中间栏文章标题也支持划词查词与翻译。
- **句段翻译**：如果文章自带参考译文，优先匹配该译文；未命中时使用当前配置的翻译模式生成译文，支持复制译文。
- **中文全文译文**：在右侧“全文译文”页按段落生成纯中文译文（不再重复显示英文原文），包含标题译文；点击或双击任意译文段落可在中间正文中滚动并高亮定位对应英文原段，支持进度显示、停止任务与复制全文；若文章已自带参考译文则直接可查看。
- **翻译模式可切换**：可在“设置 → 翻译服务”中选择：
  - **离线翻译（默认，推荐）**：使用内置 OPUS-MT 英中模型在本机 CPU 推理，不发起任何网络请求；
  - **在线翻译**：联网调用 MyMemory 公共翻译接口，网络不可用时自动切换回离线翻译。
- **可选本地文章库**：仓库不包含任何文章原文或参考译文。`resources/builtin_articles.json` 已列入 `.gitignore`，如你在本地合法准备了对应的文章库数据，可放到该路径以在左侧按年份目录浏览（不随仓库或公开 Release 分发）。
- **翻译缓存**：相同句子与段落优先复用本地缓存（最多保留 3000 条），可在设置中清除缓存。

## 快速开始

### 使用打包版

直接运行 `dist/ReadTrans.exe`，无需安装 Python 或联网（默认离线模式）。

启动后默认不打开文章，可从左侧目录选择一篇文章开始阅读，或点击“导入文章”导入自己的文章。如本地未提供 `resources/builtin_articles.json`，左侧“内置文章”会显示为空，不影响导入与阅读自己的文章。

首次启动时会解压内置资源与离线翻译模型，启动时间略长于后续界面响应；首次翻译会加载本地模型，约需 1–2 秒。

### 源码运行

推荐 Python 3.14（64 位）。安装依赖后运行：

```bash
pip install PyQt5 python-docx pypdf cryptography lxml olefile Pillow pywin32 numpy onnxruntime tokenizers
python main.py
```

源码运行同样默认使用离线翻译；在线翻译仅在设置中主动选择后才会访问网络。

### 运行测试

```bash
python -m pytest -q
```

测试覆盖文本工具与数据模型、导入解析、存储层、离线词典、离线/在线翻译、翻译模式切换，以及离屏 Qt 界面交互。涉及内置文章库的用例仅在本地存在 `resources/builtin_articles.json` 时运行。

### 命令行参数

```text
--version                 打印版本号后退出
--self-test-report PATH   启动后执行自检并输出 JSON 报告
--screenshot PATH         启动后保存窗口截图为 PNG
--offscreen               使用 Qt 离屏平台运行（用于无桌面环境验证）
--data-dir PATH           指定用户数据目录
```

示例（隔离环境验证打包成品）：

```bash
dist/ReadTrans.exe --offscreen --data-dir .cache/verify/data --self-test-report .cache/verify/report.json --screenshot .cache/verify/shot.png
```

## 翻译方式说明

| 模式 | 实现 | 网络要求 | 行为 |
| --- | --- | --- | --- |
| 离线翻译（默认） | 本地 OPUS-MT（MarianMT）en-zh int8 量化 ONNX 模型 | 不需要 | 仅本机 CPU 推理，不发起网络请求 |
| 在线翻译 | MyMemory 公共翻译接口（`api.mymemory.translated.net`） | 需要 | 优先在线翻译，接口失败或网络异常时自动回退离线翻译 |

设置保存在 `settings.json` 的 `translation_mode` 字段（`offline` / `online`），非法值自动回退为 `offline`。查词始终使用内置离线词典，不依赖网络。

如果切换翻译方式后仍看到之前的译文，可以在“设置 → 数据与缓存”中点击“清除翻译缓存”。

### 离线翻译模型

模型文件位于 `resources/translate/`（约 164 MB）：

- `encoder_model_quantized.onnx`
- `decoder_model_quantized.onnx`
- `decoder_with_past_model_quantized.onnx`
- `tokenizer.json`
- `config.json`

模型来源：Helsinki-NLP/opus-mt-en-zh（模型卡标注 Apache-2.0，经 Xenova ONNX 版本转换与 int8 量化），用于本地英汉翻译。`tokenizer.json` 已做兼容性修正以适配 `tokenizers` 运行库。第三方许可详情见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

## 数据存储

用户数据默认保存在 Windows 的 `%APPDATA%\ReadTrans` 目录：

- `user_articles.json`：导入并编辑的用户文章
- `vocab.json`：生词本
- `settings.json`：字号、翻译方式、窗口尺寸等设置
- `cache.json`：翻译缓存

可通过命令行 `--data-dir PATH` 或环境变量 `READTRANS_DATA_DIR` 覆盖数据目录，便于便携使用与测试。

## 快捷键

| 快捷键 | 功能 |
| --- | --- |
| `Ctrl+O` | 导入文章 |
| `Ctrl+F` | 聚焦左侧搜索框 |
| `Ctrl+=` / `Ctrl++` | 增大文章字号 |
| `Ctrl+-` | 减小文章字号 |
| `Ctrl+0` | 重置文章字号 |
| `Ctrl+T` | 切换到全文译文页并在需要时生成全文译文 |
| `Ctrl+B` | 显示 / 隐藏左侧文章目录 |
| `Ctrl+J` | 显示 / 隐藏右侧精读面板 |

## 项目结构

```text
read-trans/
├─ main.py                     # 启动入口
├─ LICENSE                     # GNU GPL v3.0 开源协议
├─ THIRD_PARTY_NOTICES.md      # 第三方组件与数据许可声明
├─ ReadTrans.spec              # PyInstaller 单文件打包配置
├─ build_version_info.txt      # Windows 可执行文件版本信息
├─ readtrans/
│  ├─ app.py                   # 应用启动、命令行与自检
│  ├─ storage.py               # 文章库、生词本、设置与缓存存储
│  ├─ dictionary.py            # 离线词典（SQLite）
│  ├─ offline_translator.py    # 离线神经网络翻译引擎（ONNX）
│  ├─ online_translator.py     # 可选在线翻译（MyMemory 公共接口）
│  ├─ translator.py            # 翻译服务、缓存与离线/在线模式管理
│  ├─ reference.py             # 可选参考译文匹配
│  ├─ importers.py             # TXT/MD/DOCX/DOC/PDF 解析（pypdf）
│  ├─ textutil.py / models.py  # 文本工具与数据模型
│  └─ ui/                      # 主窗口、对话框、主题、图标与后台任务
├─ resources/
│  ├─ builtin_articles.json    # 可选本地文章库（已 gitignore，不随仓库分发）
│  ├─ dict.db                  # 离线词典数据库（ECDICT 衍生）
│  ├─ translate/               # 离线翻译模型
│  ├─ arrow_up.svg / arrow_down.svg
│  └─ icon.ico
├─ licenses/                   # 第三方组件完整许可文本（随包打入 resources/licenses/）
├─ tests/                      # pytest 自动化测试
└─ tools/                      # 词典/图标构建脚本与打包运行时钩子
```

## 打包发布

同时打包两个版本（推荐）：

```bash
python tools/build_packages.py
```

产物说明：

- `dist/ReadTrans.exe`：**无内置文章版**，不包含 `resources/builtin_articles.json`，可用于公开分发；
- `dist/ReadTrans-personal.exe`：**个人版**，包含本地 `resources/builtin_articles.json`，仅供自己本地使用，请勿对外分发。

也可以单独打包某一版本（默认 `READTRANS_BUILD_VARIANT=clean`）：

```bash
python -m PyInstaller --noconfirm ReadTrans.spec
# 个人版（PowerShell）：$env:READTRANS_BUILD_VARIANT="personal"; python -m PyInstaller --noconfirm ReadTrans.spec
```

产物位于 `dist/`（约 204–276 MB，包含离线词典和离线翻译模型）。

打包说明：

- `personal` 版本需要本地存在 `resources/builtin_articles.json`，否则打包会直接提示失败；`clean` 版本始终不包含该文件；
- 打包显式排除 PyMuPDF（AGPL-3.0），PDF 解析仅使用 `pypdf`（BSD-3-Clause）；
- `THIRD_PARTY_NOTICES.md` 与 `licenses/` 目录会一并打入资源目录（`resources/THIRD_PARTY_NOTICES.md`、`resources/licenses/`），可在“关于 → 第三方许可”中查看声明；
- `onnxruntime` 以数据目录形式随包释放，不参与 PyInstaller 的 Analysis，运行时由 `readtrans/offline_translator.py` 的 `preload_runtime()` 预先导入；
- `tools/rthook_preload_msvcp.py` 为自定义运行时钩子，在 Qt 加载前预加载新版 `MSVCP140.dll`，避免 PyQt5 自带旧版 VC 运行库导致 onnxruntime 加载冲突；
- 若本机 `PATH` 中存在自带旧版 `api-ms-win-crt-*.dll` 的目录（例如某些 Java 8 安装目录），打包前建议清理 `PATH`，避免 PyInstaller 收集旧运行库导致打包后的 exe 启动异常。

## 版本更新日志

- **V1.1.4**
  - 合规调整：移除 AGPL-3.0 许可的 PyMuPDF，PDF 解析仅使用 `pypdf`（BSD-3-Clause）；移除无官方授权的有道内部接口，在线翻译仅使用 MyMemory 公共接口。
  - 合规调整：项目协议改为 GPL-3.0，补充 `THIRD_PARTY_NOTICES.md` 及“关于 → 第三方许可”入口；仓库不再分发受版权保护的文章与参考译文，本地缺少文章库数据时应用可正常启动并展示空状态。
  - 修复导入损坏 PDF 后原文件被占用的问题：PDF 解析从内存字节流读取。
  - 修复二进制或乱码文件伪装为 `.txt` / `.md` / `.doc` 时被误导入为文章的问题。
  - 修复用户文章写入磁盘失败时内存与磁盘不一致、以及删除文章失败时异常导致程序退出的问题；删除当前文章时会清空搜索过滤并正确选中新文章。
  - 增强损坏配置、生词本与翻译缓存的容错，避免启动失败或缓存淘汰时报错。
  - 统一设置与全文译文页关于文章库年份范围的说明文案。
- **V1.1.3**
  - 新增根目录 `LICENSE` 文件，README 通过链接引用开源协议。
  - 启动未选择文章时左侧目录年份节点保持折叠，不再默认展开首年目录。
  - 2010 年前不分英语一/二的旧年份科目统一显示为“英语”。
- **V1.1.2**
  - 启动时不再自动打开上次文章或第一篇内置文章，改为展示空状态引导，由用户自行选择文章。
  - 完善版本号维护规则，补充版本更新日志与开源协议说明。
- **V1.1.1**
  - 左侧目录顶层改为“内置文章”，年份节点改为“YYYY年研考”（如“2026年研考”），表述更清晰。
  - 搜索路径兼容“内置文章 / 内置真题 / 研考 / 2026年研考”等关键词。
- **V1.1.0**
  - 全文译文页改为纯中文展示（仅标题译文与段落译文，不重复英文原文）。
  - 全文译文支持点击 / 双击中文段落联动滚动并高亮中间正文对应英文段落。
  - 设置对话框内容改为可滚动布局，修复较矮屏幕或任务栏遮挡底部按钮的问题。
- **V1.0.1**
  - 全文译文补充文章标题及标题译文；中间栏文章标题支持划词查词与翻译。
  - “内置文章”分组增加书本图标。
  - 对话框位置适配屏幕可用区域，避免被任务栏遮挡。
- **V1.0.0**
  - 首个正式版本：支持 ECDICT 离线词典、OPUS-MT 离线翻译模型、可选在线翻译、多格式文章导入、生词本与全文译文，并支持按本地文章库数据组织年份目录。

## 素材与许可

- **文章内容**：本仓库不包含任何受版权保护的文章原文、参考译文或第三方受版权保护的文章内容；用户导入或本地自备的文章数据由使用者自行确保合法来源与使用权。
- **ECDICT 开源英汉词典**：<https://github.com/skywind3000/ECDICT>（MIT License，Copyright (c) 2025 Linwei），用于构建离线查词数据库。
- **离线翻译模型**：Helsinki-NLP/opus-mt-en-zh（模型卡标注 Apache-2.0，经 Xenova ONNX 版本转换与 int8 量化）；推理使用 ONNX Runtime（MIT），分词使用 Hugging Face `tokenizers`（Apache-2.0）。
- **可选在线翻译服务**：MyMemory 公开接口（`api.mymemory.translated.net`），仅在选择“在线翻译”时使用，请遵守对应服务的条款与使用限制。
- **界面与第三方组件**：PyQt5 5.15（GPL v3 / 商业许可）、Qt 5.15、pypdf（BSD-3-Clause）、python-docx、olefile、lxml、cryptography、Pillow、numpy、pywin32 等；完整清单与许可见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

翻译结果由模型自动生成，仅供参考，请结合语境理解。

## 开源协议

本项目基于 [GNU General Public License v3.0](LICENSE) 开源，完整协议文本见仓库根目录的 [LICENSE](LICENSE) 文件。选择 GPL-3.0 是为满足 PyQt5（GPL v3）的分发要求；完整对应源码可从本仓库获取。

该项目自身代码适用 GPL-3.0 协议；离线词典数据、翻译模型与第三方组件（ECDICT、Helsinki-NLP/opus-mt-en-zh、PyQt5、Qt 5、ONNX Runtime、Hugging Face `tokenizers`、pypdf 等）仍遵循其各自的来源说明与许可条款，详见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

---

ReadTrans ©2026 by user-lwl

作者：user-lwl · 主页：<https://www.user-lwl.cn/> · GitHub：<https://github.com/user-lwl>
