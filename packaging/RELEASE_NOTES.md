## PovForge v1.4.3

### 启动与性能

- 缩小 Windows 安装包和免安装包，减少解压后的零散文件。保留随包 FFmpeg、离线 OCR 和全部 13 个 AI 工具。
- 启动和浏览比赛库时按需加载组件。限制 Demo 缓存和录制日志占用，减少重复解析和成片库扫描。
- 分块处理长音频，降低解说断句、字幕波形预览、歌词同步和音乐卡点的内存峰值。

### 稳定性

- 首次读取状态失败后会自动重试。解压期间新增的比赛会在解压结束后刷新，旧请求不再覆盖新提交的成片质检状态。
- 改善预览关闭时的资源释放，修复部分解码任务超时后仍返回不完整结果的问题。
- 加快增量更新的路径检查。若更新失败，回滚时会保留安装过程中被再次修改的文件，并在更新日志中记录其位置。

### 升级提示

首次升级到本版时，旧版更新程序需要处理较多文件，请等待完成。使用免安装版时请解压到新文件夹。从 1.4.0 或更早版本升级，请运行一次完整安装包，并在重新保存旧 AI 密钥前核对服务商和接口地址。

### Startup and performance

- Smaller Windows installer and portable ZIP, with fewer files to extract. Bundled FFmpeg, offline OCR and all 13 AI tools are included.
- Faster startup and library browsing. Demo summaries and recording logs now have memory limits. Recording plans reuse more data from the first analysis.
- Commentary cuts, waveform previews, lyric alignment and music sync process audio in blocks to reduce peak memory use.

### Reliability

- The app retries a failed startup request. New matches appear after unpacking finishes, and a delayed response can no longer hide a newly queued video check.
- Closing a preview releases resources more reliably. Timed-out audio decoders no longer return partial results as complete.
- Incremental updates check file paths faster. If an update fails, rollback preserves files edited during installation and logs where to find them.

### Upgrade notes

Your previous updater may need extra time to process the files on this first upgrade. Extract the portable ZIP into a new folder. From 1.4.0 or earlier, run the full installer once and check the provider and endpoint before saving an older AI key again.
