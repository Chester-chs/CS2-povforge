## PovForge v1.4.0

### 爆弹配合

在侧边栏打开「爆弹配合」，选中一波进攻，按需要切换成片顺序。

- **教学版**　先逐颗全屏看投法，再看同步分屏和突破。保留原来的默认顺序。
- **观赏版**　先看多人配合和突破，再回看每颗道具的瞄点与投法。
- **精简版**　只看同步分屏和突破，跳过教学定格和独立落点镜头。

### 选人、改名和出手时间轴

- 展开「选择道具与改名」，按选手或按颗增减。可以补入同回合进攻方在这波配合前后 12 秒内的投掷，至少保留两位投手。改名只影响本次任务。
- 时间轴标出出手、关键闪爆和突破时机，相隔不超过 0.25 秒的投掷会特别提示。调整后可重新核对分屏、突破手和预计时长。
- 分屏显示上一投和下一投。取消的道具不会单独演示或标记，连续比赛画面里仍可能看到真实动作和效果。

### 瞄点与落点

- 全屏教学保留 3 秒瞄点定格。高闪瞄准天空时，放大范围会根据画面调整，尽量保留屋檐、墙角等参照物。
- 教学版和观赏版可开启「道具落点镜头」。POVForge 会额外调用 CS2 离线回放，把烟雾展开、燃烧区域或爆点接在对应教学之后。默认关闭。
- 未能确认落点的道具只演示投法。机位依据地图和 Demo 数据选择，可能受地形或其他烟雾遮挡。

### 录制修复

- 当录音需要补静音时，修正了 MP4 时间取整可能让音轨略早于画面结束的问题。

### Team executes

Choose an attack in **Team executes** and pick a video order.

- **Guide first** keeps the original order. Study each throw, watch the synchronized split screen, then follow the entry fragger.
- **Action first** shows the coordinated push and entry before the individual lineups.
- **Quick cut** keeps only the split screen and entry, with no teaching holds or landing shots.

### Choose throws and compare timing

- Open **Choose and rename throws** to remove or restore a player's throws, select individual grenades or rename them for this video. Extra candidates include attacking throws within 12 seconds on either side of the group in the same round. Keep at least two throwers.
- The timeline marks releases, the key flash and the entry. Throws up to 0.25 seconds apart are flagged. Review the updated panels, entry player and duration before recording.
- The split screen shows the previous and next release. Unchecked throws have no separate lesson or marker, but their actions and effects may remain visible in live gameplay.

### Aim and landing views

- Full-screen lessons hold the aim point for three seconds. For high flashes, a wider crop can keep a roofline or corner in view.
- Turn on **Landing shots** in Guide first or Action first for an extra offline CS2 replay. Each lesson is followed by a separate view of the smoke, fire or blast. This option is off by default.
- Throws without verified effect positions keep their lessons. Terrain and other smoke clouds can still obstruct the camera.

### Recording fix

- Fixed MP4 timing so that an audio track padded with silence no longer ends a fraction of a second before the video due to rounding.
