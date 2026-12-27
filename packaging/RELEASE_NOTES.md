## PovForge v1.2.0

### 解说与字幕

- **独立页面**　赛事解说从「高光集锦」移到侧边栏新增的「解说与字幕」。选一场 Demo 和一名选手，粘贴同场比赛的 B 站解说链接或选择本地录像。软件自动匹配解说，在本机分离人声，按原声生成中文或英文字幕。
- **自选起止时间**　连续的回合合成一段，保留中间的买枪和解说。也可以试听录播，标记开始和结束，让画面跟着解说跨回合录制，或保留回合结束后的点评。
- **录制前校对字幕**　默认开启。逐句试听并修改文字和时间，可以拆分、合并、查找替换和撤销。草稿自动保存。点击确认后，每个任务会保留自己的确认稿，暂停、重试或重启都不会重新识别。关闭校对时，成片使用自动字幕。
- **字幕样式**　预览并调整字体、字号和颜色。

### 武器筛选与按键

- **按单次击杀筛选武器**　只选 AWP 时，AWP → AK-47 → AWP 会分成两段，剪掉中间的 AK-47 击杀。连续的匹配击杀仍然连着播，没有匹配击杀的回合会跳过。可以叠加穿烟、盲狙等击杀类型。
- **按键可视化**　1.1.0 加入的六个自定义键位仍显示在左下角金额上方。跨回合的解说录制中，选手复活后按键会重新显示。

### 优化

- 更换武器筛选后，可复用已有录像重新剪辑。受害者回放、击杀计数、慢动作和音乐卡点只跟随保留下来的击杀。
- 未变化的片段可复用已分离的人声和自动字幕。更换字幕样式不会重新识别。录制起点或解说结束位置变动时，任务日志会提示未能显示或明显缩短的字幕。

### Commentary & subtitles

- **A page of its own.** Match commentary has moved from Highlight reel to **Commentary & subtitles** in the sidebar. Choose a demo and a player, then paste the Bilibili link of the same match or select a local recording. POVForge matches the commentary, isolates the voice on your PC and writes Chinese or English captions in the language spoken.
- **Choose your own start and end.** Consecutive rounds become one continuous clip that keeps the buy time and the commentary in between. You can also listen to the broadcast, mark a start and an end, and let the picture follow the commentary across rounds or keep the reaction after a round.
- **Caption review** is on by default. Listen to each line, edit text and timing, split, merge, find and replace, or undo. Drafts save automatically. Each queued video keeps its own confirmed copy through pauses, retries and restarts. Turn off review to use automatic captions.
- **Caption style.** Preview and adjust the font, size and color.

### Weapon filters and key overlay

- **Weapons are filtered kill by kill.** With only AWP selected, AWP → AK-47 → AWP becomes two shots and the AK-47 kill is cut out. Consecutive matching kills stay together, and rounds with no match are skipped. Kill types such as through smoke and no-scope can be combined with weapons.
- **Key overlay.** The six custom keys from 1.1.0 stay above the money counter in the bottom left. In commentary clips that span several rounds, they return when the player respawns.

### Improvements

- After you change the weapon filter, existing footage can be reused and cut again. Victim replays, the kill counter, slow motion and music cues follow only the kills that remain.
- Unchanged clips can reuse cached speech and automatic captions. Changing the subtitle style does not trigger recognition. If a cut starts late or speech ends earlier, the task log flags confirmed lines that are missing or substantially shorter.
