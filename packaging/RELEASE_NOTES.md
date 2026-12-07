## PovForge v0.27.0

### 设置和任务记录不再被悄悄覆盖

- 软件设置或任务队列文件损坏时，POVForge 以默认设置或空队列启动，并把原文件保留为 `原文件名.corrupt-日期-时间`，侧边栏显示提示。此前下一次保存会直接覆盖它。
- 原文件无法改名保留时，软件停止保存并提示，而不是覆盖。
- CS2 设置备份的清单现在一次写完整；清单损坏时会说明问题和备份文件位置，不删除任何备份，也不改动游戏文件。
- 官匹自动录制的状态保存失败时不再留下临时文件。

### Settings and saved tasks are no longer silently replaced

- When the app settings or the task queue file is damaged, POVForge starts with default settings or an empty queue, keeps the old file as `<name>.corrupt-<date>-<time>` and shows a notice in the sidebar. Previously the next save replaced it.
- If the old file cannot be renamed, the app stops saving and says so instead of overwriting it.
- The list of backed-up CS2 settings is now written in one step; a damaged list is explained together with the location of the copies, and no backup is deleted and no game file is changed.
- A failed save of the automatic-matchmaking state no longer leaves a temporary file behind.
