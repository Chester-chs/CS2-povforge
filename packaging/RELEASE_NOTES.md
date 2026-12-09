## PovForge v0.36.0

- 新增 AI 助手（MCP）：在 设置 → AI 助手 打开后，Claude Code、Codex、Gemini CLI、Cursor、VS Code、Cherry Studio、LM Studio 等客户端里的大模型（DeepSeek、通义千问、智谱、Kimi、豆包、Gemini、GPT、Claude、本地 Ollama 模型等）可以帮你查 demo、找高光回合、加入整场录制或集锦、开始录制、看进度。设置页给出各客户端的配置，复制就能用。
- 默认关闭，只在本机。AI 加入的任务要等调用“开始录制”才会录，开录前照常检查 CS2、Steam 和反作弊客户端；它不能删文件，也不能改 CS2 设置。只能填地址的客户端（如 Open WebUI）可以打开本机网址，要带令牌；只有函数调用的模型可以用 povforge-cli agent 命令。
- New: AI assistants (MCP). Turn them on under Settings → AI assistants, and the model in Claude Code, Codex, Gemini CLI, Cursor, VS Code, Cherry Studio, LM Studio and other clients (DeepSeek, Qwen, GLM, Kimi, Doubao, Gemini, GPT, Claude, local Ollama models …) can find demos and highlight rounds, queue a whole match or a reel, start recording and follow progress. The settings page shows each client's setup to copy.
- Off by default and on this PC only. Work an assistant adds records only after it calls start recording, with the usual checks of CS2, Steam and anti-cheat clients first; it can't delete files or change CS2 settings. Clients that only take an address (Open WebUI, say) can use a local address with a token; models with function calling only can use povforge-cli agent.
