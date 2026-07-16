#!/usr/bin/env python3
"""
扫描 skills 中心目录，提取元数据并写入本技能目录下的 skills-registry.yaml。

输入：--root 真身目录路径（默认从 skills-config.yaml 的 workspace.skills_root 读取）
输出：stdout 摘要；可选 --write-registry 写入 <skill-dir>/skills-registry.yaml
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    import yaml
except ImportError:
    yaml = None  # type: ignore

sys.path.insert(0, str(Path(__file__).resolve().parent))
from git_remote_utils import build_git_meta
from skills_config import (
    DEFAULT_SKILLS_ROOT,
    apply_watch_and_commit,
    check_all_skills,
    collect_roots,
    git_dirty,
    is_initialized,
    load_config,
    registry_path as config_registry_path,
    remote_defaults_from_config,
    skills_root_path,
)


def parse_frontmatter(skill_md: Path) -> dict[str, Any]:
    """
    解析 SKILL.md YAML frontmatter。

    输入：SKILL.md 路径
    输出：frontmatter 键值字典；解析失败返回空字典
    """
    text = skill_md.read_text(encoding="utf-8", errors="replace")
    match = re.match(r"^---\s*\n(.*?)\n---", text, re.DOTALL)
    if not match:
        return {}
    if yaml:
        data = yaml.safe_load(match.group(1))
        return data if isinstance(data, dict) else {}
    # 无 PyYAML 时的简易回退
    result: dict[str, Any] = {}
    for line in match.group(1).splitlines():
        if ":" in line and not line.startswith(" "):
            key, _, value = line.partition(":")
            result[key.strip()] = value.strip()
    return result


def git_last_commit_date(skill_dir: Path) -> str | None:
    """
    获取 skill 目录 Git 最后提交日期。

    输入：skill 目录路径
    输出：ISO 日期字符串 YYYY-MM-DD；无 Git 或失败返回 None
    """
    git_dir = skill_dir / ".git"
    if not git_dir.exists():
        return None
    try:
        out = subprocess.check_output(
            ["git", "-C", str(skill_dir), "log", "-1", "--format=%cI"],
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
        return out[:10] if out else None
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None


def skill_updated_at(skill_dir: Path) -> str:
    """
    确定 skill 版本更新日期：Git 提交 > SKILL.md mtime > 目录 mtime。

    输入：skill 目录
    输出：ISO 8601 日期字符串
    """
    git_date = git_last_commit_date(skill_dir)
    if git_date:
        return git_date
    skill_md = skill_dir / "SKILL.md"
    if skill_md.exists():
        ts = skill_md.stat().st_mtime
        return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")
    ts = skill_dir.stat().st_mtime
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")


def extract_use_cases(description: str) -> list[str]:
    """
    从 description 提取应用场景触发词。

    输入：description 文本
    输出：触发场景列表
    """
    cases: list[str] = []

    # 中文书名号/引号内的触发词
    for m in re.finditer(r"[「『]([^」』]+)[」』]", description):
        cases.append(m.group(1).strip())

    # 英文 Use when 从句
    lower = description.lower()
    for marker in ("use when", "when the user"):
        if marker in lower:
            idx = lower.index(marker)
            tail = description[idx + len(marker) :].strip(" ：:，,。.\"'")
            if tail:
                parts = re.split(r"[,，;；]", tail)
                cases.extend(p.strip() for p in parts if p.strip() and len(p.strip()) < 80)

    # 去重保序
    seen: set[str] = set()
    unique: list[str] = []
    for c in cases:
        if c not in seen:
            seen.add(c)
            unique.append(c)

    if not unique and description:
        # 回退：取 description 前 120 字
        unique.append(description.replace("\n", " ")[:120])
    return unique[:8]


def scan_skill_dir(
    skill_dir: Path,
    root_label: str,
    root_path: Path,
    canonical_root: Path | None,
    remote_defaults: dict[str, Any] | None = None,
    existing_git: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """
    扫描单个 skill 目录元数据。

    输入：skill 目录、所在根标签、所在根路径、中心化根路径、remote_defaults、已有 git 索引块
    输出：索引条目字典；非 skill 返回 None
    """
    skill_md = skill_dir / "SKILL.md"
    if not skill_md.is_file():
        return None
    fm = parse_frontmatter(skill_md)
    name = str(fm.get("name", skill_dir.name))
    description = str(fm.get("description", "") or "")
    real = skill_dir.resolve()
    git_meta = build_git_meta(real, name, remote_defaults, existing_git)
    dirty = git_dirty(real)
    git_meta["dirty"] = dirty

    # path 优先用中心化根（若不存在则用当前根），保证远程脚本沿用稳定的相对路径
    if canonical_root and (canonical_root / name).exists():
        path = str(Path(canonical_root.name) / name)
    else:
        path = str(Path(root_path.name) / skill_dir.name)

    return {
        "name": name,
        "use_cases": extract_use_cases(description),
        "summary": description[:200] if description else f"Skill: {name}",
        "updated_at": skill_updated_at(real),
        "path": path,
        "real_path": str(real),
        "git_managed": git_meta["managed"],
        "git": git_meta,
        "has_local_changes": dirty,
        "source": "local",
    }


def discover_skills(
    root: Path,
    root_label: str,
    canonical_root: Path | None,
    registry_data: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """
    发现单个 root 下所有含 SKILL.md 的子目录。

    输入：真身根目录、根标签、中心化根路径、已有 registry（用于 remote_defaults 与 git 块合并）
    输出：索引条目列表（每条含 contexts=[root_label]、locations={label: path}）
    """
    registry_data = registry_data or {}
    remote_defaults = remote_defaults_from_config(load_config()) or registry_data.get("remote_defaults") or {}
    existing_by_name: dict[str, dict[str, Any]] = {}
    for s in registry_data.get("skills", []):
        if isinstance(s, dict) and s.get("name"):
            git = s.get("git")
            existing_by_name[s["name"]] = git if isinstance(git, dict) else {}

    skills: list[dict[str, Any]] = []
    if not root.exists():
        return skills
    for child in sorted(root.iterdir()):
        if not child.is_dir() or child.name.startswith("."):
            continue
        fname = (
            parse_frontmatter(child / "SKILL.md").get("name", child.name)
            if (child / "SKILL.md").exists()
            else child.name
        )
        existing_git = existing_by_name.get(child.name) or existing_by_name.get(fname, {})
        entry = scan_skill_dir(child, root_label, root, canonical_root, remote_defaults, existing_git)
        if entry:
            entry["contexts"] = [root_label]
            entry["locations"] = {root_label: str(child.resolve())}
            skills.append(entry)
    return skills


def discover_all_roots(cfg: dict[str, Any], registry_data: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """
    扫描全部根目录（中心化 + 宿主工具 + 额外），并按真实路径去重合并。

    - 同一个 skill 若在多个根出现（如 WorkBuddy 软链指向 .agents/skills 真身），
      只计一条，且 contexts 记录所有出现位置。
    - 优先以中心化根（central）作为权威 git 元数据来源。

    输入：配置、已有 registry
    输出：去重合并后的索引条目列表
    """
    roots = collect_roots(cfg)
    canonical_root = None
    for r in roots:
        if r["label"] == "central":
            canonical_root = r["path"]
            break

    merged: dict[str, dict[str, Any]] = {}
    for r in roots:
        for entry in discover_skills(r["path"], r["label"], canonical_root, registry_data):
            real = entry.get("real_path")
            if real in merged:
                # 合并到已有条目：补充出现位置
                prev = merged[real]
                if r["label"] not in prev["contexts"]:
                    prev["contexts"].append(r["label"])
                prev["locations"][r["label"]] = str((r["path"] / entry["name"]).resolve())
                # 若当前根是 central，用其 git 元数据覆盖（更权威）
                if r["label"] == "central":
                    prev["git"] = entry["git"]
                    prev["git_managed"] = entry["git_managed"]
                    prev["has_local_changes"] = entry["has_local_changes"]
                # path 优先指向 central
                if r["label"] == "central":
                    prev["path"] = entry["path"]
            else:
                merged[real] = entry

    # 按名称排序，输出稳定列表
    return [merged[k] for k in sorted(merged.keys(), key=lambda p: merged[p]["name"])]


def load_registry(registry_path: Path) -> dict[str, Any]:
    """加载已有 registry；不存在则返回默认结构。"""
    if registry_path.exists() and yaml:
        data = yaml.safe_load(registry_path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    return {"version": 1, "remote_defaults": {}, "managed_contexts": [], "skills": []}


def write_registry(registry_path: Path, skills: list[dict[str, Any]], merge: bool = True) -> None:
    """
    写入 skills-registry.yaml，保留 managed_contexts 与 remote_defaults。

    输入：registry 路径、skills 列表、是否合并已有配置
    """
    if not yaml:
        print("ERROR: PyYAML required. Install: pip install pyyaml", file=sys.stderr)
        sys.exit(1)
    data = load_registry(registry_path) if merge else {"version": 1, "remote_defaults": {}, "managed_contexts": [], "skills": []}
    data["skills"] = skills
    data["updated_at"] = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    registry_path.parent.mkdir(parents=True, exist_ok=True)
    registry_path.write_text(
        yaml.dump(data, allow_unicode=True, default_flow_style=False, sort_keys=False),
        encoding="utf-8",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Scan skills roots (central + host tool) and build registry index")
    parser.add_argument("--root", help="Override single skills root (disables multi-root scan)")
    parser.add_argument("--write-registry", action="store_true", help="Write skills-registry.yaml")
    parser.add_argument("--update-registry", action="store_true", help="Alias for --write-registry")
    parser.add_argument("--check-changes", action="store_true", help="Run drift check per config")
    args = parser.parse_args()

    cfg = load_config()
    if args.root:
        roots = [{"label": "custom", "path": Path(args.root).resolve()}]
    else:
        roots = collect_roots(cfg)
    root_paths = ", ".join(str(r["path"]) for r in roots)

    if args.check_changes or (is_initialized(cfg) and (cfg.get("watch") or {}).get("check_on_invoke")):
        if is_initialized(cfg):
            changes = check_all_skills(cfg)
        else:
            changes = []
            for r in roots:
                for c in sorted(r["path"].iterdir()):
                    if c.is_dir() and not c.name.startswith(".") and (c / "SKILL.md").exists() and git_dirty(c):
                        changes.append({"name": c.name, "path": str(c)})
        if changes:
            print(f"Local changes detected in {len(changes)} skill(s):")
            for c in changes:
                print(f"  - {c['name']}")

    if is_initialized(cfg) and (cfg.get("git") or {}).get("auto_commit") == "always":
        result = apply_watch_and_commit(cfg, dry_run=False)
        if result.get("committed"):
            print(f"Auto-committed: {', '.join(result['committed'])}")

    # 索引固定写在本技能目录，不随 skills_root 变化
    registry_path = config_registry_path(cfg)

    registry_data = load_registry(registry_path) if registry_path.exists() else {}
    if args.root:
        skills = discover_skills(roots[0]["path"], roots[0]["label"], None, registry_data)
    else:
        skills = discover_all_roots(cfg, registry_data)

    print(f"Scanned {len(skills)} skill(s) across: {root_paths}")
    for s in skills:
        git = s.get("git") or {}
        git_flag = "git" if s["git_managed"] else "no-git"
        remote = git.get("remote_url") or git.get("suggested_remote_url") or "-"
        push_flag = " PUSH" if git.get("push_remote") else ""
        dirty_flag = " DIRTY" if s.get("has_local_changes") else ""
        ctx = ",".join(s.get("contexts", []))
        print(
            f"  - {s['name']} [{ctx}] ({git_flag}, updated {s['updated_at']}, "
            f"remote={remote}, status={git.get('push_status')}{push_flag}{dirty_flag})"
        )

    if args.write_registry or args.update_registry:
        write_registry(registry_path, skills)
        print(f"Registry written: {registry_path}")


if __name__ == "__main__":
    main()
