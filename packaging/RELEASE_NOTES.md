## PovForge v1.4.2

### 录制与更新

- 修复了录制和安装更新可能同时启动的问题。录制或准备工作已经开始时，安装会推迟。安装开始后，新任务会留在队列中，重启后可手动继续。
- 暂停时添加任务不会启动其他录像。重启后，损坏的队列条目会单独跳过，原始记录会保留供恢复。
- 官匹回放仍在写入、切换账号或重新打开游戏时，软件会重新核对录制条件，减少错录和重复入队。

### 集锦、字幕与道具

- 修复分批补录时可能重复使用同一回合的画面。改动 HUD、画面设置或叠加层后会重新核对缓存。
- 调整解说选段后，更好地保留已校对的字幕。修复快速切换时试听与预览不同步的问题。
- 修复同一选手多次投掷时的重复镜头，改善爆弹配合的键鼠显示。没有可靠瞄点时跳过放大定格。
- 导出时遇到同名文件会保护已有成片。质量检查遇到损坏的报告后，后续任务仍能继续。

### AI 助手

- 队列变化后，旧确认不能启动、移除或取消另一项任务。写操作丢失回复时，请先查看队列状态再重试。

### 升级提示

从 1.4.0 或更早版本升级，请运行一次完整安装包，并在使用内置助手前核对接口、重新保存旧密钥。便携版请解压到新文件夹。

### Recording and updates

- Recording and update installation now take turns. If recording or preparation is in progress, installation waits. Tasks added during installation stay queued for you to resume after restart.
- Adding work to a paused queue keeps it paused. If a saved task is damaged, other valid tasks can still be recovered and the original snapshot is kept.
- Matchmaking autopilot rechecks the replay, account and game state before queuing work.

### Highlights, captions and utility

- Recording missing rounds no longer replaces footage already selected for a reel. Cache checks account for HUD, picture and overlay changes.
- More manual caption edits survive changes to clip boundaries. Switching clips quickly no longer leaves the preview playing the previous segment.
- Fixed duplicate footage for repeated throws and improved input overlays in team executes. An unverified aim point no longer triggers a zoom hold.
- Exports protect existing videos when names collide. A damaged quality report no longer stalls later tasks.

### AI assistant

- A stale approval cannot start, remove or cancel a different task. If a reply is lost after an action, check the queue before retrying.

### Upgrade notes

From 1.4.0 or earlier, run the full installer once. Check your endpoint before saving an older AI key again. Extract portable builds to a fresh folder.
