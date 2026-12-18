# 第三方许可声明（THIRD_PARTY_NOTICES）

ReadTrans 自身代码基于 **GNU General Public License v3.0（GPL-3.0）** 发布，完整许可文本见项目根目录的 [`LICENSE`](LICENSE)。完整对应源码可从项目仓库获取：<https://github.com/user-lwl/ReadTrans>。

本软件在运行或分发时使用了下列第三方组件、数据与模型，它们分别遵循各自的许可条款。以下声明随软件一并提供（打包产物中位于 `resources/THIRD_PARTY_NOTICES.md`，可在“关于 → 第三方许可”中查看）。各第三方组件的**完整许可文本**随仓库 [`licenses/`](licenses/) 目录一并附带，打包时位于 `resources/licenses/`（PyInstaller 单文件运行时解压至临时目录的 `resources/licenses/`）。

---

## 1. PyQt5 与 Qt 5

- **PyQt5 5.15.11** — Copyright (c) Riverbank Computing Limited
  - 许可：GNU General Public License v3（或 Riverbank 商业许可）
  - 说明：ReadTrans 整体按 GPL-3.0 发布并提供完整源码，以满足 PyQt5 的 GPLv3 分发要求。
  - 项目地址：<https://www.riverbankcomputing.com/software/pyqt/>
  - 许可说明：<https://www.riverbankcomputing.com/software/pyqt/license>
- **Qt 5.15.2** — Copyright (c) The Qt Company Ltd.
  - 许可：GNU LGPL v3 / GPL v3 / 商业许可
  - 说明：通过 PyQt5 动态链接使用 Qt 运行库，相关许可与源码获取方式见 Qt 开源许可页面。
  - 项目地址：<https://www.qt.io/>
  - 开源许可说明：<https://www.qt.io/licensing/open-source-lgpl-obligations>

## 2. 离线词典数据（ECDICT）

`resources/dict.db` 由 [ECDICT](https://github.com/skywind3000/ECDICT) 数据裁剪生成（保留约 6.2 万常用词与考试词汇），遵循 MIT License（完整文本另见 [`licenses/MIT-ECDICT.txt`](licenses/MIT-ECDICT.txt)）：

```text
MIT License

Copyright (c) 2025 Linwei

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## 3. 离线英中翻译模型

`resources/translate/` 下的 ONNX 模型、`tokenizer.json` 与 `config.json` 来源于以下上游项目：

- **Helsinki-NLP/opus-mt-en-zh** — <https://huggingface.co/Helsinki-NLP/opus-mt-en-zh>
  - 模型卡许可：**Apache License 2.0**（<https://www.apache.org/licenses/LICENSE-2.0>）
  - 说明：本软件使用的权重由上游模型转换并做 int8 量化后离线推理，`tokenizer.json` 为适配 `tokenizers` 运行库做了兼容性修正。
- **Xenova/opus-mt-en-zh** — <https://huggingface.co/Xenova/opus-mt-en-zh>
  - 说明：上游模型的 ONNX 转换版本来源。

## 4. 其他第三方依赖

| 组件 | 版本 | 许可 | 版权/项目 |
| --- | --- | --- | --- |
| onnxruntime | 1.32.0 | MIT | Microsoft Corporation，<https://github.com/microsoft/onnxruntime> |
| tokenizers | 0.23.3 | Apache-2.0 | Hugging Face，<https://github.com/huggingface/tokenizers> |
| numpy | 2.3.4 | BSD-3-Clause | NumPy Developers，<https://numpy.org/> |
| pypdf | 7.0.1 | BSD-3-Clause | 见下方完整声明，<https://github.com/py-pdf/pypdf> |
| python-docx | 1.2.0 | MIT | <https://github.com/python-openxml/python-docx> |
| olefile | 0.47 | BSD-2-Clause | Philippe Lagadec，<https://www.decalage.info/python/olefileio> |
| lxml | 6.1.3 | BSD-3-Clause | lxml dev team，<https://lxml.de/> |
| cryptography | 49.0.0 | Apache-2.0 OR BSD-3-Clause | <https://github.com/pyca/cryptography> |
| Pillow | 12.0.0 | MIT-CMU（HPND） | <https://python-pillow.org/> |
| PyQt5-sip | 12.18.0 | BSD-2-Clause | Riverbank Computing Limited |
| pywin32 | 312 | PSF License | <https://github.com/mhammond/pywin32> |
| PyInstaller | 6.22.3 | GPLv2-or-later with bootloader exception | 仅作为打包构建工具使用，<https://pyinstaller.org/> |

### pypdf（BSD-3-Clause）

完整许可文本另见 [`licenses/BSD-3-Clause-pypdf.txt`](licenses/BSD-3-Clause-pypdf.txt)。

```text
Copyright (c) 2006-2008, Mathieu Fenniak
Some contributions copyright (c) 2007, Ashish Kulkarni <kulkarni.ashish@gmail.com>
Some contributions copyright (c) 2014, Steve Witham <switham_github@mac-guyver.com>

All rights reserved.

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are
met:

* Redistributions of source code must retain the above copyright notice,
  this list of conditions and the following disclaimer.
* Redistributions in binary form must reproduce the above copyright notice,
  this list of conditions and the following disclaimer in the documentation
  and/or other materials provided with the distribution.
* The name of the author may not be used to endorse or promote products
  derived from this software without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE
ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT OWNER OR CONTRIBUTORS BE
LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR
CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF
SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS
INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN
CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE)
ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE
POSSIBILITY OF SUCH DAMAGE.
```

### 完整许可文本文件对照

以下许可文本均随仓库 `licenses/` 目录提供，并在打包产物中位于 `resources/licenses/`：

| 组件 | 完整许可文本文件 |
| --- | --- |
| PyQt5 | GPL-3.0，见项目根目录 [`LICENSE`](LICENSE) |
| Qt 5 | [`licenses/Qt5-GPL-LGPL.txt`](licenses/Qt5-GPL-LGPL.txt)（含 GPLv3 与 LGPLv3 全文） |
| ECDICT | [`licenses/MIT-ECDICT.txt`](licenses/MIT-ECDICT.txt) |
| Helsinki-NLP/opus-mt-en-zh（Apache-2.0） | [`licenses/Apache-2.0.txt`](licenses/Apache-2.0.txt) |
| onnxruntime | [`licenses/MIT-onnxruntime.txt`](licenses/MIT-onnxruntime.txt) |
| tokenizers | [`licenses/Apache-2.0-tokenizers.txt`](licenses/Apache-2.0-tokenizers.txt) |
| numpy | [`licenses/BSD-3-Clause-numpy.txt`](licenses/BSD-3-Clause-numpy.txt) |
| pypdf | [`licenses/BSD-3-Clause-pypdf.txt`](licenses/BSD-3-Clause-pypdf.txt) |
| python-docx | [`licenses/MIT-python-docx.txt`](licenses/MIT-python-docx.txt) |
| olefile | [`licenses/BSD-2-Clause-olefile.txt`](licenses/BSD-2-Clause-olefile.txt) |
| lxml | [`licenses/BSD-3-Clause-lxml.txt`](licenses/BSD-3-Clause-lxml.txt)、[`licenses/lxml-third-party.txt`](licenses/lxml-third-party.txt)（第三方子组件声明） |
| cryptography | [`licenses/Apache-2.0.txt`](licenses/Apache-2.0.txt)、[`licenses/BSD-3-Clause-cryptography.txt`](licenses/BSD-3-Clause-cryptography.txt)、[`licenses/cryptography-NOTICE.txt`](licenses/cryptography-NOTICE.txt) |
| Pillow | [`licenses/MIT-CMU-Pillow.txt`](licenses/MIT-CMU-Pillow.txt) |
| PyQt5-sip | [`licenses/BSD-2-Clause-PyQt5-sip.txt`](licenses/BSD-2-Clause-PyQt5-sip.txt) |
| pywin32 | [`licenses/PSF-pywin32.txt`](licenses/PSF-pywin32.txt) |
| PyInstaller | [`licenses/PyInstaller-COPYING.txt`](licenses/PyInstaller-COPYING.txt) |

> 如随二进制分发，请保留相应版权与许可声明。

## 5. 可选在线翻译服务

在线翻译模式通过 [MyMemory](https://mymemory.translated.net/) 公开接口（`https://api.mymemory.translated.net/get`）完成，仅在用户在设置中主动选择“在线翻译”时联网调用。使用该模式请遵守 MyMemory 的服务条款与调用额度限制。默认离线模式不会发起任何网络请求。

## 6. 文章内容说明

本项目仓库**不包含任何受版权保护的文章原文、参考译文或第三方受版权保护的文章内容**。软件支持用户导入自己的 `.txt` / `.md` / `.docx` / `.doc` / `.pdf` 文件；如用户在本地自行提供 `resources/builtin_articles.json`（已列入 `.gitignore`，不随仓库分发），应自行确保对该数据拥有合法使用权。
