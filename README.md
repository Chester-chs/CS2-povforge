简体中文 | [English](README.en.md)

# CS2 POVForge

把 CS2 的 demo 做成选手的第一人称视频：整场 POV、击杀集锦、残局配合、双人对位都能做。软件自己打开 CS2 播放 demo、录制、剪辑，最后导出 MP4。

![比赛列表](docs/images/library.png)

## 下载

**[下载安装包 PovForge-Setup.exe](https://github.com/Chester-chs/CS2-povforge/releases/latest/download/PovForge-Setup.exe)**（Windows 10/11）

不想安装可以用 [免安装版 zip](https://github.com/Chester-chs/CS2-povforge/releases/latest/download/PovForge-windows.zip)，完整解压后运行 `PovForge.exe`。软件会自动检查更新。

需要 Steam 和 Counter-Strike 2。视频编码工具 FFmpeg 已内置，控制 CS2 的 HLAE 在第一次打开时一键下载。

## 主要功能

- **整场录制**从正式比赛开始连续录到结束，保留所有回合、买枪、暂停、击杀和阵亡。阵亡后保留游戏回放画面，复活后继续跟随该选手。可以一次排多场，每场一个视频。
- **跳过等待**按回合录制，略过大部分买枪、暂停和阵亡后的时间。也能单独挑选回合。旧任务继续按原来的方式录制。
- **击杀视角 / 击杀和死亡视角**默认把同回合相隔不超过 8 秒的事件连成一段。同回合拿到三杀或更多时，首杀到末杀之间的画面全部保留。
- **侧栏排序**支持拖动模式旁的手柄，或把焦点移到模式按钮后按 Alt + ↑ / ↓。成片库筛选跟随排列，重启后仍保留。可在侧栏底部恢复默认顺序。
- **高光集锦**：自动挑出多杀和赢下的残局，最多可跨 20 场比赛，能手动增减和排序。每个回合都从第一次击杀前至少 10 秒开始，起点由软件挑在回合开始、刚有人阵亡之后或平稳的时刻。
- **按武器和击杀类型筛选**：例如只要 AK，或只要穿烟、盲狙、穿墙、被闪时、空中、远距离的击杀。
- **残局配合、双人对位**：两名队友的残局配合，或两名对手的每一次交手。
- **画面按选手配置**：用选手本人的准星、分辨率比例和持枪视角录制，录完恢复你自己的 CS2 设置。
- **配乐**：配乐自动卡在击杀上；能从你的曲库推荐最合拍的歌，也能联网找可商用的免费音乐，还能加歌词字幕。
- **官匹自动录制**：在 CS2 里下载官匹回放，退出游戏后自动录好你的视频。
- **成片库**：所有视频集中管理，按回合和击杀跳转播放，能再剪辑、加片头和配乐。
- **旧版 demo 转换**：CS2 更新后放不了的旧 demo（CS2 1.39.4.8 到 1.41.4.1 录的，比如 2024 年的大赛 demo），点一下就能转换成兼容的副本再录制，原文件不动。
- **AI 助手（在软件里提问）**：在设置里选一家模型服务商（DeepSeek、通义千问、Kimi、智谱、豆包、MiniMax、硅基流动、OpenAI、Gemini、Claude、OpenRouter，或本地 Ollama），保存它的 API Key，就能在软件里用聊天查 demo、找高光、加任务。Key 加密保存在本机；开始录制前会先问你。
- **AI 助手（MCP）**：在 Claude Code、Codex、Cursor、Cherry Studio 等客户端里，用 DeepSeek、通义、Gemini、GPT、Claude 等模型说一句话，就能查 demo、找高光、加任务、开始录制。默认关闭，在设置里打开。

![集锦设置](docs/images/reel.png)

## 三步做出第一个视频

1. 打开软件，选好 demo 文件夹和视频保存位置。RAR、ZIP 比赛包放进文件夹会自动解压。
2. 在左边选模式，在比赛列表里选比赛和选手。可以先点 **试录约 10 秒** 看看效果。
3. 点 **开始制作**。CS2 会自动打开，录完自动关闭，期间不要用这台电脑玩游戏。

成片默认存在 `视频/职业选手POV`，按选手分文件夹。

在 **设置 → 外观** 里可以调整主题、强调色、字体、玻璃透明度和弹窗圆角。主按钮、开关和分段选项会随操作呈现液态玻璃效果。电脑使用软件渲染或界面持续卡顿时，控件会自动改用基础样式。底部录制栏会给滚动条留出空间。玻璃效果只出现在软件界面中，导出的 MP4 保持原样。

![外观设置](docs/images/settings.png)

## 需要知道的事

- 录制前关闭 CS2 和 FACEIT、5E、完美等反作弊客户端，保持 Steam 运行。CS2 会以 `-insecure` 启动，只用来播放 demo，不要进在线服务器。
- 软件会临时改 CS2 的设置，录完自动恢复；录制被打断时，可以在软件里一键还原。
- 只在需要时联网：检查更新、下载录制组件、读取选手设置，以及你自己打开的音乐和歌词搜索；第一次用 AI 识别歌词时下载识别组件（识别本身在本机进行）。
- 成片时长不等于等待时间：软件要通过 CS2 实际播放和录制，建议先录一两个回合了解速度。
- 出问题时可以在设置里导出诊断报告，路径和选手身份会隐藏，也不会自动上传。

详细说明见 **[使用指南](docs/guide.zh-CN.md)**。

## 源码与命令行

```powershell
python -m pip install git+https://github.com/Chester-chs/CS2-povforge
povforge gui
```

命令行用法和参与开发见使用指南的最后两节。

## 致谢与许可证

基于 [demoparser2](https://github.com/LaihoE/demoparser)、[HLAE](https://github.com/advancedfx/advancedfx)、FFmpeg 和 [cs2-map-icons](https://github.com/MurkyYT/cs2-map-icons)，详见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。本项目独立开发，与 Valve、FACEIT、HLTV 无关联。采用 [MIT 许可证](LICENSE)。
