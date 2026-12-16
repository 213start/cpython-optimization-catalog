# CPython 优化实验台账

**直接打开 [index.html](index.html)**。HTML 内含样式、脚本和全部展示数据，单独复制到其他电脑即可浏览，不需要启动服务。筛选只改变目录的可见项目。右上角可将完整目录和结论导出到 CSV。

首次整理于 2026-12-16。范围为 CPython 3.14.6t 在 Facebook DLRM、RecSDK DLRM 和 HSTU 的近期源码优化，以及相关 CPU 短测。初始快照包含 9 个方向、40 个受测版本、90 组整模对照、271 对配对记录。以后以生成页面实时统计为准。

## 阅读与查重

- [优化点目录](index.html#catalog) 支持编号、符号、源码路径、关键词和补丁 SHA-256 查询。按 `/` 聚焦搜索框。完整编号直接定位单个版本，其余关键词按空格取交集。
- [实测明细](index.html#results) 以相同机制分表。直接链接形如 [S13](index.html#detail-S13) 或 [p12r](index.html#detail-p12r)。展开“逐对数据”可核对顺序和运行标识。每个版本的“返回目录”跳回对应行。
- [补充表](index.html#supplement) 保存 CPU、三方消融、双基线及插桩诊断。[外部对照](index.html#controls) 单列多进程、框架队列和原版参数扫描等，均不并入整模配对总数。
- [撤回记录](index.html#archive) 保留旧编号、原因和替代关系。p02b 及相关旧组合的 51 对整模记录、40 个 CPU 配对值已排除，不要重新纳入。
- [统计口径](index.html#method) 解释吞吐、时延、复验、模型入口和单位。汇总中的“提速”仅指整模吞吐上升，不等于建议启用。

查重新想法时，先搜函数名和同类操作，再核对触发条件、具体改动、对象持有期或唤醒条件。补丁相同但卡号、并发、负载或轮次不同的结果，归到原编号。实现变化时给出新编号，并在 `related` 中说明和旧版的差异。不同基线要分开比较，例如 guard 对原版与 guard 对旧 A。

## 数据如何维护

**修改 JSON 后重新生成 HTML。** 本仓库不依赖上级工作区、CPython 源码、原始日志或其他 Git 仓库。所有文本采用 UTF-8 和 LF。

| 路径 | 用途 |
|---|---|
| [data/points](data/points) | 每个版本一份 JSON。以 [S13](data/points/S13.json) 为多阶段示例，以 [p01k](data/points/p01k.json) 为只有 CPU 数据的示例 |
| [data/tables](data/tables) | 每张辅助表单独保存，用稳定的 `key` 和 `ids` 与优化点关联 |
| [data/context.json](data/context.json) | 原版并发度、进程、框架配置及归因诊断 |
| [data/catalog.json](data/catalog.json) | 版本、日期、基线及撤回记录 |
| [build.py](build.py) 和 [web](web) | 标准库构建脚本及页面模板 |
| [tests/check_ui.py](tests/check_ui.py) | 可选浏览器回归检查 |

### 给已有优化点追加数据

1. 在对应 JSON 的 `rows` 中找到同一模型、入口、并发、GIL、物理卡、阶段、对照和统计单位的分组。条件相同就向 `pairs` 追加。新工况或独立复验新增一行，用 `stage` 清楚区分日期、入口或阶段。
2. `a` 和 `b` 永远依次填对照、候选的绝对吞吐。`order` 的 `AB` 表示对照先运行，`BA` 表示候选先运行。`la`、`lb` 是该组 `lat` 指标对应的毫秒值。未采时延时两项均用 `null`。`cpu`、次要的 `p95` 或 `p99` 可省略，填入时写数值百分比，例如 `-2.5` 表示下降 2.5%。`ref` 记录可唯一定位该对实验的两臂运行 ID，组级 `ref` 写原始证据名和筛选条件。
3. 复核模型正确性、同板干扰、配对方向和独立复验范围。更新 `conclusion`、`decision` 和必要的 `notes`，同步修改 [data/catalog.json](data/catalog.json) 的 `updated`。数值由脚本按原始配对重算，文字结论由维护人结合正确性与适用范围判断。

### 追加新优化点

1. 在 [data/points](data/points) 下复制同类记录，改成唯一编号 `<id>.json`，替换所有旧配对、身份、关系、描述和结论。`group` 决定目录方向，`family` 相同且方向相同的变体共享明细表。`rank` 控制排列次序。增加新方向或新机制无需改页面模板。
2. 记录 `source` 的文件与函数，在 `mechanism` 说清条件和动作。`identity` 记录补丁名、SHA-256 和已知提交。`links` 引用有关的已有编号。组合版还需填写 `members`。`aliases` 可纳入历史运行名。
3. 无独立整模配对时使用空 `rows`、明确的 `scope` 和指向补充表的 `primary_table`。在 [data/tables](data/tables) 中补齐该表的 `ids`、列名、行值与来源。未知收益不能记成 0%。

### 生成和验证

在仓库根目录使用 Python 3.10 或更新版本执行。

```powershell
python -X utf8 -B build.py
python -X utf8 -B build.py --check
git diff --check
```

构建会检查重复编号、完全相同的补丁哈希、重复配对、关联目标、分组、缺列、数值和页面锚点。`--check` 只核对当前 HTML 与输入是否一致。检查通过后把本次数据改动与 `index.html` 一起提交。哈希不同的补丁仍可能使用同一种机制，需根据描述人工核对。

可选的 `python -X utf8 -B tests/check_ui.py` 使用 Playwright。Windows 默认以无头模式检查 Edge，也可用 `CATALOG_BROWSER` 指定可用浏览器通道。首版已在 1440 × 950 和 390 × 844 逐项验证跳转、返回、筛选、展开与导出。

## 初始版本的数据来源

| 证据目录 | 收录范围 |
|---|---|
| `cpython-probes-20261214` | 卡 7 主实验 152 对，包括 p12d、p12r。三方区组派生的 36 个比较、RecSDK 双基线 6 组及 CPU 短测另列 |
| 旧 A 与 B 的两次归档 | 卡 15 受控入口 24 对、卡 7 原入口 12 对，分别保留基线和入口 |
| `cpython-mp6-20261215` | 卡 6 属性方向 23 对，含先导、过程版本及对旧 A 的增量。多进程对照单列 |
| `cpython-mutex-card15-20261215` | 卡 15 的 S01、S02 合计 20 对，卡 5 的 S11 至 S23 合计 36 对。部分比较共用原版 |
| `cpython-share5-1215-91fd` | 卡 5 共享对象 4 对及原版采样 |
| `cpython-thread-review-20261216` | p12r 周期分解、指令采样归类和部分时延复算 |

这些来源名称用于追溯。仓库存放浏览和重算汇总所需的数据及补丁身份，不包含模型权重、解释器库、源码补丁正文、全量批次日志或主机访问配置。
