#!/usr/bin/env bash
# doubao-skill-manager 前置依赖：python3、opencli 2.x、Chrome Browser Bridge。
# 用法: bash scripts/install_deps.sh [--check]
# 退出码: 0 工具就绪；1 装不上 python3 / opencli；2 扩展或 daemon 未连通。
# 已经可用的 opencli 2.x 不升级。本脚本不代登录 doubao.com。
set -euo pipefail

CHECK_ONLY=0
if [[ "${1:-}" == "--check" ]]; then
  CHECK_ONLY=1
elif [[ -n "${1:-}" ]]; then
  printf '%s\n' "用法: bash scripts/install_deps.sh [--check]" >&2
  exit 1
fi

say() { printf '%s\n' "$*"; }
have() { command -v "$1" >/dev/null 2>&1; }

say "== doubao-skill-manager 依赖检查 =="

if ! have python3; then
  say "未检测到 python3。请先安装 Python 3，再重跑本脚本。"
  exit 1
fi
say "python3: $(command -v python3) ($(python3 --version 2>&1))"

ensure_node() {
  if have node && have npm; then
    return 0
  fi
  say "未检测到 node/npm。"
  if ! have brew; then
    say "请先安装 Node.js（https://nodejs.org）或 Homebrew，再重跑。"
    exit 1
  fi
  if [[ "$CHECK_ONLY" == "1" ]]; then
    say "[check] 需要: brew install node"
    exit 1
  fi
  say "→ brew install node"
  brew install node
}

install_opencli() {
  ensure_node
  if [[ "$CHECK_ONLY" == "1" ]]; then
    say "[check] 需要: npm install -g @jackwener/opencli"
    exit 1
  fi
  say "→ npm install -g @jackwener/opencli"
  npm install -g @jackwener/opencli
}

OPENCLI_BIN="$(command -v opencli || true)"
if [[ -z "$OPENCLI_BIN" ]]; then
  sandbox="$(ls "$HOME/Library/Application Support/Doubao"/sandbox_runtime/bases/*/bin/opencli 2>/dev/null | tail -1 || true)"
  if [[ -n "$sandbox" ]]; then
    say "PATH 上没有 opencli。豆包桌面端自带一份，但本技能的脚本调用的是 PATH 上的 opencli。"
  fi
  install_opencli
  OPENCLI_BIN="$(command -v opencli || true)"
fi

if [[ -z "$OPENCLI_BIN" ]]; then
  say "opencli 仍不可用。"
  exit 1
fi

VER="$("$OPENCLI_BIN" --version 2>/dev/null | head -1 || true)"
MAJOR="$(printf '%s\n' "$VER" | grep -oE '[0-9]+' | head -1 || true)"
say "opencli: $OPENCLI_BIN ($VER)"
if [[ -z "${MAJOR}" || "$MAJOR" -lt 2 ]]; then
  say "需要 opencli 2.x。"
  install_opencli
  OPENCLI_BIN="$(command -v opencli || true)"
  if [[ -z "$OPENCLI_BIN" ]]; then
    say "安装后仍找不到 opencli。"
    exit 1
  fi
  VER="$("$OPENCLI_BIN" --version 2>/dev/null | head -1 || true)"
  MAJOR="$(printf '%s\n' "$VER" | grep -oE '[0-9]+' | head -1 || true)"
  say "opencli: $OPENCLI_BIN ($VER)"
  if [[ -z "${MAJOR}" || "$MAJOR" -lt 2 ]]; then
    say "安装后仍不是 opencli 2.x。"
    exit 1
  fi
fi

say ""
say "== opencli doctor =="
DOCTOR="$("$OPENCLI_BIN" doctor 2>&1 || true)"
printf '%s\n' "$DOCTOR"

rc=0
printf '%s' "$DOCTOR" | python3 -c '
import json, sys
text = sys.stdin.read()
start = text.find("{")
if start < 0:
    raise SystemExit(2)
obj, _ = json.JSONDecoder().raw_decode(text[start:])
data = obj.get("data") if isinstance(obj, dict) else None
if not isinstance(data, dict):
    data = obj if isinstance(obj, dict) else {}
ext = bool(data.get("extensionConnected"))
daemon = bool(data.get("daemonRunning"))
print("extensionConnected=" + str(ext).lower())
print("daemonRunning=" + str(daemon).lower())
raise SystemExit(0 if ext and daemon else 2)
' || rc=$?

if [[ "$rc" -ne 0 ]]; then
  say ""
  say "扩展或 daemon 未连通。安装 Chrome 扩展 Browser Bridge："
  say "  1) 打开 https://github.com/jackwener/opencli/releases 下载最新扩展"
  say "  2) Chrome → chrome://extensions → 开发者模式 → 加载已解压的扩展程序"
  say "  3) 再跑: bash scripts/install_deps.sh"
  say "  4) 仍连不上: opencli daemon restart"
  exit 2
fi

say ""
say "ready: python3 + opencli 2.x，extensionConnected=true"
say "login: 脚本不代登录。继续 list / check / delete 之前，确认 Chrome 已登录 https://www.doubao.com 。未登录就停。"
exit 0
