# POVForge privacy policy · 隐私政策

This notice covers POVForge 1.4.1 through 1.4.3. When upgrading from 1.4.0 or earlier, verify the provider and address before saving an older AI key again. Those versions did not bind stored keys to an endpoint. [中文说明](#中文说明)

## What stays on this PC

- POVForge processes demos, recordings and edits locally. It does not need a Steam password, a Steam Guard code or permission to trade items. Weapon skins and keyboard overlays come from the match recording. The local interface listens on 127.0.0.1. External assistant access and its optional HTTP service start disabled.
- Matching a selected player to their CS2 picture can read the active Steam account ID and the selected players' CS2 settings. Enabling automatic matchmaking recording additionally reads locally signed-in Steam IDs, display names and recent-login metadata. Switching it off clears the cached account list and the selected account. Recorded tasks and history may still identify players.
- Recording uses [HLAE](https://github.com/advancedfx/advancedfx) to launch CS2 with the recording hook and -insecure. Use that session for demos only. CS2 configuration files are backed up before recording and restored afterwards. Changed copies that need preserving stay under %LOCALAPPDATA%\povforge\cs2_settings_conflicts by default. New settings files stay in place. If an edit cannot be preserved, restoration stops for the affected file and the backup stays pending.
- App preferences, activity logs, caches, task history and encrypted AI keys are kept in the user's local application data. Work files and recordings live in the selected folders. The diagnostic export is a local file. Review it before sharing. After using the new installer, uninstalling leaves recordings, preferences and caches in place. A full installation replaces matching program files. Keep personal files outside the installation directory.

## Network requests

Recipients can see ordinary connection details such as the sender's IP address. Their own policies govern processing and retention.

| When | Destination and data |
| --- | --- |
| Startup, checking for updates, requesting missing map artwork | [GitHub](https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement) receives release or asset requests, including the map name for artwork. |
| Matching a player's picture | [ProSettings](https://prosettings.net/) receives public profile requests. An unknown nickname is used for online lookup only on explicit request. Turn off player matching to skip it. |
| A FACEIT intro with no cached screenshot | The browser loads the public [FACEIT](https://www.faceit.com/) scoreboard using the match ID from the demo filename. Disable match intros to skip this. |
| Recording or recognition tools are needed | Program files and models are downloaded from GitHub or [Hugging Face](https://huggingface.co/privacy). Recognition and voice separation run locally. Steam, CS2, WebView2 and other external programs have their own network behaviour. |
| Online music, video references or commentary | [Openverse](https://openverse.org/) receives search terms, and the requested source site or media host receives the selected link or media ID. This includes Bilibili for online commentary. |
| Online lyrics search or translation | [LRCLIB](https://lrclib.net/) receives the query. [MyMemory](https://mymemory.translated.net/) receives lines needing translation. The assistant defaults to local recognition without translation. |
| AI chat or an enabled external assistant | The selected model endpoint receives questions and tool results, which may include filenames, full paths, player names, SteamIDs, match statistics and log excerpts. The endpoint may be a relay or a local service that uses cloud models. Check its privacy policy and settings. External clients control where they send results. |

The app stores chat history in memory. Closing it does not delete a provider's copy. You can remove a stored key in AI settings. Older unbound records stay inactive until you replace them. Each confirmation applies to one operation in the current chat. Changing the provider or API address stops the previous key from being sent to the new endpoint. Only save a replacement for a destination you trust.

## 中文说明

本文适用于 POVForge 1.4.1 至 1.4.3。1.4.0 及更早版本保存的 AI 密钥没有绑定接口。升级后请先核对服务商和完整地址，再按需重新保存密钥。软件不会自动发送未绑定的旧密钥。

新版在本机解析 Demo、录制和剪辑。匹配画面时可读取当前 Steam 账号 ID 和所选玩家的 CS2 视频设置。只有开启官匹自动录制时才会读取本机登录账号列表和最近登录信息。关闭后清空账号列表缓存及所选账号，已有任务和成片历史仍保留。录制时 HLAE 会加载录制组件，请勿用这次 CS2 会话进入在线服务器。录制前会备份设置，还原时如需保留冲突副本，默认放在 %LOCALAPPDATA%\povforge\cs2_settings_conflicts。

启动时会向 GitHub 查询更新。加载地图、职业选手资料和 FACEIT 片头时可能用到地图名、公开页面地址和比赛 ID。关闭选手配置匹配和整场片头即可停用对应查询。未收录的昵称需主动查询。在线音乐、视频和解说功能会访问你选择的服务和媒体源。识别组件按需下载，在本机运行。助手默认不联网搜词或翻译，主动选择后会向 LRCLIB 发送搜索词、向 MyMemory 发送待译文本。

AI 助手会将提问、工具结果等发送至你配置的实际接口，可能含路径、SteamID、昵称、比分和部分日志。本机接口也可能由该服务转发到云端。请先确认地址和服务商的隐私条款。可在设置中删除密钥或关闭外部助手控制。程序关闭会清空本机对话内存，第三方的留存由其政策决定。使用新版安装器更新后，卸载会保留录制文件、本机设置和缓存。完整安装会替换同名程序文件，请把个人文件放在安装目录以外。请先检查诊断文件再分享。

[使用指南](guide.zh-CN.md) · [User guide](guide.en.md) · [Third-party notices](../THIRD_PARTY_NOTICES.md)
