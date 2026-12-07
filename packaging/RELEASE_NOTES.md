## PovForge v0.27.0

### 设置和任务记录不再被悄悄覆盖

- 软件设置或任务队列文件损坏时，POVForge 以默认设置或空队列启动，并把原文件保留为 `原文件名.corrupt-日期-时间`，侧边栏显示提示。此前下一次保存会直接覆盖它。
- 原文件无法改名保留时，软件停止保存并提示，而不是覆盖。
- CS2 设置备份的清单现在一次写完整；清单损坏时会说明问题和备份文件位置，不删除任何备份，也不改动游戏文件。
- 官匹自动录制的状态保存失败时不再留下临时文件。

### 更新与输入更稳妥

- 安装包只有与发布页公布的校验值一致才会运行。GitHub API 无法访问时，软件改读发布文件里的 `SHA256SUMS.txt`；读不到校验值就打开发布页，不再直接运行未校验的安装包。
- 解压后超过 8 GB 的压缩 Demo 会被拒绝，不会写满磁盘。
- 本地页面与软件之间的请求有了大小上限；浏览器中途停止播放成片不再产生错误。
- 同时读取多个 Demo 时，软件不会再误判为空闲而退出或开始更新。
- 结束卡住的游戏或录制进程时不会无限等待；无法确认 CS2 是否已关闭时，保留设置备份而不是还原。

### 片头与其他修正

- FACEIT 比赛房间片头：Edge 启动时把会话交给另一个进程的情况下，截图此前会失败并改用普通战绩卡，还会留下一个隐藏的浏览器进程。现在可以正常截图，结束后浏览器会被关闭。
- 从源码用 Python 3.11 在非中文 Windows 上运行时，片头日期（如“2026年10月16日”）不再退回成 Demo 文件日期。
- 页面估算集锦时长用的数字现在与录制端来自同一处，不会再各改各的。
- 每次推送和每个 Pull Request 都会自动运行代码检查和全部测试（Python 3.11 和 3.12）。

### Settings and saved tasks are no longer silently replaced

- When the app settings or the task queue file is damaged, POVForge starts with default settings or an empty queue, keeps the old file as `<name>.corrupt-<date>-<time>` and shows a notice in the sidebar. Previously the next save replaced it.
- If the old file cannot be renamed, the app stops saving and says so instead of overwriting it.
- The list of backed-up CS2 settings is now written in one step; a damaged list is explained together with the location of the copies, and no backup is deleted and no game file is changed.
- A failed save of the automatic-matchmaking state no longer leaves a temporary file behind.

### Safer updates and inputs

- An installer runs only after it matches the checksum published with the release. When GitHub's API is unreachable, the app reads `SHA256SUMS.txt` from the release files; without a checksum it opens the release page instead of running an unchecked installer.
- Compressed demos that would unpack to more than 8 GB are refused instead of filling the disk.
- Requests between the local page and the app are limited in size, and stopping a video in the library no longer produces an error.
- While several demos are being read, the app no longer mistakes itself for idle and quits or starts an update.
- Ending a stuck game or recording process no longer waits forever; when the app cannot tell whether CS2 has closed, it keeps the settings backup instead of restoring.

### Intro and other fixes

- FACEIT match-room intro: when Edge passed the session to another process as it started, the picture failed, the plain scoreboard card was used instead and a hidden browser stayed running. The picture is now taken and the browser is closed afterwards.
- Running from source with Python 3.11 on a non-Chinese Windows, the intro date (such as “2026年10月16日”) no longer falls back to the demo file's date.
- The numbers the page uses to estimate a reel now come from the same place as the ones the recording uses, so the two cannot drift apart.
- Every push and pull request now runs the code checks and the whole test suite (Python 3.11 and 3.12).
