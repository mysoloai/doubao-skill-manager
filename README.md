# doubao-skill-manager

管理豆包网页版「个人技能」：列出清单（含云端 id）、核对本地技能目录是否有源、按云端 id 删除。同名卡片不会按显示名误删。

> 为什么需要它：豆包技能页允许两张卡用同一个显示名。按名字删除会打到列表里靠前的那张。这个技能从卡片的 React props 读取云端 id，删除前核对 id，删除后再看顶部「技能 N」计数是否减 1。

## 核心能力

| 能力 | 命令 / 入口 | 说明 |
|---|---|---|
| 补齐依赖 | `bash scripts/install_deps.sh` | 检查 python3 与 opencli 2.x，缺了就装。扩展未连通时退出码 2 |
| 列出个人技能 | `python3 scripts/doubao_skill.py list --json` | 名称、云端 id、目录名、描述；stdout 是纯 JSON |
| 核对本地有源 | `python3 scripts/doubao_skill.py check --repo <技能仓库>` | 显示名对不上目录名时，写进 `references/name-map.json` |
| 按云端 id 删除 | `python3 scripts/doubao_skill.py delete --ids "<id>"` | 精确到一张卡。`--dry-run` 走到确认框后取消 |
| 带外核验 | `python3 scripts/verify_remote_delete.py` | 读桌面端 Preferences 缓存和同步日志，不拿页面自证当唯一证据 |

## 环境要求

- **运行时**：Python 3.9+（标准库，无 pip 依赖）。本机验证过 Python 3.14。
- **系统依赖**：macOS 或能跑 Chrome 的系统。`bash`、`python3`。安装 opencli 时需要 Node.js 18+ / npm；已有 opencli 2.x 时不必再装 Node。
- **外部服务**：已登录的 [doubao.com](https://www.doubao.com) ；[opencli](https://github.com/jackwener/opencli) 2.x 与 Chrome Browser Bridge 扩展（`opencli doctor` 里 `extensionConnected` 和 `daemonRunning` 都为 true）。
- **环境变量**：无。

## 快速上手

```bash
git clone https://github.com/mysoloai/doubao-skill-manager.git
cd doubao-skill-manager

bash scripts/install_deps.sh
# 退出码 0 后再继续。退出码 2：按脚本提示装 Browser Bridge，然后重跑。
# Chrome 需已登录 https://www.doubao.com 。脚本不代登录。

python3 scripts/doubao_skill.py list --json
python3 scripts/doubao_skill.py delete --ids "<list 里的云端 id>" --dry-run
```

`delete` 必须显式带 `--all`、`--ids` 或 `--names`，三者互斥。显示名重复时 `--names` 会直接拒绝。

## 目录结构

```
doubao-skill-manager/
├── SKILL.md                         # Agent 说明；加载后先做 Step 0
├── scripts/
│   ├── install_deps.sh              # 前置依赖
│   ├── doubao_skill.py              # list / check / delete
│   └── verify_remote_delete.py      # 删除后的带外核验
├── references/
│   └── name-map.json                # 显示名 → 目录名，仓库里是示例
├── LICENSE
└── README.md
```

## 开发说明

- **维护模式**：私用和开源两套。私用原件留在本机技能仓，名称对照里的个人条目不进这个仓库。本仓库是开源线，`references/name-map.json` 只放示例。公开行为有变更时，手动同步到两边。
- **测试**：`python3 -m py_compile scripts/doubao_skill.py scripts/verify_remote_delete.py` 与 `bash -n scripts/install_deps.sh`。页面上的删除验收需要已登录的浏览器，见 `SKILL.md` 的验收清单。

## 协议

本项目采用 [PolyForm Noncommercial 1.0.0](LICENSE)：可以自用、修改和再分发，不能用于商业用途。
