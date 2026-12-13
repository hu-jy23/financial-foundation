# 交给 Codex 执行的任务书：构建「同源高质量 Hybrid RAG」模块

> 可直接复制下面分割线之间的全文交给 Codex 执行（建议工作目录：`D:\Study\投资&价值投资\小毕设\financial_foundation_20261020\wt-recent` 或对应 WSL 路径 `/mnt/d/Study/投资&价值投资/小毕设/financial_foundation_20261020/wt-recent`）。

---

请帮我在仓库 `/mnt/d/Study/投资&价值投资/小毕设/financial_foundation_20261020/wt-recent` 中，独立开发一个**工业级、严格防未来泄漏的「同源高质量 Hybrid RAG」模块**，用于作为双层知识图谱（G2）的公平对照组（G1）。

### 一、严格边界（严禁越界修改）
1. **只允许在 `workspaces/live_eval_20261214/rag/` 目录内新建和修改文件**；不要修改仓库内其他任何目录（不要动 `graph/`、`materials/`、`schemas.py`、`watcher/`、`market/`、`graph_ctx/`、`runners/`）。
2. 可以只读导入 `workspaces/live_eval_20261214/schemas.py`（了解共享路径常量 `VIP_ARCHIVE_ROOT`、`FREE_ARCHIVE_ROOT`、`WSCN_JOBS_ROOT`、`CORPUS_STREAM_PATH`、`load_secret`）。
3. **绝对禁止**打印、硬编码或向 Git 提交任何 API Key（运行期如需调向量 API，仅调用 `schemas.load_secret` 读取）。

### 二、同源语料来源（确保与知识图谱 100% 同源）
索引器必须自动汇聚以下 4 类本地同源语料，每条文档统一标准化为 `(doc_id, source_kind, title, author, published_at_iso, url, body_text)`：
1. **已购华尔街见闻 VIP 归档**（`materials/wallstreetcn_vip/维护/manifest.json` + `materials/wallstreetcn_vip/SourcePost/<folder>/article.md`）：381 篇深度研报/会员早报/大师课；优先使用 `display_time_bjt` 转标准 ISO-8601（`+08:00`），缺时间时用 `display_date + "T23:59:59+08:00"` 保守处理防泄漏。
2. **免费华尔街见闻归档**（`materials/wallstreetcn/` 下的 `SourcePost/*/article.md` 及 metadata/manifest，若存在自动解析；注意不要把非文章目录或说明文档混入）。
3. **近期日更抓取的快讯与文章 JSON**（`workspaces/recent_expectations_20261202/jobs/wscn/day_*.json` 与 `articles_*.json`）：提取其中的 `lives`、`macro`、`articles`。
4. **实时增量流**（`workspaces/live_eval_20261214/store/corpus_stream.jsonl`）：支持增量 `ingest_stream()`——每当 24/7 实时监听抓到新快讯/新日历/新文章并追加到该文件后，可毫秒级增量写入索引，无需全量重建！

### 三、检索质量与防泄漏硬要求（要经得起 AI 导师挑刺）
为了彻底堵死“你故意把 RAG 做成弱鸡关键词匹配”的质疑，本模块必须实现**真正的 Hybrid RAG**：
1. **智能中文分块（Chunking）**：长研报按标题/自然段切成约 `500–700` 字语义块（保留 `~80` 字重叠），每块携带父文档 `title`、`published_at`、`author`、`doc_id`；短快讯单条成块。
2. **双路混合检索 + RRF 重排**：
   - **稀疏路（Sparse）**：SQLite `FTS5`（`trigram` 或中文二元/三元分词 + `bm25()` 打分），支持纯中文子串、英文代码（`CoreWeave`、`HBM3E`、`ORCL`、`CDS`、`SOFR`）精准匹配；
   - **稠密/语义路（Dense）**：支持通过纯 `requests` + `numpy` 调用真实语义向量 API（首选 `智谱API Key.txt` 的 `embedding-3` 接口 `https://open.bigmodel.cn/api/paas/v4/embeddings`，备选 `OpenAI_CodexKey.txt` 的 `text-embedding-3-small`），向量持久化缓存到本地 `rag/index/embeddings.npz` + `chunk_ids.json`（只对新增块计算，绝不重复花钱）；并内置 `--dense-backend tfidf`（基于已安装的 `sklearn` 字符+词 n-gram TF-IDF 余弦相似度）作为零网络离线/单测回退后端！
   - **融合重排**：Reciprocal Rank Fusion（RRF，`1 / (k + rank)`，默认 `k=60`），可选轻度时间加权开关 `recency_weight`（默认 `0.0`，方便在实验中对比“标准无时间衰减 RAG”与“带时间衰减 RAG”！）。
3. **绝对零未来泄漏（铁律）**：
   - 任何检索调用都必须强制传入 `cutoff_ts`（ISO-8601 字符串，如 `"2026-12-12T23:59:59+08:00"`）；
   - SQL 查询与向量矩阵掩码**都在检索阶段直接过滤 `published_at < cutoff_ts`**（不是先拿 Top-K 再事后过滤！确保返回数量不缩水且 100% 不可能泄漏截点之后任何一条文档）。

### 四、必须提供的 Python API 与 CLI 契约
在 `workspaces/live_eval_20261214/rag/` 下至少提供：
- `rag/__init__.py`
- `rag/indexer.py`：构建全量索引与增量追加 `corpus_stream.jsonl`
  - CLI：`python3 workspaces/live_eval_20261214/rag/indexer.py build --dense-backend auto|zhipu|openai|tfidf`
  - CLI：`python3 workspaces/live_eval_20261214/rag/indexer.py sync-stream`
- `rag/retriever.py`：暴露核心类与函数，供 `runners/` 直接 `import`：
  ```python
  def retrieve(
      query: str,
      cutoff_ts: str,
      top_k: int = 8,
      max_chars: int = 10000,
      recency_weight: float = 0.0,
      dense_backend: str = "auto",
  ) -> dict:
      """返回标准字典：
      {
        "query": str,
        "cutoff_ts": str,
        "backend": str,           # e.g. "hybrid_zhipu_fts5" | "hybrid_tfidf_fts5"
        "latency_sec": float,
        "hits": [
          {
            "doc_id": str,
            "chunk_id": str,
            "title": str,
            "author": str,
            "published_at": str,
            "source_kind": str,
            "score": float,
            "text": str
          }
        ],
        "context_text": str,      # 格式化好、总长度 <= max_chars、可直接注入 G1 Prompt 的文本块
        "refs": [str]             # ["3786006", ...]
      }
      """
  ```
  - 同时支持 CLI：`python3 workspaces/live_eval_20261214/rag/retriever.py --query "..." --cutoff "2026-12-12T23:59:59+08:00" --top-k 8`
- `rag/test_rag.py`：独立隔离自动化测试（使用 `tempfile` 沙盒），必须验证：
  1. **防泄漏红线测试**：写入 1 条 `cutoff` 之前和 1 条 `cutoff` 之后（完全匹配 query 关键词）的文档，断言检索结果**绝对不含** `cutoff` 之后文档；
  2. **增量流同步测试**：向临时 `corpus_stream.jsonl` 追加 1 条新事件，运行增量同步后可立即检出；
  3. **真实语料烟雾测试**：在真实已构建的本地索引上查询 `"CoreWeave 预付款 债务 违约"`（`cutoff="2026-12-12T23:59:59+08:00"`）与 `"甲骨文 CDS 算力"`，打印命中篇目、发布时间、耗时，并验证 `len(context_text) <= max_chars`。

### 五、运行环境说明
- 当前 WSL Python3 已安装：`requests`, `numpy`, `scipy`, `sklearn`, `tiktoken`, `sqlite3`, `yaml`（未装 `jieba`/`rank_bm25`/`faiss`，请直接基于已装库实现，不要额外 `pip install` 重型依赖）。
- 索引产物存放在 `workspaces/live_eval_20261214/rag/index/`，请在 `rag/.gitignore` 中忽略 `index/` 下的二进制大文件（`.sqlite`, `.npz`）。

完成后请运行 `indexer.py build`（优先测试实跑 dense embedding，若无可用额度则回退 `tfidf` 并如实报告）以及 `pytest / python3 rag/test_rag.py`，汇报构建统计（文档数、分块数、后端类型、平均单次检索延迟）与全部测试结果。

---
