#!/usr/bin/env python3
"""
Skills 中心化管理配置读写：初始化确认项持久化、路径解析、变动检测与自动提交。

配置与索引固定保存在本技能目录下（与 scripts/ 同级），不依赖用户配置的 skills 中心路径：
  <skills-manager>/skills-config.yaml
  <skills-manager>/skills-registry.yaml

这样即使用户把 workspace.skills_root 改成非 .agents/skills/，仍能找到配置。
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    import yaml
except ImportError:
    yaml = None  # type: ignore

DEFAULT_SKILLS_ROOT = ".agents/skills"
CONFIG_FILENAME = "skills-config.yaml"
REGISTRY_FILENAME = "skills-registry.yaml"
DEFAULT_URL_TEMPLATE = "https://github.com/{organization}/{skill_name}.git"
# 旧版路径（仅迁移读取，不再写入）
LEGACY_CONFIG_REL = ".agents/skills-config.yaml"
LEGACY_REGISTRY_REL = ".agents/skills-registry.yaml"


def skill_package_dir() -> Path:
    """
    本技能包根目录（含 SKILL.md 与 scripts/）。

    输入：无（基于本文件位置）
    输出：skills-manager 技能根 Path
    """
    return Path(__file__).resolve().parent.parent


def _require_yaml() -> None:
    if not yaml:
        print("ERROR: PyYAML required. Install: pip install pyyaml", file=sys.stderr)
        sys.exit(1)


def default_config(cwd: Path | None = None) -> dict[str, Any]:
    """
    生成默认配置结构。

    输入：工作目录（用于推导 workspace.root）
    输出：默认配置字典
    """
    cwd = (cwd or Path.cwd()).resolve()
    return {
        "version": 1,
        "initialized_at": None,
        "workspace": {
            "root": str(cwd),
            "scope": "project",
            "skills_root": DEFAULT_SKILLS_ROOT,
            "tool_skills_dir": None,
            "extra_roots": [],
        },
        "remote": {
            "enabled": False,
            "provider": "github",
            "organization": None,
            "visibility": "private",
            "push_policy": "ask",
            "url_template": DEFAULT_URL_TEMPLATE,
        },
        "git": {
            "auto_commit": "ask",
            "auto_commit_message": "chore(skills): update {skill_name}",
        },
        "watch": {
            "check_on_invoke": True,
        },
        "invoke": {
            "host_tool": None,
        },
    }


def config_path(explicit: Path | None = None, cwd: Path | None = None) -> Path:
    """
    解析配置文件路径：默认固定在本技能目录下。

    输入：可选显式路径；cwd 仅用于 legacy 回退查找
    输出：skills-config.yaml 绝对路径
    """
    if explicit:
        return explicit.resolve()
    return skill_package_dir() / CONFIG_FILENAME


def registry_path(config: dict[str, Any] | None = None, cwd: Path | None = None) -> Path:
    """
    索引文件路径：与配置同目录（本技能目录），不随 skills_root 变化。

    输入：config（保留签名兼容）；cwd 未使用
    输出：skills-registry.yaml 绝对路径
    """
    return skill_package_dir() / REGISTRY_FILENAME


def legacy_config_path(cwd: Path | None = None) -> Path:
    """旧版 .agents/skills-config.yaml 路径。"""
    return (cwd or Path.cwd()).resolve() / LEGACY_CONFIG_REL


def load_config(path: Path | None = None, cwd: Path | None = None) -> dict[str, Any]:
    """
    加载 skills-config.yaml（技能目录优先；不存在则尝试迁移旧版 .agents/ 路径）。

    输入：可选配置路径
    输出：配置字典；不存在则返回默认结构（未初始化）
    """
    p = config_path(path, cwd)
    if p.exists() and yaml:
        data = yaml.safe_load(p.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data

    # 兼容：从旧路径读取一次并提示迁移
    if path is None and yaml:
        legacy = legacy_config_path(cwd)
        if legacy.exists():
            data = yaml.safe_load(legacy.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                print(
                    f"NOTE: found legacy config at {legacy}; "
                    f"will save to skill dir on next init/save: {p}",
                    file=sys.stderr,
                )
                return data

    return default_config(cwd)


def save_config(data: dict[str, Any], path: Path | None = None, cwd: Path | None = None) -> Path:
    """
    保存配置到本技能目录下的 skills-config.yaml。

    输入：配置字典
    输出：写入的文件路径
    """
    _require_yaml()
    p = config_path(path, cwd)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(
        yaml.dump(data, allow_unicode=True, default_flow_style=False, sort_keys=False),
        encoding="utf-8",
    )
    return p


def is_initialized(config: dict[str, Any]) -> bool:
    """是否已完成初始化（initialized_at 非空）。"""
    return bool(config.get("initialized_at"))


def skills_root_path(config: dict[str, Any]) -> Path:
    """
    从配置解析 skills 真身目录绝对路径。

    输入：配置字典
    输出：skills 根目录 Path
    """
    ws = config.get("workspace") or {}
    root = Path(ws.get("root", Path.cwd())).resolve()
    rel = ws.get("skills_root", DEFAULT_SKILLS_ROOT)
    return (root / rel).resolve()


# 常见宿主工具的 skills 目录（用于「当前运行工具」自动探测）
KNOWN_HOST_SKILLS_DIRS = [
    "~/.workbuddy/skills",
    "~/.codebuddy/skills",
    "~/.cursor/skills",
    "~/.claude/skills",
    "~/.agents/skills",
]


def host_skills_dir() -> Path:
    """
    推断「当前运行工具」的 skills 目录。

    优先通过本脚本被调用时的路径（保留软链路径，不解析真身）推导：
    - 经软链 ~/.workbuddy/skills/skills-manager-skills 进入 → 返回 ~/.workbuddy/skills
    - 直接运行真身 .agents/skills/skills-manager-skills → 返回 .agents/skills
    若调用路径恰好等于中心化根，则回退到已知宿主目录列表中与中心化根不同的第一个。
    """
    invoked = Path(sys.argv[0]) if sys.argv else Path(__file__)
    return Path(invoked).absolute().parent.parent


def detect_host_skills_dir(central: Path | None = None) -> Path:
    """
    探测当前运行工具的 skills 目录，保证与中心化根不同（避免漏扫宿主目录）。

    输入：中心化根（可选）
    输出：宿主 skills 目录 Path（可能等于 central，若实在找不到其他）
    """
    host = host_skills_dir()
    if central and host.resolve() == central.resolve():
        for cand in KNOWN_HOST_SKILLS_DIRS:
            p = Path(cand).expanduser()
            if p.exists() and p.resolve() != central.resolve():
                return p
    return host


def host_label(host_dir: Path) -> str:
    """为主机 skills 目录生成简短可读标签，如 workbuddy / agents / codebuddy。"""
    parent = host_dir.expanduser().resolve().parent.name.lstrip(".")
    return parent or host_dir.name


def collect_roots(config: dict[str, Any]) -> list[dict[str, Any]]:
    """
    收集所有需要扫描/管理的 skills 根目录（去重、跳过不存在）。

    顺序：
      1. workspace.skills_root        —— 中心化真身目录（标签 central）
      2. workspace.tool_skills_dir 或自动探测的宿主工具目录（标签如 workbuddy）
      3. workspace.extra_roots        —— 额外目录列表

    输出：[{label, path}, ...]
    """
    ws = config.get("workspace") or {}
    roots: list[dict[str, Any]] = []

    center = skills_root_path(config)
    roots.append({"label": "central", "path": center})

    tool_cfg = ws.get("tool_skills_dir")
    if tool_cfg:
        tool_path = Path(os.path.expanduser(str(tool_cfg))).resolve()
        tool_label = host_label(tool_path)
    else:
        tool_path = detect_host_skills_dir(center)
        tool_label = host_label(tool_path)
    roots.append({"label": tool_label, "path": tool_path})

    for i, r in enumerate(ws.get("extra_roots") or []):
        rp = Path(os.path.expanduser(str(r))).resolve()
        roots.append({"label": f"extra{i + 1}", "path": rp})

    seen: set[Path] = set()
    out: list[dict[str, Any]] = []
    for x in roots:
        if not x["path"].exists():
            continue
        rp = x["path"].resolve()
        if rp in seen:
            continue
        seen.add(rp)
        out.append(x)
    return out


def find_skill_dir(name: str, config: dict[str, Any] | None = None) -> Path | None:
    """
    跨全部扫描根查找名为 name 的 skill 目录（按真实路径）。

    优先返回中心化根（central）下的真身目录；否则返回首个命中的根。
    用于远程推送/拉取时，按名称定位真实目录，避免软链歧义。

    输入：skill 名称、配置（可选）
    输出：skill 绝对目录 Path，未找到返回 None
    """
    cfg = config or load_config()
    roots = collect_roots(cfg)
    central: Path | None = None
    fallback: Path | None = None
    for r in roots:
        cand = r["path"] / name
        if cand.is_dir() and (cand / "SKILL.md").is_file():
            if r["label"] == "central":
                central = cand
            elif fallback is None:
                fallback = cand
    return central or fallback


def remote_defaults_from_config(config: dict[str, Any]) -> dict[str, Any]:
    """将 config.remote 转为 scan/git 脚本使用的 remote_defaults 结构。"""
    remote = config.get("remote") or {}
    if not remote.get("enabled"):
        return {}
    return {
        "provider": remote.get("provider", "github"),
        "organization": remote.get("organization"),
        "visibility": remote.get("visibility", "private"),
        "push_policy": remote.get("push_policy", "ask"),
        "url_template": remote.get("url_template", DEFAULT_URL_TEMPLATE),
    }


def propose_config(cwd: Path | None = None) -> dict[str, Any]:
    """
    根据当前环境生成建议配置（供初始化 AskQuestion 前展示）。

    输入：工作目录
    输出：建议配置（未写入磁盘）
    """
    cwd = (cwd or Path.cwd()).resolve()
    cfg = default_config(cwd)
    suggested_root = cwd / DEFAULT_SKILLS_ROOT
    cfg["workspace"]["skills_root"] = DEFAULT_SKILLS_ROOT
    cfg["workspace"]["scope"] = "user" if str(cwd) == str(Path.home()) else "project"
    cfg["workspace"]["tool_skills_dir"] = None
    cfg["workspace"]["extra_roots"] = []
    cfg["_proposed"] = {
        "skills_root_abs": str(suggested_root),
        "skills_root_exists": suggested_root.exists(),
        "skill_count": _count_skills(suggested_root) if suggested_root.exists() else 0,
    }
    return cfg


def _count_skills(root: Path) -> int:
    if not root.is_dir():
        return 0
    return sum(1 for c in root.iterdir() if c.is_dir() and (c / "SKILL.md").is_file())


def git_dirty(skill_dir: Path) -> bool:
    """检测 skill 仓库是否有未提交变动。"""
    if not (skill_dir / ".git").is_dir():
        return _has_non_git_changes(skill_dir)
    proc = subprocess.run(
        ["git", "-C", str(skill_dir), "status", "--porcelain"],
        capture_output=True,
        text=True,
    )
    return bool(proc.stdout.strip())


def _has_non_git_changes(skill_dir: Path) -> bool:
    """无 Git 时通过 SKILL.md mtime 等无法可靠检测；标记为 unknown。"""
    return False


def check_all_skills(config: dict[str, Any]) -> list[dict[str, Any]]:
    """
    检查每个 skill 是否发生变动（覆盖全部扫描根，含宿主工具目录）。

    输入：配置
    输出：变动列表 [{name, path, dirty, root}]
    """
    changes: list[dict[str, Any]] = []
    seen_real: set[Path] = set()
    for root_info in collect_roots(config):
        root = root_info["path"]
        if not root.is_dir():
            continue
        for child in sorted(root.iterdir()):
            if not child.is_dir() or child.name.startswith(".") or not (child / "SKILL.md").exists():
                continue
            real = child.resolve()
            if real in seen_real:
                continue
            seen_real.add(real)
            dirty = git_dirty(real)
            if dirty:
                changes.append({"name": child.name, "path": str(child), "dirty": True, "root": root_info["label"]})
    return changes


def auto_commit_skill(skill_dir: Path, skill_name: str, message_template: str, dry_run: bool = False) -> bool:
    """
    对 skill 目录执行自动提交。

    输入：skill 目录、名称、提交信息模板
    输出：是否成功提交
    """
    if not git_dirty(skill_dir):
        return False
    if not (skill_dir / ".git").is_dir():
        return False
    msg = message_template.format(skill_name=skill_name)
    if dry_run:
        print(f"[dry-run] git commit in {skill_dir}: {msg}")
        return True
    subprocess.run(["git", "-C", str(skill_dir), "add", "-A"], check=True, capture_output=True)
    proc = subprocess.run(
        ["git", "-C", str(skill_dir), "commit", "-m", msg],
        capture_output=True,
        text=True,
    )
    return proc.returncode == 0


def apply_watch_and_commit(config: dict[str, Any], dry_run: bool = False) -> dict[str, Any]:
    """
    按配置执行变动检测与自动提交。

    输入：配置、是否预览
    输出：{checked, changed, committed}
    """
    watch = config.get("watch") or {}
    git_cfg = config.get("git") or {}
    result = {"checked": False, "changed": [], "committed": []}

    if not watch.get("check_on_invoke", True):
        return result

    result["checked"] = True
    changes = check_all_skills(config)
    result["changed"] = [c["name"] for c in changes]

    policy = git_cfg.get("auto_commit", "ask")
    if policy == "never" or not changes:
        return result

    template = git_cfg.get("auto_commit_message", "chore(skills): update {skill_name}")
    root = skills_root_path(config)

    if policy == "always":
        for name in result["changed"]:
            skill_dir = root / name
            if auto_commit_skill(skill_dir, name, template, dry_run=dry_run):
                result["committed"].append(name)
    # policy == "ask" 由 Agent 在会话中 AskQuestion 后调用 auto_commit_skill

    return result


def cmd_show(args: argparse.Namespace) -> int:
    """显示当前配置。"""
    cfg = load_config(args.config, Path(args.cwd))
    p = config_path(args.config, Path(args.cwd))
    print(f"Config: {p}")
    print(f"Initialized: {is_initialized(cfg)}")
    if args.json:
        print(json.dumps(cfg, indent=2, ensure_ascii=False))
        return 0
    for section in ("workspace", "remote", "git", "watch", "invoke"):
        block = cfg.get(section) or {}
        print(f"\n## {section}")
        for k, v in block.items():
            print(f"  {k}: {v}")
    print(f"\nSkills root (resolved): {skills_root_path(cfg)}")
    return 0


def cmd_propose(args: argparse.Namespace) -> int:
    """输出建议配置。"""
    cfg = propose_config(Path(args.cwd))
    if args.json:
        print(json.dumps(cfg, indent=2, ensure_ascii=False))
    else:
        prop = cfg.pop("_proposed", {})
        print("## Proposed skills-config")
        print(f"  workspace.root: {cfg['workspace']['root']}")
        print(f"  workspace.skills_root: {cfg['workspace']['skills_root']}")
        print(f"  workspace.scope: {cfg['workspace']['scope']}")
        print(f"  skills_root_abs: {prop.get('skills_root_abs')}")
        print(f"  existing_skills: {prop.get('skill_count', 0)}")
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    """
    保存初始化确认结果到 skills-config.yaml。

    输入：CLI 参数（对应 AskQuestion 确认项）
    """
    cwd = Path(args.cwd).resolve()
    cfg = load_config(args.config, cwd)

    ws = cfg.setdefault("workspace", {})
    ws["root"] = str(cwd)
    ws["scope"] = args.scope
    ws["skills_root"] = args.skills_root

    remote = cfg.setdefault("remote", {})
    remote["enabled"] = args.remote_enabled
    if args.remote_enabled:
        remote["provider"] = args.provider
        remote["organization"] = args.org
        remote["visibility"] = args.visibility
        remote["push_policy"] = args.push_policy
        remote["url_template"] = args.url_template or DEFAULT_URL_TEMPLATE
    else:
        remote["organization"] = None

    git_cfg = cfg.setdefault("git", {})
    git_cfg["auto_commit"] = args.auto_commit
    git_cfg["auto_commit_message"] = args.auto_commit_message

    watch = cfg.setdefault("watch", {})
    watch["check_on_invoke"] = args.check_on_invoke

    invoke = cfg.setdefault("invoke", {})
    host_tool = args.host_tool
    if not host_tool:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from detect_tools import infer_host_tool

        host_tool = infer_host_tool()
    invoke["host_tool"] = host_tool

    cfg["initialized_at"] = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    cfg["version"] = 1

    # 创建 skills 根目录
    root = skills_root_path(cfg)
    root.mkdir(parents=True, exist_ok=True)

    path = save_config(cfg, args.config, cwd)
    print(f"Config saved: {path}")
    print(f"Skills root: {root}")
    print(f"Remote enabled: {remote['enabled']}")
    if remote.get("organization"):
        print(f"Remote organization: {remote['organization']}")
    print(f"Auto commit: {git_cfg['auto_commit']}")
    print(f"Check on invoke: {watch['check_on_invoke']}")
    if invoke.get("host_tool"):
        print(f"Host tool: {invoke['host_tool']}")
    return 0


def cmd_get(args: argparse.Namespace) -> int:
    """读取单个配置项（供脚本调用）。"""
    cfg = load_config(args.config, Path(args.cwd))
    keys = args.key.split(".")
    val: Any = cfg
    for k in keys:
        if isinstance(val, dict):
            val = val.get(k)
        else:
            val = None
            break
    if val is None:
        sys.exit(1)
    print(val if not isinstance(val, (dict, list)) else json.dumps(val, ensure_ascii=False))
    return 0


def cmd_check_changes(args: argparse.Namespace) -> int:
    """检查所有 skill 变动。"""
    cfg = load_config(args.config, Path(args.cwd))
    changes = check_all_skills(cfg)
    if args.json:
        print(json.dumps(changes, indent=2, ensure_ascii=False))
    else:
        if not changes:
            print("No local changes detected.")
        for c in changes:
            print(f"  CHANGED: {c['name']} ({c['path']})")
        print(f"\nTotal changed: {len(changes)}")
    return 0


def cmd_auto_commit(args: argparse.Namespace) -> int:
    """按配置自动提交有变动的 skills。"""
    cfg = load_config(args.config, Path(args.cwd))
    policy = (cfg.get("git") or {}).get("auto_commit", "ask")
    if policy == "never":
        print("auto_commit policy is never; skip")
        return 0
    if policy == "ask" and not args.force:
        print("auto_commit policy is ask; use --force after user confirmation")
        return 1

    template = (cfg.get("git") or {}).get("auto_commit_message", "chore(skills): update {skill_name}")
    root = skills_root_path(cfg)
    committed: list[str] = []

    targets = [args.skill] if args.skill else [c["name"] for c in check_all_skills(cfg)]
    for name in targets:
        skill_dir = root / name
        if skill_dir.is_dir() and auto_commit_skill(skill_dir, name, template, dry_run=args.dry_run):
            committed.append(name)
            print(f"  committed: {name}")

    print(f"Committed {len(committed)} skill(s)")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Skills manager configuration")
    parser.add_argument("--config", type=Path, help="Path to skills-config.yaml")
    parser.add_argument("--cwd", default=".", help="Workspace root")

    sub = parser.add_subparsers(dest="command", required=True)

    p_show = sub.add_parser("show", help="Show current config")
    p_show.add_argument("--json", action="store_true")
    p_show.set_defaults(func=cmd_show)

    p_propose = sub.add_parser("propose", help="Propose default config for init")
    p_propose.add_argument("--json", action="store_true")
    p_propose.set_defaults(func=cmd_propose)

    p_init = sub.add_parser("init", help="Save init confirmation to config")
    p_init.add_argument("--skills-root", default=DEFAULT_SKILLS_ROOT, help="Local skills center dir")
    p_init.add_argument("--scope", default="project", choices=["project", "user"])
    p_init.add_argument("--remote-enabled", action="store_true", help="Enable remote git org")
    p_init.add_argument("--org", help="Default remote organization")
    p_init.add_argument("--provider", default="github", choices=["github", "gitlab", "custom"])
    p_init.add_argument("--visibility", default="private", choices=["private", "public"])
    p_init.add_argument("--push-policy", default="ask", choices=["ask", "always", "never"])
    p_init.add_argument("--url-template", help="Remote URL template")
    p_init.add_argument(
        "--auto-commit",
        default="ask",
        choices=["ask", "always", "never"],
        help="Auto git commit after skill updates",
    )
    p_init.add_argument(
        "--auto-commit-message",
        default="chore(skills): update {skill_name}",
    )
    p_init.add_argument(
        "--check-on-invoke",
        type=lambda x: x.lower() == "true",
        default=True,
        help="Check each skill for changes on every invoke (true/false)",
    )
    p_init.add_argument("--host-tool", help="Current host tool (cursor, claude-code, …); auto-detect if omitted")
    p_init.set_defaults(func=cmd_init)

    p_get = sub.add_parser("get", help="Get config value by dot key")
    p_get.add_argument("key", help="e.g. workspace.skills_root")
    p_get.set_defaults(func=cmd_get)

    p_check = sub.add_parser("check-changes", help="Check all skills for local changes")
    p_check.add_argument("--json", action="store_true")
    p_check.set_defaults(func=cmd_check_changes)

    p_commit = sub.add_parser("auto-commit", help="Auto commit changed skills")
    p_commit.add_argument("--skill", help="Only this skill")
    p_commit.add_argument("--force", action="store_true", help="Bypass ask policy")
    p_commit.add_argument("--dry-run", action="store_true")
    p_commit.set_defaults(func=cmd_auto_commit)

    args = parser.parse_args()
    sys.exit(args.func(args))


if __name__ == "__main__":
    main()
