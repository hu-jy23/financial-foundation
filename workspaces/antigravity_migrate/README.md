# Antigravity 离线会话管理

在 WSL 中进入本目录后运行。Python 3.10+，只用标准库。原始数据默认来自 ~/.gemini/antigravity，输出默认放在 ~/.local/share/antigravity-migrate 下按北京时间命名的独立目录。

```bash
python3 migrate.py all
python3 migrate.py all --id 466bd6c2-e971-482c-bf10-3d62ee7f08d2
```

打开命令最后输出的 library/index.html。默认列出主会话，展开子会话或切换到全部会话。首页能搜对话正文，单会话页切到全部记录后还可以搜工具调用。点击加载更多继续阅读。无需服务器和原账号。

换机时复制整个时间戳目录，保留 raw 和 library 的相对位置。只复制 library 也能读对话，但无法打开附件。若需重新生成离线库，先校验再导出。

```bash
python3 migrate.py verify --out ~/.local/share/antigravity-migrate/20261214-141735
python3 migrate.py export --out ~/.local/share/antigravity-migrate/20261214-141735
```

在 Codex 中选对项目和分支，提供目标会话 handoff.md 的本地路径，要求先读交接文件，再按需查阅同目录的 dialogue.md 和 messages.json。交接文件摘录末尾八条消息，无法导入模型内部状态，也不写 Codex 的历史数据库。

raw 保存本机 SQLite 一致性快照、brain、标题、注解与关联的会话元数据。各数据库分别快照，附件按文件复制，跨文件不保证同时刻。建议在会话空闲时备份。符号链接跳过。原始备份含未脱敏的对话和工具数据，请勿分享或上传。网页和文本导出有启发式脱敏，仍需人工检查。只打开可信附件。

解析器适配当前本机的 Antigravity 步骤格式，提取用户消息、助手可见回复、工具请求和可识别的文本结果。其他系统步骤仅保留索引，原始数据库另存。未下载云端历史，不保证换账号后 Antigravity 客户端能原生恢复。
