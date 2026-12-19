## PovForge v1.0.3

- 修复部分中文保存路径或选手名导致 HLAE 加载录制脚本时 CS2 闪退的问题。无需更改视频保存位置。
- 录制识别出的完美世界和 5E 比赛时关闭 TrueView 预测，减少开镜后画面跳动或视角卡在墙上的情况。请保留 5E 原始比赛编号文件名。重新录制时不会复用旧的预测画面。
- 修复部分旧版 5E Demo 转换后读不出回合的问题。软件从原件读取比赛数据，用转换副本播放。
- 比赛历史写入失败时仍可查看已解析的比赛。读取异常时优先显示具体原因，避免只看到 PyInstaller 的通用报错。

- Fixed a CS2 startup crash when HLAE loaded a recording script from certain paths containing Chinese characters or player names. You can keep your video folder.
- Recordings of recognized Perfect World and 5E matches now use server views to reduce camera jumps or a stuck view when scoped. Keep the original 5E match ID in the filename. New recordings skip old predicted takes.
- Fixed round parsing for older 5E demos after conversion. Match analysis uses the original file and CS2 plays the converted copy.
- Parsed matches still open if the history cache cannot be saved. Demo reading errors now show the underlying cause when available.
