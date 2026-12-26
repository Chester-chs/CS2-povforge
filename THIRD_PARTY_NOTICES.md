# Third-party notices / 第三方声明

CS2 POVForge's own code is MIT-licensed. The table lists the licenses and uses
of bundled code and assets, installed libraries, external programs, downloaded
data and design references.

本项目自身代码采用 MIT 协议。下表列出随附代码与素材、依赖库、外部程序、下载数据及设计参考的许可证和用途。

| Project / 项目 | License / 协议 | How it's used / 使用方式 |
|---|---|---|
| [demoparser2](https://github.com/LaihoE/demoparser) by LaihoE | MIT | Python dependency that reads `.dem` files. 作为 Python 依赖库解析 demo。 |
| [HLAE / advancedfx](https://github.com/advancedfx/advancedfx) | MIT | External program, installed separately by the user. We launch CS2 through it and use its documented console commands and `mirv_script` API (our own `director.js`). 用户自行安装的外部程序；本项目通过它启动 CS2，并使用其公开的控制台命令和脚本接口（导演脚本 `director.js` 为本项目原创）。 |
| [CS Demo Manager](https://github.com/akiver/cs-demo-manager) by AkiVer | MIT | Reference only: our HLAE launch options and CS2 console settings follow what it does. No code copied. 仅作参考：HLAE 启动参数和 CS2 控制台设置参考了它的做法，未复制代码。 |
| [cs2-map-icons](https://github.com/MurkyYT/cs2-map-icons) by MurkyYT | Assets are Valve's / 素材版权归 Valve | Map scenery thumbnails, radar images and overview files are downloaded at runtime into a local cache. They are **not** stored in this repository. 地图场景缩略图、雷达图与地图坐标数据在运行时下载到本地缓存，**不**存放于本仓库。 |
| [CS2-insight-agent](https://github.com/DrEAmSs59/CS2-insight-agent) by DrEAmSs59 | PolyForm Noncommercial 1.0.0 | Reference only: its notes on demo HUD settings (`cl_spec_stats`) and on backing up CS2's settings while recording. No code or files copied. 仅作参考：参考了它关于回放 HUD 设置（`cl_spec_stats`）和录制时备份 CS2 设置的说明。未复制任何代码或文件。 |
| [FFmpeg](https://ffmpeg.org) | GPL v3 (this build) | Run as a separate program for encoding; not linked into PovForge. 作为独立程序调用来编码合成，没有链接进 PovForge 的代码。 |
| [HLAE / advancedfx](https://github.com/advancedfx/advancedfx/releases) download | MIT | `povforge setup` / the app download the official release zip to the user's PC at runtime. Not bundled. 运行时从官方发布页下载到用户电脑，不随本项目分发。 |
| [yt-dlp](https://github.com/yt-dlp/yt-dlp) download | Unlicense (its exe bundles other open-source components, see its releases) | When importing a reference video or a Bilibili broadcast from a link, the app downloads the official `yt-dlp.exe` release on demand and runs it as a separate program. 用户用链接导入参考成片或哔哩哔哩解说录像时，软件按需下载官方 `yt-dlp.exe` 并独立运行，不随本项目分发。 |
| [RapidOCR](https://github.com/RapidAI/RapidOCR) 3.10.1 by RapidOCR Authors, [PaddleOCR models](https://github.com/RapidAI/RapidOCR/blob/main/python/MODEL_LICENSES.md) | Apache-2.0 | Reads the broadcast scoreboard and kill feed locally. The unmodified wheel models are ONNX conversions of PP-OCRv6 small detection/recognition and the legacy text angle classifier. Copyright in the original weights belongs to Baidu and/or the respective PaddleOCR rights holders. 原样随附 RapidOCR 转换的 ONNX 模型，用于在本机读取记分牌和击杀信息。原始权重版权归百度及相应的 PaddleOCR 权利人所有。 |
| [VoxLock](https://github.com/arbazsiddiqui/voxlock) 1.4.0, [model weights](https://huggingface.co/arbazsiddiqui/voxlock/tree/2413b292bc2c337bfc19a9802aaf3e011e68e9c4/onnx/v2) | Apache-2.0 | Copyright 2026 Arbaz Siddiqui. The bundled library isolates commentary locally. The two int8-model files are downloaded on demand and verified with SHA-256. The weights derive from Ke Zhang's [REAL-TSE WeSep](https://github.com/REAL-TSE/wesep-real-tse) baseline, without endorsement by the organizers ([notice](https://github.com/arbazsiddiqui/voxlock/blob/main/NOTICE)). 随附人声分离库，首次使用时下载并校验模型文件，在本机处理音频。 |
| [ONNX Runtime](https://github.com/microsoft/onnxruntime), [Requests](https://github.com/psf/requests) | MIT / Apache-2.0 | Local CPU inference for OCR and voice isolation, and HTTP requests for Bilibili imports. 用于本机 CPU 推理及导入哔哩哔哩链接。 |
| [OpenCV](https://github.com/opencv/opencv-python) (headless), [pyclipper](https://github.com/fonttools/pyclipper) | Apache-2.0 and MIT / MIT and BSL-1.0 | OCR image and polygon processing. The Windows app omits OpenCV's optional FFmpeg video DLL. 用于处理图像和文字边界。Windows 安装包不含 OpenCV 自带的 FFmpeg 视频插件。 |
| [Shapely](https://github.com/shapely/shapely), [GEOS](https://libgeos.org/) | BSD-3-Clause / LGPL-2.1 | OCR geometry. Shapely's unmodified GEOS DLLs remain separate in `_internal/Shapely.libs`. See the Shapely wheel's `licenses/LICENSE_GEOS` and [GEOS sources](https://download.osgeo.org/geos/). 文字区域几何计算使用 Shapely，随附可替换的 GEOS 动态库及许可证。 |
| [FFmpeg-Builds](https://github.com/BtbN/FFmpeg-Builds) by BtbN | GPL v3 | **Bundled, unmodified**: the Windows installer and zip include the win64 GPL shared build (ffmpeg.exe, ffprobe.exe and its DLLs) in the `ffmpeg` folder, with its `LICENSE.txt` and a `SOURCE.txt` naming the exact FFmpeg commit and where its source and the build scripts are. Running from source, `povforge setup` downloads the same build instead. 安装包里**原样附带** BtbN 的 GPL 版 FFmpeg（在 `ffmpeg` 文件夹），附 GPL 许可证和写明对应源码位置的 `SOURCE.txt`；用源码运行时由 `povforge setup` 下载。 |
| [Alpine.js](https://github.com/alpinejs/alpine) by Caleb Porzio | MIT | Vendored unmodified in `povforge/gui/static/vendor/alpine.min.js` (v3.17.4) with its licence. 原样随附（含许可证），用于软件界面交互。 |
| [liquid-glass](https://github.com/bilalgursen/liquid-glass/blob/b46fc979769eee55bac92deb2c3c738d40aa14c9/src/components/liquid-glass/engine.ts) by Bilal Abdullah Gürşen | MIT | The WebGL2 engine from commit `b46fc97` ships as `povforge/gui/static/vendor/liquid-glass.js` with TypeScript types stripped and shaders unchanged. [Bundled license](povforge/gui/static/vendor/liquid-glass.LICENSE.txt) reproduced below. 随附用于界面控件的 WebGL2 引擎，移除了 TypeScript 类型，保留原始着色器。许可证全文见下。 |
| [Barlow Semi Condensed](https://github.com/jpt/barlow) by the Barlow Project Authors | SIL Open Font License 1.1 | The Windows title bar uses the bundled Bold Italic Latin webfont. 字标字体随程序提供，许可证见 `povforge/gui/static/vendor/LICENSE-barlow.txt`。 |
| [Noto Sans SC](https://github.com/notofonts/noto-cjk) by Google and Adobe, from [Google Fonts](https://github.com/google/fonts/tree/main/ofl/notosanssc) | SIL Open Font License 1.1 | The Chinese interface text uses its weights 500 and 700, cut down to GB2312 and the page's own characters by `packaging/subset_font.py` and bundled as WOFF2; licence in `povforge/gui/static/vendor/LICENSE-noto-sans-sc.txt`. 界面中文使用它的中粗和粗体，按 GB2312 和界面用字裁成子集后随程序提供，许可证见该文件。 |
| [fontTools](https://github.com/fonttools/fonttools) | MIT | Build time only: `packaging/subset_font.py` uses it to make the Noto Sans SC files. Not bundled. 只在制作字体文件时使用，不随程序分发。 |
| [Lucide](https://github.com/lucide-icons/lucide) icons | ISC | 41 icons copied unmodified into `povforge/gui/static/vendor/icons.svg` (lucide-static 1.59.0), licence included. 原样复制 41 个图标（含许可证）。 |
| [Apple Human Interface Guidelines](https://developer.apple.com/design/human-interface-guidelines) | Apple documentation | Design reference only: the app follows its layout and control conventions (sidebar, grouped lists, segmented controls, switches) and uses Apple's published system colour values. No Apple code, fonts, icons or images are included; the CSS is written for this project. 仅作设计参考：界面遵循苹果设计规范的布局和控件习惯，使用其公开的系统颜色值；没有包含苹果的代码、字体、图标或图片，CSS 是本项目自己写的。 |
| [Inno Setup](https://github.com/jrsoftware/issrc) by Jordan Russell and Martijn Laan | Inno Setup License | Builds the Windows installer `PovForge-Setup.exe`. Its official Simplified Chinese messages file (`packaging/ChineseSimplified.isl`, maintained by Zhenghan Yang) is included unmodified with its header. 用于制作 Windows 安装包；随附其官方简体中文界面文件，原样保留文件头。 |
| [PyInstaller](https://github.com/pyinstaller/pyinstaller) | GPL 2.0 with bootloader exception | Builds the Windows app; the exception allows distributing the built program under our own licence. 用于打包 Windows 程序，其例外条款允许按本项目协议分发打包结果。 |
| [pywebview](https://github.com/r0x0r/pywebview), [pythonnet](https://github.com/pythonnet/pythonnet) | BSD-3-Clause / MIT | Bundled Windows native window host and .NET bridge. 使用系统 WebView2 Runtime 显示界面，以原生窗口控制标题栏。 |
| [pandas](https://pandas.pydata.org), [NumPy](https://numpy.org), [Pillow](https://python-pillow.org), [zstandard](https://github.com/indygreg/python-zstandard) | BSD-3-Clause / MIT-CMU (Pillow) | Python dependencies. Python 依赖库。 |
| [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk) (`mcp`, `mcp-types`) | MIT | Bundled Python library: the MCP server through which AI assistants drive PovForge (`povforge-cli mcp`). The libraries it needs come along: pydantic, pydantic-core, annotated-types, typing-inspection, jsonschema, jsonschema-specifications, referencing, rpds-py, attrs, anyio, h11, PyJWT, truststore (MIT); starlette, sse-starlette, uvicorn, httpx2, httpcore2, idna, click, pycparser (BSD-3-Clause); opentelemetry-api, python-multipart (Apache-2.0); cryptography (Apache-2.0 or BSD-3-Clause); cffi (MIT-0); pywin32, typing_extensions (PSF). 作为依赖库随程序提供，让 AI 助手通过 MCP 控制 PovForge；它用到的上述库一并随附，均为宽松许可证。 |
| [OpenAI Python SDK](https://github.com/openai/openai-python) (`openai`) | Apache-2.0 | Bundled Python library: the in-app chat talks to every OpenAI-compatible provider through it (DeepSeek, Qwen, Kimi, GLM, Doubao, MiniMax, SiliconFlow, OpenAI, Gemini, OpenRouter, Ollama). With it: jiter (MIT), sniffio (MIT or Apache-2.0). 作为依赖库随程序提供：软件内的 AI 助手通过它连接各家兼容 OpenAI 接口的服务商。 |
| [Anthropic Python SDK](https://github.com/anthropics/anthropic-sdk-python) (`anthropic`) | Apache-2.0 | Bundled Python library: the in-app chat talks to Claude through Anthropic's own Messages API. With it: docstring-parser (MIT). 作为依赖库随程序提供：软件内的 AI 助手通过它连接 Claude。 |
| [any-llm](https://github.com/mozilla-ai/any-llm) by Mozilla.ai, [aisuite](https://github.com/andrewyng/aisuite) | Apache-2.0 / MIT | Reference only: how to offer many model providers behind one chat. No code copied. 仅作参考：多家模型服务商放在同一个对话里的做法，未复制代码。 |
| [cs2-demo-upgrade](https://github.com/ChetdeJong/cs2-demo-upgrade) by ChetdeJong | GPL-3.0-or-later | Separate program, not bundled: downloaded from its official GitHub release (SHA-256 checked) only when the user converts an old demo, and run as its own process. No code copied or linked; its LICENSE and source link come with the download. 独立程序，不随软件打包：只在用户转换旧 demo 时从其 GitHub 发布页下载（核对 SHA-256），作为单独进程运行，未复制或链接其代码。 |
| [whisper.cpp](https://github.com/ggml-org/whisper.cpp) (build b5907), [Whisper large-v3-turbo](https://huggingface.co/ggerganov/whisper.cpp) (ggml, q5_0) by OpenAI, [Silero VAD](https://huggingface.co/ggml-org/whisper-vad) (ggml v6.2.0) | MIT | Separate program and model files, not bundled: downloaded from these official pages (SHA-256 pinned) only when the user asks the AI to recognise lyrics, and run on this PC. No code copied or linked. 独立程序和模型文件，不随软件打包：只在用户让 AI 识别歌词时从上述官方地址下载（校验 SHA-256），在本机运行，未复制或链接其代码。 |
| [Unity MCP](https://github.com/CoplayDev/unity-mcp) by Coplay | MIT | Reference only: a desktop program driven through a separate MCP server that talks to it locally. No code copied. 仅作参考：参考了「桌面程序 + 本机连接它的 MCP 服务」的结构，未复制代码。 |

Counter-Strike 2, its maps and radar images are trademarks and property of
Valve Corporation. This project is not affiliated with Valve, FACEIT or HLTV.

Counter-Strike 2 及其地图、雷达图为 Valve Corporation 的商标与财产。本项目与 Valve、FACEIT、HLTV 无关联。

## liquid-glass

```text
MIT License

Copyright (c) 2026 Bilal Abdullah Gürşen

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
