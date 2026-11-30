## [ERR-20261118-PAR] staging metadata validation

**Logged**: 2026-11-18
**Priority**: low
**Status**: resolved
**Area**: tests

Empty parent lists and absent optional parent fields compared unequal. Normalize empty optional values in manage.py before validation; actual nonempty differences still fail.

## [ERR-20261118-CHR] browser sandbox

**Logged**: 2026-11-18
**Priority**: low
**Status**: resolved
**Area**: tests

Headless Chrome exits133: crashpad socket denied by sandbox. Local report rendering retried with escalated execution.

## [ERR-20261118-ID] source path substitution

**Logged**: 2026-11-18
**Priority**: medium
**Status**: resolved
**Area**: docs

3738385 event gold ID was corrupted by an asset-directory string. Author assigned a local fix; expand validator to event associations and use unique placeholders.

## [ERR-20261118-QAH] browser preview base URL

**Logged**: 2026-11-18
**Priority**: low
**Status**: resolved
**Area**: tests

The temporary preview uses a base URL for assets; clicking a fragment navigated out of the preview and removed QA state. Prevent default navigation in the test while allowing the actual reader click handler to expand its target.

- 排序页浏览器检查的注入脚本与原页同名const冲突，未运行；改用IIFE隔离检查变量，页面脚本不变。
