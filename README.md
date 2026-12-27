<p align="center">
  <img src="docs/images/hero-zh.webp" width="100%" alt="POVForge · 从 CS2 比赛 Demo 到选手第一视角">
</p>

<p align="center">
  <a href="https://github.com/Chester-chs/CS2-povforge/releases/latest/download/PovForge-Setup.exe"><img src="docs/images/win-zh.png" height="42" alt="下载 Windows 安装包"></a>
  &nbsp;
  <a href="https://github.com/Chester-chs/CS2-povforge/releases/latest/download/PovForge-windows.zip"><img src="docs/images/zip-zh.png" height="42" alt="免安装 ZIP"></a>
</p>

<p align="center">
  <a href="#快速开始">快速开始</a>
  &nbsp; · &nbsp; <a href="#录制模式">录制模式</a>
  &nbsp; · &nbsp; <a href="docs/guide.zh-CN.md">使用指南</a>
  &nbsp; · &nbsp; <a href="https://github.com/Chester-chs/CS2-povforge/releases">更新日志</a>
  &nbsp; · &nbsp; <a href="README.en.md">English</a>
</p>

选好比赛、选手和回合，**POVForge** 就会打开 CS2 播放 Demo，录制第一视角，剪辑并导出 MP4。可以完整复盘一场比赛，也可以把最多 20 场比赛的高光剪成一条视频。

## 对局道具与爆弹配合

**只学一颗烟。** 打开侧边栏的「对局道具」，选 NiKo 和第 21 回合，点拱门烟旁的「只选这颗」。也可以选整回合或全场，按出手顺序剪成一条视频。确认瞄点后，准星附近放大 2.5 倍并定格 3 秒。

**看一波 A 点进攻。** 以 FURIA 在 Mirage 第 6 回合的 4 人 8 投为例，选「精简版」约 21 秒就能看完四人配合和 molodoy 的突破。想学投法，可以选「观赏版」先看进攻，或用「教学版」先看瞄点。展开「选择道具与改名」调整清单。勾选「道具落点镜头」会额外录制每颗道具的生效画面。[查看用法](docs/guide.zh-CN.md#爆弹配合)

<p align="center">
  <a href="docs/images/utility-zh.webp"><img src="docs/images/utility-zh.webp" width="49%" alt="对局道具 · 从 NiKo 第 21 回合的五颗道具中逐颗勾选"></a>
  <a href="docs/images/execute-zh.webp"><img src="docs/images/execute-zh.webp" width="49%" alt="爆弹配合 · 自选成片顺序，查看 Mirage 四人八投的出手时间轴"></a>
</p>

## 按键、解说和字幕

**看动作。** 整场录制、击杀视角和高光集锦都能开启「按键可视化」。默认显示 W、A、S、D、空格、Ctrl 和 Shift（静步），也可以换成自己的键位。键盘和鼠标一起显示在左下角金额上方，左右键根据 Demo 里的主、副攻击动作分别亮起，也能同时亮起。

**听解说。** 在侧边栏打开「解说与字幕」，选一场 Demo，添加同场录像或粘贴 B 站公开链接。POVForge 按比赛时钟和击杀记录匹配解说，在本机分离人声，保留选手视角的游戏声。

**选片段。** 默认录完整回合，连续回合合在一起。也可以试听解说、标记起止时间，让画面跟着解说跨回合录制。[查看选段示例](docs/guide.zh-CN.md#赛事解说)

**校对字幕。** 默认开启「录制前检查并修改字幕」。选好时间后，逐句试听人声，改正选手 ID 和术语，调整字幕时间、字体、字号和颜色。草稿自动保存。确认后，队列用这份字幕制作视频。也可以关闭校对，直接用自动字幕。[查看校对步骤](docs/guide.zh-CN.md#录制前校对字幕)

<p align="center"><a href="docs/images/controls-zh.webp"><img src="docs/images/controls-zh.webp" width="100%" alt="确认七个按键和鼠标显示，在解说与字幕页面开启录制前校对"></a></p>

## 快速开始

准备好 **Windows 10 或 11、Steam 和 Counter-Strike 2**。软件内置 FFmpeg，首次打开时可一键下载录制组件 HLAE。

1. **导入比赛**　运行[安装包](https://github.com/Chester-chs/CS2-povforge/releases/latest/download/PovForge-Setup.exe)，或将[免安装版](https://github.com/Chester-chs/CS2-povforge/releases/latest/download/PovForge-windows.zip)完整解压后打开 `PovForge.exe`。选择 Demo 文件夹和视频保存位置，RAR、ZIP 比赛包会自动解压。
2. **选好视角**　在侧边栏选择模式，再选比赛和选手。可在普通录制模式中点「试录约 10 秒」，检查准星、画面比例和按键显示。
3. **开始录制**　保持 Steam 运行，关闭 CS2 和 FACEIT、5E、完美等反作弊客户端。点击开始制作或加入队列。成片默认按选手存放在 `视频/职业选手POV`。

> POVForge 会以 `-insecure` 模式启动 CS2 播放 Demo。录制期间请勿进入在线服务器或用这台电脑玩游戏。软件会在结束后恢复游戏设置，意外中断时也可以在设置里一键还原。

## 录制模式

| 想看什么 | 成片保留哪些内容 |
| --- | --- |
| 整场录制 | 从正式比赛开始录到结束，保留买枪、暂停和阵亡。阵亡期间保留游戏原生画面，复活后继续跟随选手。可以一次排多场，每场一个视频。 |
| 跳过等待 | 按回合录制，略过大部分买枪、暂停和阵亡后的等待。也可以只选几个回合。 |
| 击杀视角 · 击杀和死亡视角 | 默认从首杀连续播到末杀。按武器筛选时只保留匹配的击杀，也可以保留选手自己的阵亡画面。 |
| 高光集锦 | 自动选出三杀及以上或赢下的残局。想保留一次精彩双杀，可以手动添加，也可以删减回合、调整顺序。 |
| 解说与字幕 | 选第 8、9、10 回合连续录一段，选第 1、5、7 回合录三段。还可按解说录播的起止时间录制，保留回合结束后的点评。 |
| 双人对位 · 残局配合 | 跟踪两名对手的每次交手，或看两名队友如何配合拿下残局。 |
| 对局道具 | 只选一颗烟、闪、火或雷，或把一名选手在指定回合、整场比赛中的投掷剪成一条教学视频。 |
| 爆弹配合 | 按选手或单颗道具调整清单，对照出手时间轴看多人配合，可另录落点并自选突破手。 |

<p align="center">
  <a href="docs/images/library.png"><img src="docs/images/library.png" width="49%" alt="比赛库"></a>
  <a href="docs/images/reel-zh.webp"><img src="docs/images/reel-zh.webp" width="49%" alt="高光集锦中选择 AWP，按单次击杀筛选"></a>
</p>

## 更多设置

<details>
<summary><strong>筛选击杀、还原选手画面和剪辑成片</strong></summary>

- **按武器挑镜头**　只选 AWP，一回合的 3 次 AWP 击杀和 2 次 AK 击杀就只留 3 次 AWP。连续击杀尽量一镜到底，中间换枪击杀就分段。也可多选武器、道具或叠加穿烟、盲狙等击杀类型。

  <a href="docs/images/weapons-zh.webp"><img src="docs/images/weapons-zh.webp" width="100%" alt="只选 AWP，保留匹配的击杀"></a>

- **跳过等待**　两个击杀模式和高光集锦都能开启「10 秒没击杀就跳过」。两次击杀相隔超过 10 秒时，保留前一杀后 3 秒和下一杀前 5 秒。
- **还原画面**　录自己时沿用自己的 CS2 分辨率，录职业选手时可以使用公开的准星和持枪设置。4:3 画面可以拉伸铺满，也可以保留黑边。
- **编辑成片**　在成片库里按回合和击杀跳转，再剪辑或加片头。未启用解说时，还可以添加卡点配乐、搜索可商用的免费音乐和显示歌词。

</details>

<details>
<summary><strong>按你的习惯设置</strong></summary>

拖动侧栏手柄或按 Alt + ↑ / ↓ 调整模式顺序，成片库的筛选也会跟着变。在「设置 → 外观」里调整主题、强调色、字体、玻璃透明度和弹窗圆角。界面的液态玻璃效果不会出现在导出的视频里。

<p align="center"><a href="docs/images/settings.png"><img src="docs/images/settings.png" width="100%" alt="POVForge 外观与录制设置"></a></p>

</details>

<details>
<summary><strong>完美世界、5E、旧版 Demo 和官匹自动录制</strong></summary>

完美和 5E 的比赛可以从「添加 Demo 文件」导入 ZIP 或解压后的 `.dem`。请保留 5E 下载时的文件名，部分录像需要靠比赛编号识别。对于识别出的比赛，录制时会关闭 TrueView 预测，减少视角跳动。CS2 1.39.4.8 到 1.41.4.1 录制的旧 Demo 可以转换成兼容副本，原文件保留。

开启官匹自动录制后，在 CS2 里下载回放，退出游戏就会开始录制。制作需要播放实际比赛，建议先录一两个回合，看看本机耗时。

</details>

<details>
<summary><strong>系统托盘、启动和更新</strong></summary>

点右上角的 × 默认收起到托盘，正在进行的任务会继续。双击时钟旁的橙色图标或再次启动软件就能恢复窗口。右键可以查看进度、打开成片文件夹或在任务结束后退出。想直接退出，可在「设置 → 通用与存储」关闭「关闭窗口时收起到托盘」。浏览器模式或托盘不可用时，沿用原来的关闭方式。

点击画面或按 Esc 可以跳过启动动画。启用系统的「减少动态效果」或从托盘恢复时会自动跳过。软件会检查更新。从 1.0.2 起，升级时安装器创建的标准快捷方式会更新图标路径，自定义图标和启动参数会保留。

</details>

<details>
<summary><strong>AI 助手、联网功能和诊断报告</strong></summary>

在软件里用对话查 Demo、找高光、加任务。可选 DeepSeek、通义千问、Kimi、智谱、豆包、MiniMax、硅基流动、OpenAI、Gemini、Claude、OpenRouter 或本地 Ollama。API Key 加密保存在本机，聊天中开始录制前会先确认。也可以在 Claude Code、Codex、Cursor、Cherry Studio 等客户端通过 MCP 操作，默认关闭。

检查更新、下载录制组件或模型、读取公开视频链接、获取选手配置以及搜索音乐和歌词时会联网。人声分离和字幕识别在本机完成，云端聊天会向选定的服务商发送请求。设置里的诊断报告会隐藏路径和选手身份，不会自动上传。

</details>

## 源码与命令行

```powershell
python -m pip install git+https://github.com/Chester-chs/CS2-povforge
povforge gui
```

命令行用法和参与开发见[使用指南](docs/guide.zh-CN.md)的最后两节。

## 致谢与许可证

特别感谢 **1amXuanZi** 为 POVForge 提出改进建议，并在新版本发布前帮忙测试和排查问题。

基于 [demoparser2](https://github.com/LaihoE/demoparser)、[HLAE](https://github.com/advancedfx/advancedfx)、FFmpeg 和 [cs2-map-icons](https://github.com/MurkyYT/cs2-map-icons)，详见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。本项目独立开发，与 Valve、FACEIT、HLTV 无关联。采用 [MIT 许可证](LICENSE)。
