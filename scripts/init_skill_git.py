#!/usr/bin/env python3
"""
对 .agents/skills/ 下尚未 Git 管理的 skill 子目录单独执行 git init 与首次提交。
可选：按 registry 中 remote_defaults 绑定远程 origin。

输入：--root 真身目录；可选 --only 指定单个 skill 名
输出：初始化结果摘要
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    import yaml
except ImportError:
    yaml = None

from git_remote_utils import setup_remote, suggest_remote_url
from skills_config import (
    DEFAULT_URL_TEMPLATE,
    collect_roots,
    load_config,
    remote_defaults_from_config,
    skills_root_path,
    is_initialized as config_initialized,
)


def load_remote_defaults() -> dict:
    """从 skills-config 读取 remote 默认配置。"""
    cfg = load_config()
    return remote_defaults_from_config(cfg)


def has_git(skill_dir: Path) -> bool:
    """判断目录是否已是 Git 仓库。"""
    return (skill_dir / ".git").is_dir()


def init_skill_repo(
    skill_dir: Path,
    dry_run: bool = False,
    setup_remote_url: str | None = None,
) -> bool:
    """
    为单个 skill 初始化 Git 并首次提交；可选绑定 remote。

    输入：skill 目录、是否仅预览、远程 URL
    输出：是否成功初始化（已存在 Git 返回 False）
    """
    if has_git(skill_dir):
        return False
    if not (skill_dir / "SKILL.md").is_file():
        return False
    if dry_run:
        print(f"[dry-run] would git init: {skill_dir}")
        if setup_remote_url:
            print(f"[dry-run] would git remote add origin {setup_remote_url}")
        return True

    subprocess.run(["git", "init"], cwd=skill_dir, check=True, capture_output=True)
    subprocess.run(["git", "add", "."], cwd=skill_dir, check=True, capture_output=True)
    subprocess.run(
        ["git", "commit", "-m", "chore: initialize skill repository"],
        cwd=skill_dir,
        check=True,
        capture_output=True,
    )
    if setup_remote_url:
        setup_remote(skill_dir, setup_remote_url)
        print(f"  remote: {setup_remote_url}")
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="Git-init individual skill directories")
    parser.add_argument("--root", default=None, help="Single skills root (default: central skills_root)")
    parser.add_argument("--all-roots", action="store_true", help="Init across all scan roots (central + host tool + extra). Caution: may git-init host-tool built-in skills")
    parser.add_argument("--only", help="Only init this skill name")
    parser.add_argument("--dry-run", action="store_true", help="Preview without changes")
    parser.add_argument("--setup-remote", action="store_true", help="Add origin from skills-config remote.organization")
    parser.add_argument("--registry", help="Deprecated; use skills-config.yaml")
    args = parser.parse_args()

    cfg = load_config()
    if args.root:
        roots = [Path(args.root).resolve()]
    elif args.all_roots:
        roots = [r["path"] for r in collect_roots(cfg)]
    elif config_initialized(cfg):
        roots = [skills_root_path(cfg)]
    else:
        roots = [Path(".agents/skills").resolve()]

    remote_defaults = load_remote_defaults()
    org = remote_defaults.get("organization")
    url_template = remote_defaults.get("url_template", DEFAULT_URL_TEMPLATE)

    # 汇总所有根的候选目录，按真实路径去重（避免软链重复初始化）
    candidates: list[Path] = []
    seen_real: set[Path] = set()
    for root in roots:
        if not root.exists():
            continue
        for child in sorted(root.iterdir()):
            if not child.is_dir() or child.name.startswith("."):
                continue
            real = child.resolve()
            if real in seen_real:
                continue
            seen_real.add(real)
            candidates.append(child)

    inited = 0
    skipped = 0

    for child in candidates:
        if args.only and child.name != args.only:
            continue
        if has_git(child):
            print(f"  skip (has git): {child.name}")
            skipped += 1
            continue
        remote_url = None
        if args.setup_remote and org:
            remote_url = suggest_remote_url(child.name, org, url_template)
        if init_skill_repo(child, dry_run=args.dry_run, setup_remote_url=remote_url):
            print(f"  init: {child.name}")
            inited += 1

    print(f"Done: {inited} initialized, {skipped} skipped")


if __name__ == "__main__":
    main()
