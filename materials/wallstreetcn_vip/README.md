# 华尔街见闻 VIP 本地材料库

本目录独立保存已购华尔街见闻 VIP 原文与本地插图，**不与公开免费文章库 `materials/wallstreetcn/` 混放**。

- 当前规模：**381 篇**（深度研报 326 篇、大师课精华 3 篇、会员早报 52 篇），正文插图 2271/2271。
- 浏览入口：[index.html](index.html)（支持按类型、主题、月份、作者与关键词离线筛选）｜[CATALOG.md](CATALOG.md)。
- 单篇结构沿用 `SourcePost/<文章标题>/`，内含 `article.md`（供 Agent 精读）、`article.html`（离线阅读）、`assets/`（本地图片）、`raw.json`（原件）与 `metadata.json`。

## 常用命令（在 `wt-recent` 根目录执行）

```bash
# 增量拉取（自动跳过已完整保存的文章，可调整 --since 回溯更早日期）
python3 materials/wallstreetcn_vip/维护/acquire_vip.py acquire --since 2026-10-01

# 重建目录、离线网页入口与 SQLite FTS5 全文检索库
python3 materials/wallstreetcn_vip/维护/acquire_vip.py build

# 本地全文检索（支持中文词组与英文代码）
python3 materials/wallstreetcn_vip/维护/acquire_vip.py search "循环融资"
python3 materials/wallstreetcn_vip/维护/acquire_vip.py search "沃什" --limit 20
```
