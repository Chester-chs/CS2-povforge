## PovForge v0.38.0

- 新增旧版 demo 转换：CS2 1.41.5.5 更新后，现在的 CS2 播放不了更早录的 demo（例如 2024 年的大赛 demo）。打开这样的 demo 时会提示需要转换，点 **转换 demo** 就会生成一份兼容的副本用来录制；原文件不动，回合和 tick 与原版一致。支持 CS2 1.39.4.8 到 1.41.4.1 录的 demo，也可以用命令 `povforge upgrade-demo`。
- 转换用的是开源工具 cs2-demo-upgrade（GPL-3.0，不随软件打包）：第一次转换时从它的 GitHub 发布页下载，核对 SHA-256 后才使用。作者说明转换结果不保证完全还原，但画面基本可用。
- New: converting old demos. Since CS2 1.41.5.5, today's CS2 can't play demos recorded before it (2024 tournament demos, say). Opening one now says it needs converting; **Convert demo** makes a compatible copy to record from, leaving the original untouched, with the same rounds and ticks. Demos from CS2 1.39.4.8 to 1.41.4.1 are supported; `povforge upgrade-demo` does the same from the command line.
- The conversion uses the open-source cs2-demo-upgrade (GPL-3.0, not bundled): it is downloaded from its GitHub release on the first conversion and used only after its SHA-256 matches. Its author notes the result is not guaranteed to be exact, though it looks right in most cases.
