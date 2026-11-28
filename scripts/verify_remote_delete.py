#!/usr/bin/env python3
"""豆包技能云端删除带外验证。

输出证据：
1. Preferences user_skill_sync_info_v2 技能总数与名单剩余数（云端清单缓存）
2. （可选，给 --repo 时）本地技能仓库匹配名单的 untracked 目录数（写回证据，应为 0）
3. saman 日志 ApplyMissingUserRemoteDeletes 行数（同步器尊重删除的证据，应 >0）

用法:
    python3 verify_remote_delete.py
    python3 verify_remote_delete.py --pattern '^qa-' --repo /path/to/skills-repo
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

DEFAULT_PATTERN = r".*"
DEFAULT_PREFS = Path.home() / "Library/Application Support/Doubao/Default/Preferences"
DEFAULT_REPO = None  # 可选；用 --repo 显式指定本地技能仓库
LOG_DIR = Path.home() / "Library/Application Support/Doubao/sdk_storage/log"


def find_skill_info(obj):
    """递归查找 user_skill_sync_info_v2 对象。"""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "user_skill_sync_info_v2" and isinstance(v, dict):
                return v
            r = find_skill_info(v)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for x in obj:
            r = find_skill_info(x)
            if r is not None:
                return r
    return None


def check_preferences(prefs_path: Path, pattern: str) -> None:
    if not prefs_path.exists():
        print(f"[1] Preferences 不存在: {prefs_path}")
        return
    data = json.loads(prefs_path.read_text())
    info = find_skill_info(data)
    if not info:
        print("[1] 未找到 user_skill_sync_info_v2，无法验证")
        return
    pat = re.compile(pattern)
    for ws, v in info.items():
        if isinstance(v, dict) and "skills" in v:
            skills = v["skills"]
            hits = [
                s.get("name") or s.get("id", "")
                for s in skills
                if pat.match(s.get("name", "") or s.get("id", ""))
            ]
            print(f"[1] workspace={ws}")
            print(f"    skills 总数: {len(skills)} | 名单剩余: {len(hits)}")
            for h in sorted(hits):
                print(f"      - {h}")


def check_repo(repo: Path, pattern: str) -> None:
    if not (repo / ".git").exists():
        print(f"[2] 非 git 仓库: {repo}")
        return
    out = subprocess.run(
        ["git", "status", "--short"], cwd=repo, capture_output=True, text=True
    ).stdout
    pat = re.compile(pattern)
    hits = [
        line for line in out.splitlines()
        if line.startswith("??") and pat.match(line[3:].lstrip("/"))
    ]
    print(f"[2] 本地仓库匹配名单 untracked 目录数: {len(hits)}")
    for h in hits[:10]:
        print(f"      {h}")
    if not out.strip():
        print("    (git status 完全干净)")


def check_saman_log(pattern: str) -> None:
    logs = sorted(LOG_DIR.glob("saman_2026*.log"))
    if not logs:
        print(f"[3] 无 saman 日志: {LOG_DIR}")
        return
    newest = logs[-1]
    count = 0
    try:
        count = sum(
            1 for _ in newest.open(encoding="utf-8", errors="replace")
            if "ApplyMissingUserRemoteDeletes" in _
        )
    except OSError as e:
        print(f"[3] 读日志失败: {e}")
        return
    print(f"[3] saman 日志 {newest.name}: ApplyMissingUserRemoteDeletes 行数 = {count}")


def main() -> None:
    ap = argparse.ArgumentParser(description="豆包云端技能删除带外验证")
    ap.add_argument("--pattern", default=DEFAULT_PATTERN, help="名单正则")
    ap.add_argument("--repo", default=None, help="可选：本地技能仓库路径（给了才跑第 2 项检查）")
    ap.add_argument("--prefs", default=str(DEFAULT_PREFS), help="Preferences 路径")
    args = ap.parse_args()

    check_preferences(Path(args.prefs), args.pattern)
    if args.repo:
        check_repo(Path(args.repo), args.pattern)
    else:
        print("[2] 未提供 --repo，跳过本地仓库检查")
    check_saman_log(args.pattern)


if __name__ == "__main__":
    main()
