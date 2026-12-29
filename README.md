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
  &nbsp; · &nbsp; <a href="docs/privacy.md">隐私说明</a>
  &nbsp; · &nbsp; <a href="https://github.com/Chester-chs/CS2-povforge/releases">更新日志</a>
  &nbsp; · &nbsp; <a href="README.en.md">English</a>
</p>

**POVForge** 把 CS2 比赛 Demo 录成选手第一视角视频。选好比赛、选手和回合，软件会在 CS2 里回放、录制、剪辑，最后导出 MP4。

> **v1.4.2**　修复了分批补录时重复使用同一回合画面的问题。录制和安装更新现在会互相避让。[完整更新说明](packaging/RELEASE_NOTES.md)

<details>
<summary>这次更新还改了什么？</summary>

- **录制队列**　暂停后可以继续添加任务，点「继续队列」才会开录。重启时遇到损坏的任务，其他有效任务仍可恢复。
- **解说字幕**　改动选段起止时间时，会尽量保留重叠部分的人工校对。快速切换片段时，试听和预览会跟随当前选择。
- **道具教学**　同一名选手连续投掷时，减少重复镜头。无法确认瞄点时，保留正常播放的画面，跳过放大定格。
- **成片保护**　两个任务同时导出同名视频时，先保存的成片不会被后一个覆盖。
- **AI 助手**　确认后如果队列中的目标发生变化，助手会停止这次操作，避免录错或取消其他任务。

</details>

## 录制模式

| 你想看什么 | 从这里开始 |
| --- | --- |
| 一名选手整场怎么打，或者只看几个关键回合 | [整场录制与跳过等待](#整场录制与跳过等待) |
| 只看 AWP 击杀，或连自己的阵亡一起复盘 | [击杀与死亡视角](#击杀与死亡视角) |
| 把多场比赛的多杀和残局剪成一条视频 | [高光集锦](#高光集锦) |
| 两名对手怎么交锋，两名队友怎么打残局 | [双人对位与残局配合](#双人对位与残局配合) |
| 给选手视角配上同场赛事解说，逐句校对中英文字幕 | [解说与字幕](#解说与字幕) |
| 学一颗烟的瞄点，或看整队如何同步进点 | [对局道具与爆弹配合](#对局道具与爆弹配合) |

<p align="center">
  <a href="docs/images/library.png"><img src="docs/images/library.png" width="49%" alt="比赛库"></a>
  <a href="docs/images/reel-zh.webp"><img src="docs/images/reel-zh.webp" width="49%" alt="高光集锦中选择 AWP，按单次击杀筛选"></a>
</p>

## 快速开始

准备好 **Windows 10 或 11、Steam 和 Counter-Strike 2**。软件内置 FFmpeg，首次打开时可一键下载录制组件 HLAE。

1. **导入比赛**　运行[安装包](https://github.com/Chester-chs/CS2-povforge/releases/latest/download/PovForge-Setup.exe)，或将[免安装版](https://github.com/Chester-chs/CS2-povforge/releases/latest/download/PovForge-windows.zip)完整解压后打开 `PovForge.exe`。选择 Demo 文件夹和视频保存位置，RAR、ZIP 比赛包会自动解压。
2. **选好视角**　在侧边栏选择模式，再选比赛和选手。可在普通录制模式中点「试录约 10 秒」，检查准星、画面比例和按键显示。
3. **开始录制**　保持 Steam 运行，关闭 CS2 和 FACEIT、5E、完美等反作弊客户端。点击开始制作或加入队列。成片默认按选手存放在 `视频/职业选手POV`。

> POVForge 会以 `-insecure` 模式启动 CS2 播放 Demo。录制期间请勿进入在线服务器或用这台电脑玩游戏。软件会在结束后恢复游戏设置，意外中断时也可以在设置里一键还原。

## 整场录制与跳过等待

**完整复盘**　选「Demo整场录制」，从正式比赛开始一直跟到结束。买枪、暂停和阵亡后的游戏画面都会保留，复活后继续跟随选手。批量选择多场比赛时，每场单独导出一个视频。

**只看实战**　用「跳过等待」略过大部分买枪、暂停和阵亡等待，也可以只勾选想复盘的回合。录自己的官匹时，还可以开启[官匹自动录制](docs/guide.zh-CN.md#官匹自动录制下载完就自动出视频)。

## 击杀与死亡视角

「Demo击杀视角」默认从回合首杀连到末杀。「Demo击杀和死亡视角」还会保留选手自己的阵亡，方便回看交战前后的走位。

**只看某种武器**　同一回合用 AWP 击杀 3 人、AK-47 击杀 2 人，只选 AWP 就留下这 3 次击杀。连续击杀尽量保留完整镜头，交替换枪时分段剪辑。可多选武器和道具，还能叠加穿烟、盲狙等条件。

<p align="center">
  <a href="docs/images/weapons-zh.webp"><img src="docs/images/weapons-zh.webp" width="100%" alt="只选 AWP，保留匹配的击杀"></a>
</p>

## 高光集锦

一次最多选 **20 场比赛**，自动挑出三杀及以上的回合和获胜的残局。想把一次精彩双杀放到片尾，可以手动添加回合，再拖动调整顺序。

开启「10 秒没击杀就跳过」后，两次击杀间隔超过 10 秒时，保留前一杀后 3 秒和下一杀前 5 秒。这个选项在两种击杀视角中也能用。

## 双人对位与残局配合

- **双人对位**　选两名对手，把他们每次交手的画面放在一起。比如只看一场比赛里两位狙击手的正面对决。
- **残局配合**　可以跨场挑选残局。看双人残局时，队友完成击杀后会回放他的第一视角，再切回主视角。也可以手动指定主选手和队友。

## 解说与字幕

添加同场本地录像或粘贴 B 站公开链接。POVForge 按比赛时钟和击杀记录匹配解说，在本机分离人声，再与第一视角的游戏原声混合。

**保留回合结束后的点评**　选第 8、9、10 回合会连续录一段，选第 1、5、7 回合会分成三段。解说讲到下一回合时，可以先试听，再把结束时间拉到那句话说完，画面也会跟着延长。[查看选段示例](docs/guide.zh-CN.md#赛事解说)

**录制前校对**　默认开启「录制前检查并修改字幕」。逐句试听，改正选手 ID 和术语，调整时间、字体、字号和颜色。草稿自动保存，确认入队后会用这份字幕制作成片。也可以关闭校对，直接用自动字幕。[查看校对步骤](docs/guide.zh-CN.md#录制前校对字幕)

## 键盘与鼠标可视化

整场录制、击杀视角和高光集锦都能显示键鼠操作。默认显示 W、A、S、D、空格、Ctrl 和 Shift，支持改键。鼠标左右键跟随 Demo 里的主副攻击动作亮起，也能同时点亮。位置在左下角金额上方。

<p align="center"><a href="docs/images/controls-zh.webp"><img src="docs/images/controls-zh.webp" width="100%" alt="确认七个按键和鼠标显示，在解说与字幕页面开启录制前校对"></a></p>

## 对局道具与爆弹配合

**对局道具**　选 NiKo 和第 21 回合，点拱门烟旁的「只选这颗」，就能单独学习这颗烟。也可以勾选同一选手一回合或整场的烟、闪、火、雷。瞄准后，准星附近放大 2.5 倍并定格 3 秒，同时显示道具名、投法和键鼠操作。[逐颗选择道具](docs/guide.zh-CN.md#对局道具)

**爆弹配合**　以 FURIA 在 Mirage 第 6 回合的 A 点进攻为例，4 名投手、8 颗道具。你可以按选手或单颗道具调整清单，查看出手时间轴，指定突破手。

| 成片顺序 | 适合怎么学 |
| --- | --- |
| 教学版 | 先逐颗全屏看投法，再同步分屏看配合，最后跟突破手进点。 |
| 观赏版 | 先看进攻和突破，再回看每颗道具的瞄点和投法。 |
| 精简版 | 只保留同步分屏和突破。这波进攻约 21 秒就能看完。 |

教学版和观赏版可选「道具落点镜头」。没有可复用的镜头时，会额外启动一次 CS2 离线回放，录下烟雾展开、燃烧区域或爆点。[查看爆弹配合用法](docs/guide.zh-CN.md#爆弹配合)

<p align="center">
  <a href="docs/images/utility-zh.webp"><img src="docs/images/utility-zh.webp" width="49%" alt="对局道具 · 从 NiKo 第 21 回合的五颗道具中逐颗勾选"></a>
  <a href="docs/images/execute-zh.webp"><img src="docs/images/execute-zh.webp" width="49%" alt="爆弹配合 · 自选成片顺序，查看 Mirage 四人八投的出手时间轴"></a>
</p>

## 更多设置

<details>
<summary><strong>还原选手画面与剪辑成片</strong></summary>

- **还原画面**　录自己时沿用自己的 CS2 分辨率，录职业选手时可以使用公开的准星和持枪设置。4:3 画面可以拉伸铺满，也可以保留黑边。 未收录的玩家默认使用 Demo 里的设置，点「按昵称查询」才会联网查找该昵称。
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

开启官匹自动录制后，在 CS2 里下载回放，退出游戏就会开始录制。制作需要播放实际比赛，建议先录一两个回合，看看本机耗时。软件只在开启后读取本机 Steam 登录历史，关闭时清空账号列表缓存和当前选择。

</details>

<details>
<summary><strong>系统托盘、启动和更新</strong></summary>

点右上角的 × 默认收起到托盘，正在进行的任务会继续。双击时钟旁的橙色图标或再次启动软件就能恢复窗口。右键可以查看进度、打开成片文件夹或在任务结束后退出。想直接退出，可在「设置 → 通用与存储」关闭「关闭窗口时收起到托盘」。浏览器模式或托盘不可用时，沿用原来的关闭方式。

点击画面或按 Esc 可以跳过启动动画。启用系统的「减少动态效果」或从托盘恢复时会自动跳过。软件会检查更新。从 1.0.2 起，升级时安装器创建的标准快捷方式会更新图标路径，自定义图标和启动参数会保留。

从 1.4.0 或更早版本升级时，请运行一次完整安装包，更新卸载记录。便携版请解压到新文件夹。

</details>

<details>
<summary><strong>AI 助手、联网功能和诊断报告</strong></summary>

在软件里用对话查 Demo、找高光、加任务。可选 DeepSeek、通义千问、Kimi、智谱、豆包、MiniMax、硅基流动、OpenAI、Gemini、Claude、OpenRouter 或本地 Ollama。API Key 加密保存在本机，聊天中开始录制前会先确认。也可以在 Claude Code、Codex、Cursor、Cherry Studio 等客户端通过 MCP 操作，默认关闭。

从 1.4.0 或更早版本升级后，请先核对服务商和接口地址，再重新保存 API Key。聊天请求和工具结果会发到该地址，可能包含路径、选手昵称、SteamID 和日志片段。本机接口也可能转发到云端。

人声分离和字幕识别在本机运行。内置助手默认在本机识别歌词，在线搜词和翻译需要另选。检查更新、下载工具及模型、读取公开视频链接和获取职业选手设置等操作会联网。诊断报告不会自动上传，分享前请先核对内容。详见[隐私说明](docs/privacy.md)。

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
