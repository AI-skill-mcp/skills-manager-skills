#!/usr/bin/env python3
"""
Skill 迁移与软链工具：校验、差异对比、迁移真身、回挂软链。

子命令模式：
  --check   迁移前校验
  --diff    对比源与真身差异
  --apply   执行迁移（移动 + 软链）
  --link-only  仅创建软链（真身已存在）
"""

from __future__ import annotations

import argparse
import filecmp
import os
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator


def iter_files(root: Path) -> Iterator[Path]:
    """递归遍历目录下所有文件（跳过 .git）。"""
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d != ".git"]
        for name in filenames:
            yield Path(dirpath) / name


def relative_file_set(root: Path) -> dict[str, Path]:
    """获取目录内相对路径 -> 绝对路径映射。"""
    return {str(p.relative_to(root)): p for p in iter_files(root) if p.is_file()}


def diff_trees(source: Path, canonical: Path) -> dict[str, list[str]]:
    """
    对比两个 skill 目录差异。

    输入：源路径、真身路径
    输出：only_source / only_canonical / both_different 文件列表
    """
    src_files = relative_file_set(source) if source.exists() else {}
    can_files = relative_file_set(canonical) if canonical.exists() else {}

    only_source = sorted(set(src_files) - set(can_files))
    only_canonical = sorted(set(can_files) - set(src_files))
    both_different = sorted(
        rel
        for rel in set(src_files) & set(can_files)
        if not filecmp.cmp(src_files[rel], can_files[rel], shallow=False)
    )
    return {
        "only_source": only_source,
        "only_canonical": only_canonical,
        "both_different": both_different,
    }


def backup_dir(source: Path, backup_root: Path) -> Path:
    """
    备份源目录到 .agents/skills/.backup/<timestamp>/。

    输入：源目录、备份根
    输出：备份目标路径
    """
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    dest = backup_root / ts / source.name
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source, dest, dirs_exist_ok=True)
    return dest


def make_symlink(canonical: Path, link_path: Path, dry_run: bool = False) -> None:
    """
    创建从 link_path 指向 canonical 的软链。

    输入：真身路径、链接路径
    """
    link_path.parent.mkdir(parents=True, exist_ok=True)
    if link_path.exists() or link_path.is_symlink():
        if dry_run:
            print(f"[dry-run] would remove existing: {link_path}")
        else:
            if link_path.is_symlink() or link_path.is_file():
                link_path.unlink()
            else:
                shutil.rmtree(link_path)
    rel_target = os.path.relpath(canonical.resolve(), link_path.parent.resolve())
    if dry_run:
        print(f"[dry-run] ln -s {rel_target} {link_path}")
    else:
        link_path.symlink_to(rel_target)
        print(f"Linked: {link_path} -> {rel_target}")


def cmd_check(source: Path, canonical: Path) -> int:
    """迁移前校验，返回退出码。"""
    if not source.exists():
        print(f"ERROR: source not found: {source}", file=sys.stderr)
        return 2
    if source.is_symlink():
        print(f"OK: source is already symlink -> {source.resolve()}")
        return 0
    if canonical.exists():
        print(f"CONFLICT: canonical exists: {canonical}")
        print("Run with --diff to compare, then resolve before --apply")
        return 1
    print(f"OK: can migrate {source} -> {canonical}")
    return 0


def cmd_diff(source: Path, canonical: Path) -> int:
    """输出差异报告。"""
    if not source.exists():
        print(f"ERROR: source not found: {source}", file=sys.stderr)
        return 2
    if not canonical.exists():
        print("Canonical does not exist; no conflict.")
        return 0
    d = diff_trees(source, canonical)
    print("## Diff report")
    print(f"Source:     {source}")
    print(f"Canonical:  {canonical}")
    for key, label in [
        ("only_source", "Only in source"),
        ("only_canonical", "Only in canonical"),
        ("both_different", "Different in both"),
    ]:
        files = d[key]
        print(f"\n### {label} ({len(files)})")
        for f in files:
            print(f"  - {f}")
    return 0


def cmd_apply(
    source: Path,
    canonical: Path,
    link_back: Path | None,
    backup_root: Path,
    dry_run: bool = False,
) -> int:
    """
    执行迁移：备份 → 移动到真身 → 软链回源路径。

    输入：源、真身、回链路径、备份根
    输出：退出码
    """
    if source.is_symlink():
        print(f"Source already symlink: {source}")
        return 0
    if canonical.exists():
        print("ERROR: canonical exists; resolve conflict first (--diff)", file=sys.stderr)
        return 1

    canonical.parent.mkdir(parents=True, exist_ok=True)
    if dry_run:
        print(f"[dry-run] backup {source} -> {backup_root}")
        print(f"[dry-run] mv {source} {canonical}")
    else:
        backup_dir(source, backup_root)
        shutil.move(str(source), str(canonical))
        print(f"Moved: {source} -> {canonical}")

    target_link = link_back or source
    make_symlink(canonical, target_link, dry_run=dry_run)
    return 0


def cmd_link_only(canonical: Path, link_back: Path, dry_run: bool = False) -> int:
    """真身已存在，仅创建软链。"""
    if not canonical.exists():
        print(f"ERROR: canonical not found: {canonical}", file=sys.stderr)
        return 2
    make_symlink(canonical, link_back, dry_run=dry_run)
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Migrate skills to canonical dir and symlink back")
    parser.add_argument("--source", type=Path, help="Source skill path (tool-specific)")
    parser.add_argument("--canonical", type=Path, help="Canonical path under .agents/skills/")
    parser.add_argument("--link-back", type=Path, help="Path to create symlink (defaults to --source)")
    parser.add_argument("--backup-root", type=Path, default=Path(".agents/skills/.backup"))
    parser.add_argument("--dry-run", action="store_true")

    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--diff", action="store_true")
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--link-only", action="store_true")

    args = parser.parse_args()

    source = args.source.resolve() if args.source else None
    canonical = args.canonical.resolve() if args.canonical else None
    link_back = args.link_back.resolve() if args.link_back else source

    if args.check:
        if not source or not canonical:
            parser.error("--check requires --source and --canonical")
        sys.exit(cmd_check(source, canonical))
    if args.diff:
        if not source or not canonical:
            parser.error("--diff requires --source and --canonical")
        sys.exit(cmd_diff(source, canonical))
    if args.apply:
        if not source or not canonical:
            parser.error("--apply requires --source and --canonical")
        sys.exit(cmd_apply(source, canonical, link_back, args.backup_root, args.dry_run))
    if args.link_only:
        if not canonical or not link_back:
            parser.error("--link-only requires --canonical and --link-back")
        sys.exit(cmd_link_only(canonical, link_back, args.dry_run))


if __name__ == "__main__":
    main()
