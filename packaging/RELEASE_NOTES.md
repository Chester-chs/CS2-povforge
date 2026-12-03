## PovForge v0.21.3

### 击杀视角的小地图

- 在「视角重放 → 游戏原版雷达」中打开 CS2 自带的雷达。Demo 击杀视角、击杀和死亡视角及其对手回放都会在录制时保留它。旧录像隐藏了雷达时，软件会从 demo 补录并单独保存新素材。
- 成片目录只输出视频。击杀和回合时间索引、封面和简介收进「工作文件」。打开带旧版索引的成片时，软件会将有效索引移入工作文件，并保留事件跳转。
- 镜头设置新增「显示击杀数」。成片从第一次击杀显示 1K，跨回合、跨地图累计，对手回放不会重复计数。打开左上角的小地图时，计数显示在雷达下方。
- Demo 击杀视角在最后一次击杀后保留约 2 秒。如果选手在 5 秒内阵亡，镜头会跟到倒地。修复了阵亡后观战镜头自动切换时，已录好的片段被误报为缺失的问题。

Windows 安装更新请选择 **PovForge-Setup.exe**，免安装版请选择 **PovForge-windows.zip**。

### Minimap for kill POVs

- Turn on **Perspective replays → CS2 radar** to record the game's own radar in Kill POV, Kills + deaths and their opponent replays. If older footage hid the radar, PovForge records a new take from the demo and keeps both caches.
- The output folder contains only finished videos. The event index, cover and description stay in the work folder. Opening an older video in the library moves its valid sidecar there and preserves event navigation.
- Enable **Show kill count** to count kills across rounds and maps. The first kill displays 1K. Opponent replays retain the current total. The counter sits below the top-left radar when both are enabled.
- Kill POV holds for about two seconds after the last kill. If the player dies within five seconds, the footage continues through the death. Fixed completed takes being reported as missing when the spectator camera switched after death.

Use **PovForge-Setup.exe** to install or update on Windows, or **PovForge-windows.zip** for the portable edition.
