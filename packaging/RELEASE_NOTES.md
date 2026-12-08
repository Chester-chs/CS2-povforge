## PovForge v0.31.1

### 不会再多开一个 PovForge

- PovForge 已经开着时再启动一次，不会再多开一个，而是把已打开的窗口调到前面，最小化的也会恢复。
- 以前会多开一个：两个 PovForge 会一起盯着官匹下载文件夹、一起处理录制队列，可能把同一场比赛录两次。
- 如果窗口已经关掉、但还在后台把录制做完，再次打开会回到它的页面。

### 连续调设置不会再互相覆盖

- 在设置里连续拖动两个滑块（例如弹出窗口圆角和玻璃透明度）时，后一个改动偶尔会被前一次保存盖回去，页面和保存的设置都变回旧值。现在设置按改动的先后逐个保存，每个值都能保住。

### PovForge no longer starts twice

- Starting PovForge while it is open now brings the open window to the front, restored if it was minimized, instead of starting a second copy.
- Before, a second copy started: both copies would watch the matchmaking downloads folder and run the recording queue, and could record the same match twice.
- If the window is closed but a recording is still being finished in the background, starting the app again shows its page.

### Quick changes to settings no longer undo each other

- Moving two sliders in Settings one after the other (for example the popup corner radius and glass transparency) could let the earlier save finish last and put the second value back, both on the page and in the saved settings. Settings are now saved one after another, in the order you change them, and every value is kept.
