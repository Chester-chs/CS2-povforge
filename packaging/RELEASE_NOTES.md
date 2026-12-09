## PovForge v0.34.0

- 修复：部分 demo 选好选手和武器后显示「主体画面约 0:00 · 0 段」。被拆成几段的比赛、选手信息表为空的 demo（如 falcons-vs-gamerlegion-m1-nuke-p1）现在能读出回合；最后一回合后又重开比赛的 demo 也不会再丢掉全部回合。读过的 demo 会自动重读一次。
- 曲库：曲库为空时直接显示「上传音乐…」，并说明曲库只收你加进来的歌；上传时可以一次选多首，按 Ctrl+A 加入整个文件夹。
- 外观：强调色新增白色（替换石墨色）；按钮按下时像液态玻璃一样轻轻回弹；中英文字体都改用真正的中粗（软件自带 Noto Sans SC），更清楚且不发虚；「‹ 选择比赛」的下划线不再断开；界面文字更精简。
- README 改为中文优先，配软件截图，详细说明移到使用指南。
- Fixed: some demos showed "0:00 · 0 clips" after choosing a player and weapons. Matches split into parts and demos with an empty player table now show their rounds, and a restart after the last round no longer drops every round. Demos read before are read again once.
- Music list: an empty list offers Add music… and says it holds only the tracks you add; pick several at once, or press Ctrl+A to add a whole folder.
- Look: a white accent replaces graphite, controls spring back like liquid glass when pressed, Chinese and English text use a true medium weight (Noto Sans SC is bundled) that stays crisp, the back link has one unbroken underline, and the interface says the same in fewer words.
- The README is Chinese first, with screenshots; the details moved to the user guide.
