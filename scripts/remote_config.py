#!/usr/bin/env python3
"""
远程仓库默认配置与推送管理：Organization 确认、remote 绑定、推送状态查询。

输入：registry 路径（默认：本技能目录下 skills-registry.yaml）
输出：配置读写、推送状态报告
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

try:
    import yaml
except ImportError:
    yaml = None  # type: ignore

sys.path.insert(0, str(Path(__file__).resolve().parent))

from git_remote_utils import (
    DEFAULT_URL_TEMPLATE,
    build_git_meta,
    get_push_status,
    has_git,
    needs_push,
    push_skill,
    setup_remote,
    suggest_remote_url,
)
from skills_config import (
    load_config,
    registry_path as config_registry_path,
    remote_defaults_from_config,
    skills_root_path,
)


def registry_path_from_cwd(explicit: Path | None = None) -> Path:
    """解析 registry：固定在本技能目录（与 skills-config 同级）。"""
    if explicit:
        return explicit.resolve()
    return config_registry_path(load_config())


def is_config_initialized(cfg: dict[str, Any]) -> bool:
    return bool(cfg.get("initialized_at"))


def skills_root_from_registry(data: dict[str, Any]) -> Path:
    """从 config 获取 skills 真身根目录。"""
    cfg = load_config()
    if is_config_initialized(cfg):
        return skills_root_path(cfg)
    return Path(".agents/skills").resolve()


def get_remote_defaults(data: dict[str, Any]) -> dict[str, Any]:
    """从 skills-config 或 registry 读取 remote 默认配置。"""
    cfg = load_config()
    defaults = remote_defaults_from_config(cfg)
    if defaults:
        return defaults
    return data.get("remote_defaults") or {}


def load_registry(path: Path) -> dict[str, Any]:
    """加载 registry；不存在返回默认结构。"""
    if path.exists() and yaml:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    return {
        "version": 1,
        "remote_defaults": {},
        "managed_contexts": [],
        "skills": [],
    }


def save_registry(path: Path, data: dict[str, Any]) -> None:
    """保存 registry。"""
    if not yaml:
        print("ERROR: PyYAML required. Install: pip install pyyaml", file=sys.stderr)
        sys.exit(1)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        yaml.dump(data, allow_unicode=True, default_flow_style=False, sort_keys=False),
        encoding="utf-8",
    )


def skills_root_from_registry(data: dict[str, Any]) -> Path:
    """从 registry 或默认路径获取 skills 真身根目录。"""
    return Path(".agents/skills").resolve()


def existing_git_by_name(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """索引中已有 skill 的 git 块，按 name 索引。"""
    result: dict[str, dict[str, Any]] = {}
    for s in data.get("skills", []):
        if isinstance(s, dict) and s.get("name"):
            git = s.get("git")
            result[s["name"]] = git if isinstance(git, dict) else {}
    return result


def cmd_show(args: argparse.Namespace) -> int:
    """显示 remote 配置与各 skill 远程状态。"""
    reg_path = registry_path_from_cwd(args.registry)
    data = load_registry(reg_path)
    cfg = load_config()
    defaults = get_remote_defaults(data)
    print(f"Registry: {reg_path}")
    if is_config_initialized(cfg):
        print(f"Config: {cfg.get('workspace', {}).get('skills_root')} (initialized)")
    print()
    print("## remote (from skills-config)")
    if not defaults:
        print("  (remote disabled or not configured — run skills_config.py init)")
    else:
        for k, v in defaults.items():
            print(f"  {k}: {v}")
    print("\n## skills remote status")
    for s in data.get("skills", []):
        git = s.get("git") or {}
        flag = "PUSH" if git.get("push_remote") else "ok"
        print(
            f"  - {s.get('name')}: remote={git.get('remote_url') or '-'} "
            f"status={git.get('push_status')} [{flag}]"
        )
    return 0


def cmd_set_org(args: argparse.Namespace) -> int:
    """
    设置默认远程 Organization（写入 skills-config.yaml）。

    输入：--org 组织名；可选 provider / push-policy / visibility
    """
    cfg = load_config()
    remote = cfg.setdefault("remote", {})
    remote["enabled"] = True
    remote["provider"] = args.provider
    remote["organization"] = args.org
    remote["visibility"] = args.visibility
    remote["push_policy"] = args.push_policy
    remote["url_template"] = args.url_template or DEFAULT_URL_TEMPLATE
    from skills_config import save_config

    save_config(cfg)
    print(f"Saved remote.organization = {args.org}")
    print(f"URL template: {remote['url_template']}")
    return 0


def cmd_suggest_url(args: argparse.Namespace) -> int:
    """输出某 skill 的建议远程 URL。"""
    reg_path = registry_path_from_cwd(args.registry)
    data = load_registry(reg_path)
    defaults = get_remote_defaults(data)
    org = defaults.get("organization")
    if not org:
        print("ERROR: remote_defaults.organization not set", file=sys.stderr)
        return 1
    url = suggest_remote_url(
        args.skill,
        org,
        defaults.get("url_template", DEFAULT_URL_TEMPLATE),
    )
    print(url)
    return 0


def cmd_setup_remote(args: argparse.Namespace) -> int:
    """为 skill 绑定 git remote（使用 --url 或默认 org 推导）。"""
    reg_path = registry_path_from_cwd(args.registry)
    data = load_registry(reg_path)
    defaults = get_remote_defaults(data)
    skill_dir = skills_root_from_registry(data) / args.skill

    if not has_git(skill_dir):
        print(f"ERROR: {skill_dir} is not a git repo", file=sys.stderr)
        return 1

    remote_url = args.url
    if not remote_url:
        org = defaults.get("organization")
        if not org:
            print("ERROR: provide --url or set remote_defaults.organization", file=sys.stderr)
            return 1
        remote_url = suggest_remote_url(
            args.skill,
            org,
            defaults.get("url_template", DEFAULT_URL_TEMPLATE),
        )

    if args.dry_run:
        print(f"[dry-run] git remote add origin {remote_url}")
        return 0

    setup_remote(skill_dir, remote_url)
    print(f"Remote set: {args.skill} -> {remote_url}")

    # 更新索引中该 skill 的 git 块
    existing = existing_git_by_name(data)
    git_meta = build_git_meta(skill_dir, args.skill, defaults, existing.get(args.skill))
    git_meta["push_remote"] = args.push_remote if args.push_remote is not None else git_meta["push_remote"]

    updated = False
    for s in data.get("skills", []):
        if s.get("name") == args.skill:
            s["git"] = git_meta
            updated = True
            break
    if not updated:
        data.setdefault("skills", []).append({"name": args.skill, "git": git_meta})
    save_registry(reg_path, data)
    return 0


def cmd_set_push_remote(args: argparse.Namespace) -> int:
    """手动设置某 skill 是否需要推送远程。"""
    reg_path = registry_path_from_cwd(args.registry)
    data = load_registry(reg_path)
    for s in data.get("skills", []):
        if s.get("name") == args.skill:
            git = s.setdefault("git", {})
            git["push_remote"] = args.push_remote
            save_registry(reg_path, data)
            print(f"Set {args.skill}.git.push_remote = {args.push_remote}")
            return 0
    print(f"ERROR: skill not in registry: {args.skill}", file=sys.stderr)
    return 1


def cmd_push_status(args: argparse.Namespace) -> int:
    """列出需要推送的 skills。"""
    reg_path = registry_path_from_cwd(args.registry)
    data = load_registry(reg_path)
    root = skills_root_from_registry(data)
    pending: list[str] = []

    for s in data.get("skills", []):
        name = s.get("name")
        if not name:
            continue
        skill_dir = root / name
        git = s.get("git") or {}
        if git.get("push_remote") and needs_push(skill_dir):
            pending.append(name)
            print(f"  NEED PUSH: {name} ({get_push_status(skill_dir)})")
        elif git.get("push_remote") and git.get("push_status") == "no_remote":
            print(f"  NEED REMOTE SETUP: {name} (suggested: {git.get('suggested_remote_url')})")

    if not pending and args.json:
        print("[]")
    print(f"\nTotal pending push: {len(pending)}")
    return 0


def cmd_push(args: argparse.Namespace) -> int:
    """推送指定 skill 到远程。"""
    reg_path = registry_path_from_cwd(args.registry)
    data = load_registry(reg_path)
    skill_dir = skills_root_from_registry(data) / args.skill

    if args.dry_run:
        print(f"[dry-run] would push {args.skill}")
        return 0

    push_skill(skill_dir)
    print(f"Pushed: {args.skill}")

    # 刷新 push 状态
    defaults = get_remote_defaults(data)
    existing = existing_git_by_name(data)
    git_meta = build_git_meta(skill_dir, args.skill, defaults, existing.get(args.skill))
    git_meta["push_remote"] = False
    for s in data.get("skills", []):
        if s.get("name") == args.skill:
            s["git"] = git_meta
            break
    save_registry(reg_path, data)
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Remote git defaults and push management")
    parser.add_argument("--registry", type=Path, help="Path to skills-registry.yaml")

    sub = parser.add_subparsers(dest="command", required=True)

    p_show = sub.add_parser("show", help="Show remote_defaults and skill remote status")
    p_show.set_defaults(func=cmd_show)

    p_org = sub.add_parser("set-org", help="Set default remote organization")
    p_org.add_argument("--org", required=True, help="GitHub/GitLab organization or user")
    p_org.add_argument("--provider", default="github", choices=["github", "gitlab", "custom"])
    p_org.add_argument("--visibility", default="private", choices=["private", "public"])
    p_org.add_argument("--push-policy", default="ask", choices=["ask", "always", "never"])
    p_org.add_argument("--url-template", help="e.g. https://github.com/{organization}/{skill_name}.git")
    p_org.set_defaults(func=cmd_set_org)

    p_suggest = sub.add_parser("suggest-url", help="Suggest remote URL for a skill")
    p_suggest.add_argument("--skill", required=True)
    p_suggest.set_defaults(func=cmd_suggest_url)

    p_setup = sub.add_parser("setup-remote", help="Bind git remote for a skill")
    p_setup.add_argument("--skill", required=True)
    p_setup.add_argument("--url", help="Remote URL (default: from organization template)")
    p_setup.add_argument("--push-remote", type=lambda x: x.lower() == "true", default=None)
    p_setup.add_argument("--dry-run", action="store_true")
    p_setup.set_defaults(func=cmd_setup_remote)

    p_set_push = sub.add_parser("set-push-remote", help="Set whether skill should push to remote")
    p_set_push.add_argument("--skill", required=True)
    p_set_push.add_argument("--push-remote", type=lambda x: x.lower() == "true", required=True)
    p_set_push.set_defaults(func=cmd_set_push_remote)

    p_status = sub.add_parser("push-status", help="List skills needing push")
    p_status.add_argument("--json", action="store_true")
    p_status.set_defaults(func=cmd_push_status)

    p_push = sub.add_parser("push", help="Push skill to remote")
    p_push.add_argument("--skill", required=True)
    p_push.add_argument("--dry-run", action="store_true")
    p_push.set_defaults(func=cmd_push)

    args = parser.parse_args()
    sys.exit(args.func(args))


if __name__ == "__main__":
    main()
