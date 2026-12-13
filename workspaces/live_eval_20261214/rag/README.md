# G1 同源 Hybrid RAG

在 WSL 的 wt-recent 根目录运行。全部生成文件位于本模块的 index/，包括 SQLite、日志、游标和向量缓存。该目录由 Git 忽略。

```bash
python3 workspaces/live_eval_20261214/rag/indexer.py build --dense-backend auto
python3 workspaces/live_eval_20261214/rag/indexer.py sync-stream
python3 workspaces/live_eval_20261214/rag/retriever.py --query "甲骨文 CDS 算力" --cutoff "2026-12-12T23:59:59+08:00" --top-k 8
python3 workspaces/live_eval_20261214/rag/test_rag.py
```

在 live_eval_20261214 为导入根的进程中，调用 `from rag.retriever import retrieve`。调用者负责冻结 cutoff_ts、在 watcher 追加完整行后执行 sync-stream，并在评测记录里保存 backend、refs、context_text 指纹、耗时和检索参数。同一次赛跑复用一次检索的结果。查询只读，未同步的行不会自动进入结果。

## 语料

- VIP 按 manifest 和原文读取。免费文章只取 SourcePost 子目录的 article.md 和对应 metadata.json，排除说明文和采集元数据。若当前工作树没有免费库，仅读同一工作树 HEAD 的对应 Git 对象，构建输出 free_git_revision。未向工作区还原原件。
- day_*.json 与 articles_*.json 收录快讯、日历及资讯。只拿到摘要的文章标识为 article_summary。实时流使用 watcher 的 doc_id 和 published_at，重复 ID 保留首份，建库时完整归档优先。修订稿需要新 ID 和修订公开时间。
- 索引范围是共同的见闻材料池。未读取图谱正文、图谱生成物、教材和机构材料。材料池的容量与 G2 已吸收的篇目数可不同。
- sync-stream 用同一事务提交文档、FTS、词频和字节游标。半行等下次再读，坏行使整次写入回滚。输入约定为只追加的 UTF-8 JSONL，换文件或截断会触发去重重扫。文件中任意位置的原地编辑需要重新 build。

## 防泄漏与评测

- 强制调用者提供含时区的 ISO-8601 截点，精度上限为微秒。统一换算 UTC 整数微秒，仅取 published_at 严格早于截点的记录。VIP 优先采用北京时间，只有日期的材料按当天 23:59:59 +08:00。原始时间只到分钟时按所标分钟转换，数据本身不能区分该分钟内的先后。
- 每次检索在一个 SQLite 读事务内完成。先用时间索引确定候选，再计算两个排名。库内有晚于或等于截点的块时，在内存为合格块建立临时 FTS5，防止全库文档频率和平均长度影响历史 BM25。历史回放比最新截点检索慢。TF-IDF 只在合格行上拟合，并按有序块 ID 复用。API 向量只对合格 ID 对应的行进行点积。
- 此处证明的是按给定发布时间隔离。原站事后静默改稿、错误时间、事后修订的宏观值和采集延迟无法从单份归档还原。需要验证历史时点的实际可得性时，另行保留每次观察的原始版本与首次可见时间。若触发新闻在 detected_at 前已发布且已同步，它也符合时间条件。
- 中文按标题、段落和标点切块，目标 500–700 字，重叠约 80 字。BM25 标题权重 1.6，正文 1.0。查询抽取前 128 个不同的中英文检索词。离线第二路使用固定哈希的字词特征和 sklearn TF-IDF 余弦。每路取 max(80, 8 × top_k)，RRF 按名次从 1 起加和 1/(60+rank)。可选分数乘数为 1 + recency_weight × 2^(-天数/7)，默认无衰减。按块返回，refs 对文档 ID 去重。字数预算包含引文头与分隔符。
- auto 全量构建依次尝试智谱、OpenAI 和 tfidf。前两者会把标题、正文块及查询发给所选服务。凭据只通过 schemas.load_secret 加载。纯离线使用 --dense-backend tfidf。sync-stream 默认沿用上次后端，先提交本地索引，再补远端向量。可显式指定 --dense-backend zhipu 或 openai 补算缺失向量。远程耗时另计。查询 auto 在远端不可用时返回实际使用的 tfidf。显式要求远端时失败会报错，便于固定评测配置。
- API 缓存按模型隔离，已成功批次可在请求失败后复用。当前完整模型发布为 embeddings.npz 和 chunk_ids.json。TF-IDF 仅需 SQLite 中的词频。比较实验时应分开报告真实向量与离线结果。
