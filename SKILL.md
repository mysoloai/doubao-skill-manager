---
name: doubao-skill-manager
display_name: 豆包技能管理
version: "2.3.0"
description: 管理豆包「个人技能」（网页版，opencli 驱动 doubao.com/chat/skills 管理视图）：批量删除个人技能（云端真删，优先按云端 id 精确匹配、逐个校验计数器）、全量列出个人技能清单（含云端 id）、核对本地技能仓库是否有源。加载后先执行 scripts/install_deps.sh，缺 python3 或 opencli 2.x 就安装，扩展未连通则停下。v2.2.0 起卡片身份从 React props 读云端 id，同名技能不再误删，显示名重复时强制要求 --ids。v2.1.0 兼容 opencli 2.x 返回信封，页面不可见（锁屏/最小化/后台标签）时自动回退页面内 JS 点击，无需人工把浏览器切到前台。触发词：「管理豆包技能」「删除豆包技能」「豆包技能中心」「云端删技能」「把 XX 技能从豆包删掉」「查豆包技能」「豆包技能列表」。不用于：豆包对话/消息操作（opencli doubao 站点适配器）、创建新技能（create-skill）、豆包会员/付费咨询。
allowed-tools:
  - Bash(opencli:*)
  - Bash(python3:*)
  - Bash(bash:*)
  - Bash(npm:*)
  - Bash(brew:*)
  - Read
---

> **OpenCLI 2.x syntax**: page commands use `opencli browser <command> ... --session <name>`. Examples below that show `opencli browser <session> <command>` are legacy 1.x and must be converted. Native `type`/`click` need a visible page; `eval`/`fill` work on a locked/background session.


# Doubao Skill Manager（网页版）

管理豆包账号下的**个人技能**：列清单、批量删除（云端真删）、核对本地仓库是否有源。
v2.0.0 起改用**网页版**（opencli 驱动浏览器操作 `https://www.doubao.com/chat/skills`
的「市场 → 管理 → 技能」视图）；旧桌面端 AX 方案已废弃（WebView 易崩、需 App 前台，历史见 git）。
实测依据（2026-10-15）：118 个个人技能批量删除零失败，逐个与顶部「技能 N」计数器精确对账。

**v2.1.0（2026-10-28）opencli 2.x 适配**：剥掉 `{"ok":..., "data":...}` 返回信封；
原生点击被拒（页面不可见）时自动回退页面内 `element.click()`；后台标签页被节流时
轮询等待管理视图就绪（最长约 90s），不再一次超时就失败。
**v2.1.1**：就绪判据改为「个人」分组已渲染（市场页的空标题 `section` 不算），空分组给 10s 渲染宽限。
**v2.2.0（2026-11-11）按 ID 优先**：卡片身份（云端 id / 技能目录名）从 React props 读取
（DOM 属性上不暴露，且 `statusTag` 分支不在 `children` 里，要遍历 props 的所有子值）；
`delete` 新增 `--ids`，**定位一律优先用 id**；显示名重复时（如两个「会话交接」）按名字删会
命中列表靠前那张，脚本直接拒绝并要求改用 `--ids`；删后额外校验目标 id 已从列表消失；
日志改走 stderr，`list --json` 的 stdout 可被直接解析。

**v2.3.0**：加载后先跑 `scripts/install_deps.sh`。缺 python3 或 opencli 2.x 会安装；已经可用的 opencli 2.x 不升级。扩展或 daemon 没连通时退出码 2，不继续 list / check / delete。

## Step 0（必做，加载后先做）

任何 `list` / `check` / `delete` 之前先在本技能目录执行：

```bash
bash scripts/install_deps.sh --check    # 先看缺什么
bash scripts/install_deps.sh            # 缺 python3 / opencli 2.x 就装
```

退出码 0 才继续。退出码 1 是 python3 或 opencli 装不上。退出码 2 是 Browser Bridge 还没连上，按脚本打印的步骤让用户安装扩展（`https://github.com/jackwener/opencli/releases` → `chrome://extensions` → 开发者模式 → 加载已解压的扩展程序），装完再跑一次。不要跳过这步直接操作页面。

判据：`opencli doctor` 里 `extensionConnected` 和 `daemonRunning` 都为 true，且 Chrome 已登录 `https://www.doubao.com`。登录态脚本查不了，未登录就停，让用户登录后再继续。

- **窗口不要求可见**：锁屏/最小化/不在当前 Space 时原生输入不可用，脚本会自动走 JS 点击回退（`eval` 不受窗口可见性影响）；后台标签页会被 Chrome 节流，进入管理视图可能慢几十秒，属正常。
- 技能是**豆包账号的云端数据**——网页删除即云端真删（桌面端下次同步会跟随移除本地副本）。

## 命令（在本技能目录下执行）

```bash
python3 scripts/doubao_skill.py list [--json] [--full]     # 列出个人技能（名称 + 云端 id + 描述）+ 推荐分组数量 + 计数器
python3 scripts/doubao_skill.py check --repo <本地技能仓库>  # 核对每个个人技能在本地是否有对应目录 + SKILL.md
python3 scripts/doubao_skill.py delete --all                # 删除全部个人技能
python3 scripts/doubao_skill.py delete --ids "123456789012"  # 【推荐】按云端 id 删除，精确到单个技能
python3 scripts/doubao_skill.py delete --names "技能A,技能B"  # 按显示名删除（同名多个时会被拒绝）
python3 scripts/doubao_skill.py delete --ids "X" --dry-run   # 走完整流程但在确认弹窗处取消（演示/自检）
```

- `list` 默认只全量加载「个人」分组；`--full` 连「推荐」分组也全量（更慢但计数准确）。
  `--json` 每条含 `name` / `id`（云端技能 id）/ `key`（技能目录名）/ `desc`。
- `check` 退出码：全部命中 0 / 有未命中 1，可作核对门禁；未命中的多为中文显示名，往
  `references/name-map.json` 补映射后重跑。
- `delete` 无默认目标：必须显式 `--all` / `--ids` / `--names`，三者互斥。**优先用 `--ids`**：
  脚本按 id 定位卡片，删前校验命中的卡片 id 与目标一致，删后再校验该 id 已消失。
  `--names` 仅在显示名唯一时可用；同名多个会直接拒绝（退出码 2）并打印候选 id。
  `--all` 也走 id 列表逐张删。删除约 16 秒/个，批量可放后台跑。
- 日志走 stderr，`--json` 的结构化结果走 stdout，可直接 `... --json > out.json`。

## 安全边界（NEVER DO）

- **只操作「个人」分组。「豆包推荐」只读**——永不点击其右键菜单，永不删除（其条目实际也删不掉）。
- **每个删除都必须校验顶部「技能 N」计数器 -1**（脚本内置）；连续 3 次失败自动中止并保留现场。
- 大批量删除前先用 `list` + `check` 确认本地仓库都有源；别在页面结构异常（脚本报「无法进入管理视图」）时盲删。
- **任务收尾不自动关闭**浏览器页面/会话——保留给用户核对，只有用户明确要求才关。
- 批量删除期间**不要并发操作同一页面**（另一个会话/手动点击会与脚本互抢）。
- **显示名重复的技能只能用 `--ids` 删**（同名按名字删会命中列表靠前那张，脚本已拒绝执行）；下手前用 `list --json` 核对 id 与 `key`（技能目录名）是否为目标。
- **删前核对命中的 id**：脚本在右键后校验命中卡片 id 与目标一致，不一致立刻中止；改脚本时别去掉这一步。

## 页面机制速记（改版时按此修复）

- 进入路径：`open` URL →（市场页）点右上「管理」→ 点「技能 N」tab → 出现「个人 / 豆包推荐」分组。
  脚本按「轮询 + 语义兜底」做：每轮先按 `data-probe-role` 找，找不到再按「管理」/「^技能 N$」文本定位，最长重试约 90s；**就绪判据 = 「个人」分组出现**（市场页的空标题 section 不算）。
- 卡片列表**懒加载分页**：初始 10 个左右 + 「查看更多」按钮逐页追加；判定加载完 = 按钮消失且数量连续稳定。
- 分组定位看 `h2` 文本（个人 / 豆包推荐）；卡片选择器用 `[class*="managementCard-"]`（CSS module 哈希后缀会随发版变化，前缀稳定）；改版致 0 匹配时用 `opencli browser <session> state` 重新定位并更新脚本。
- 删除 = 卡片派发 `contextmenu` 事件 → 菜单项「删除」（Radix menuitem）→ **DOM 确认弹窗**（`role=dialog`，「确认删除该技能？」，点红色「删除」按钮）→ 云端真删。
- 顶部计数器 `技能 N` = 个人 + 推荐 + 少量隐藏项（实测 +2 固定偏移）——**只信增量 delta，不拿绝对值当个人数**。

## Gotchas（2026-10-15 实测，2026-10-28 补 opencli 2.x 三条；改脚本前必读）

1. **右键前必须先把卡片 `scrollIntoView`**：列表滚动后 DOM 第一张卡片可能在视口上方，菜单会开在屏幕外（y 为负），之后所有物理点击全部落空、却都返回 `clicked:true`——静默假成功。脚本已内置视口自检，别去掉。
2. **确认弹窗是 DOM dialog，不是原生 confirm**——opencli 原生 click 与页面内 `element.click()` 都可用；若将来改成原生 `confirm()`，click 会阻塞卡死，需改走 API 等价验证。
3. **click 返回 `clicked:true` ≠ 生效**：所有断言用 `eval` 读实时 DOM（计数器/卡片数）；连续 miss 时换新会话名重试（opencli 会话退化，见 opencli-browser 技能）。
4. **列表随时可能重渲染收起**（加载/删除后回到「10 + 查看更多」）——删除循环必须能对「当前第一张卡」自愈重试，而不是缓存引用。
5. 名称匹配用**页面显示名**（中文名如「周报填充」≠ 本地目录名；英文名会被豆包改成 Title Case，如 `publish-wechat` → `Publish Wechat`），对应关系见 `references/name-map.json`。
6. **opencli 2.x 返回信封**：`browser eval` / `click` 返回 `{"ok":true,"data":...}`，`data` 常是 JSON 字符串。解析必须先剥信封再读内层，否则 `sections`/`clicked` 恒为空——表现为「无法进入管理视图」而页面其实正常。
7. **原生输入需要可见页面**：锁屏/最小化/其他 Space 时 `click` 报 `COMMAND_EXEC: Native input requires a visible browser page`（`--window foreground`、`windows.update focused` 都可能被系统拒绝）。不要因此判定失败——回退 `eval` + `element.click()`（脚本已内置），同时注意后台标签页被节流、SPA 切换可能延迟几十秒。
8. **探针属性会被重渲染抹掉**：`data-probe-role` 打在按钮上，页面一重渲染就没了。点击必须自带语义兜底（按文本/正则重新定位），不能只依赖标记。
9. **「有 section」不等于进了管理视图**：市场页也有 `section` 容器（h2 为空，`JS_STATE` 过滤后为空数组）。就绪判据必须是「个人」分组出现；只判"有 section"会在点了「管理」但还没点「技能」tab 时提前返回，个人列表恒为空（2026-10-28 实测踩到）。
10. **同一显示名可以对应多个技能**：豆包允许两个技能都叫「会话交接」（显示名来自 skill 的 `display_name`），页面 DOM 属性上**没有 id**，两张卡视觉上完全一样。唯一的区分方式是从卡片 `__reactProps` 递归取值：`item.id` 在 `statusTag` 分支里，**不在 `children` 里**，只顺着 children 走会永远读不到 id（2026-11-11 实测踩到，表现为 id 全为 null）。现在 `metaOf` 会遍历 props 的所有子值，`list --json` 的 `id`/`key` 字段就是这么来的。
11. **按显示名删会命中列表里靠前那张**：同名场景下旧逻辑会误删排在前面的那个（2026-11-11 差点误删新版 `doubao-session-handoff`）。现在 `resolve_targets` 遇到同名直接拒绝（退出码 2）并打印候选 `id/目录名`，要求改用 `--ids`。

## 验收清单（改脚本后跑一遍）

```bash
python3 -m py_compile scripts/doubao_skill.py
python3 scripts/doubao_skill.py list --json > /tmp/s.json   # stdout 必须是纯 JSON，条目都应带 id
python3 scripts/doubao_skill.py delete --ids <某个id> --dry-run  # 弹窗处取消，计数器不变
```

`resolve_targets` 是纯函数，可直接单测同名拒绝 / id 精确命中 / 名字唯一三种分支。

## 深度核验（可选）

删除后要做带外核验（不依赖页面自证）时运行：

```bash
python3 scripts/verify_remote_delete.py [--repo <本地技能仓库>]
```

输出三项证据：① 桌面端 Preferences 云端清单（`user_skill_sync_info_v2`）技能总数；② 本地仓库未跟踪目录数（给了 `--repo` 时）；③ saman 日志 `ApplyMissingUserRemoteDeletes` 行数（>0 = 同步器已按删除处理）。
