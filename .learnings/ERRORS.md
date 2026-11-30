# Errors

## [ERR-20261116-001] original_agent_resume

**Logged**: 2026-11-16
**Priority**: medium
**Status**: resolved
**Area**: infra

### Summary
原作者/root/scale_18连续三次恢复均返回Bad Request，纯文字诊断亦失败。

### Error
`Agent errored: {"detail":"Bad Request"}`

### Context
3749421原作者返修，独立审阅已完成。其他文章继续；已询问用户是否允许新的完整上下文agent接手并保留原署名。

### Suggested Fix
恢复原agent，或在用户同意后由新agent另记返修者。

### Resolution
2026-11-16：用户明确允许新agent接手。/root/revise_3749421完成返修，root复核采用；保留/root/scale_18原署名，另记实际返修者。

## [ERR-20261116-002] historical_writer_unavailable

**Logged**: 2026-11-16
**Priority**: medium
**Status**: resolved
**Area**: infra

### Summary
三个早期试点的原作者produce_ai、produce_korea、produce_basis均返回live agent path not found。

### Context
历史署名可追溯，但原会话agent已不在可恢复列表。审阅完成；用户已明确授权三个完整上下文新agent接替，正在返修，原署名保留。

### Suggested Fix
要求原作者返修时，先确认历史agent可恢复；经明确授权另记接替返修者，保留原署名。

### Resolution
2026-11-16：用户明确批准三篇接替；revise_ai、revise_korea、revise_basis各完成返修，root复核采用。原作者及前次编辑归属保留。

## [ERR-20261116-SIT] Sites构建执行环境

**Priority**: medium
**Status**: resolved
**Area**: infra

网站适配时受限环境访问Sites Git返回无法连接，Node同步调用Git返回spawnSync EPERM。通过受审查的联网／构建命令完成必要操作；凭据仅经隐藏stdin传入，不保存到文件。使用Sites与self-improvement skill记录本次处理。

## [ERR-20261116-SIZ] Sites单次Git推送大小

**Priority**: medium
**Status**: resolved
**Area**: infra

一次推送78.8MiB被平台拒绝，单次上限64MiB（非仓库总容量）。临时发布检出保留失败提交，再拆分图表为两个源代码提交推送；全部内容就绪后才保存和部署最终版本。

已拆成两个低于64MiB的源代码提交，最终完整源a01ae3d717b6f4de8b31b595e4e6d7dee57daee6已推送；仅最终版本用于部署。
