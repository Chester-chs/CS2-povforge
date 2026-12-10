## PovForge v0.39.0

- 集锦的每个回合现在都从第一次击杀前至少 10 秒开始，不再只提前两三秒、一上来就开枪。起点由软件自己挑：回合开始在 13 秒以内就从回合开始播；否则在 10～13 秒之间找合适的时刻，避开别人马上被击杀的瞬间，优先选刚有人阵亡之后，并避开正在开枪、换弹或大幅甩视角的时候。高光集锦、Demo击杀视角、击杀和死亡视角、双人对位和整场比赛的高光剪辑都按这个规则；残局配合保留原来的提前量。
- AI 助手（软件里的聊天和 MCP）加集锦时也一样，起点交给软件挑，不需要模型自己定。时长预估按 10 秒计算。
- Every reel round now opens at least 10 seconds before its first kill instead of two or three seconds before the shot. PovForge picks the start itself: the round's start when it began within 13 seconds; otherwise a good moment between 10 and 13 seconds before — not right before someone else is killed, preferably just after a death, and not while the player is shooting, reloading or swinging their view. Highlight reels, Kill POV, Kills + deaths, Duels and a match's highlight cut follow it; Clutch teamwork keeps its own lead-in.
- The AI assistant (the chat inside PovForge and MCP) queues reels the same way and leaves the start to PovForge. Length estimates count 10 seconds.
