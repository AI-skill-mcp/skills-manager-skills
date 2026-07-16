#!/usr/bin/env python3
"""
检测当前环境中各 AI 工具的 skills 存储目录，区分实体目录与软链接。

输入：--scope project|user|all
输出：JSON 或人类可读列表，标注是否已指向 .agents/skills/ 真身
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

# 工具名 -> 相对路径列表（项目级 / 用户级）
TOOL_PATHS: dict[str, dict[str, list[str]]] = {
    "cursor": {
        "project": [".cursor/skills"],
        "user": ["~/.cursor/skills"],
    },
    "claude-code": {
        "project": [".claude/skills"],
        "user": ["~/.claude/skills"],
    },
    "codex": {
        "project": [".agents/skills", ".codex/skills"],
        "user": ["~/.agents/skills", "~/.codex/skills"],
    },
    "codebuddy": {
        "project": [".codebuddy/skills"],
        "user": ["~/.codebuddy/skills", "~/.workbuddy/skills"],
    },
    "openclaw": {
        "project": [".agents/skills", "skills", "workspace/skills", "workspace/.agents/skills"],
        "user": ["~/.openclaw/skills", "~/.agents/skills"],
    },
    "opencode": {
        "project": [".agents/skills"],
        "user": ["~/.agents/skills", "~/.claude/skills"],
    },
}


def infer_host_tool() -> str | None:
    """
    推断当前 invoke 宿主工具。

    优先级：SKILLS_MANAGER_HOST_TOOL 环境变量 > 各工具特征环境变量 > None
    输出：TOOL_PATHS 中的工具名；无法推断返回 None
    """
    explicit = os.environ.get("SKILLS_MANAGER_HOST_TOOL", "").strip().lower()
    if explicit and explicit in TOOL_PATHS:
        return explicit

    env = os.environ
    checks: list[tuple[str, list[str]]] = [
        ("cursor", ["CURSOR_TRACE_ID", "CURSOR_SESSION_ID", "CURSOR_AGENT", "CURSOR_CHANNEL"]),
        ("claude-code", ["CLAUDE_CODE", "CLAUDE_SESSION", "ANTHROPIC_API_KEY"]),
        ("codex", ["CODEX_HOME", "OPENAI_CODEX"]),
        ("openclaw", ["OPENCLAW_HOME", "OPENCLAW_WORKSPACE"]),
        ("codebuddy", ["CODEBUDDY_HOME", "WORKBUDDY_HOME"]),
        ("opencode", ["OPENCODE_HOME"]),
    ]
    for tool, keys in checks:
        if any(env.get(k) for k in keys):
            return tool
    if "cursor" in env.get("TERM_PROGRAM", "").lower():
        return "cursor"
    return None


def expand_path(p: str, cwd: Path) -> Path:
    """展开 ~ 与环境变量，项目级路径相对 cwd。"""
    if p.startswith("~/"):
        return Path(os.path.expanduser(p))
    return (cwd / p).resolve()


def is_symlink_to_agents(link: Path, agents_roots: set[Path]) -> bool:
    """判断软链是否指向 .agents/skills 下某 skill。"""
    if not link.is_symlink():
        return False
    target = link.resolve()
    for root in agents_roots:
        try:
            target.relative_to(root)
            return True
        except ValueError:
            continue
    return ".agents/skills" in str(target)


def list_skills_in_dir(skills_dir: Path, agents_roots: set[Path]) -> list[dict[str, Any]]:
    """
    列举 skills 目录下的 skill 条目。

    输入：skills 目录、已知真身根集合
    输出：skill 信息列表
    """
    results: list[dict[str, Any]] = []
    if not skills_dir.exists():
        return results
    for child in sorted(skills_dir.iterdir()):
        if child.name.startswith("."):
            continue
        entry: dict[str, Any] = {"name": child.name, "path": str(child)}
        if child.is_symlink():
            entry["type"] = "symlink"
            entry["target"] = str(child.resolve())
            entry["unified"] = is_symlink_to_agents(child, agents_roots)
        elif child.is_dir() and (child / "SKILL.md").exists():
            entry["type"] = "directory"
            entry["unified"] = any(
                child.resolve() == (root / child.name).resolve() for root in agents_roots
            )
        elif child.is_dir():
            entry["type"] = "directory"
            entry["unified"] = False
        else:
            continue
        results.append(entry)
    return results


def detect(
    scope: str,
    cwd: Path | None = None,
    tools: list[str] | None = None,
    host_tool: str | None = None,
) -> dict[str, Any]:
    """
    检测指定 scope 下各工具的 skills 配置。

    输入：scope、工作目录、工具过滤列表、宿主工具（host-only 时仅检测该工具）
    输出：结构化检测结果
    """
    cwd = cwd or Path.cwd()
    scopes = ["project", "user"] if scope == "all" else [scope]

    tool_filter: set[str] | None = None
    if tools:
        tool_filter = {t.strip().lower() for t in tools if t.strip()}
    elif host_tool:
        tool_filter = {host_tool.lower()}

    agents_roots: set[Path] = set()
    for s in scopes:
        for tname, paths in TOOL_PATHS.items():
            if tool_filter and tname not in tool_filter:
                continue
            for rel in paths.get(s, []):
                p = expand_path(rel, cwd)
                if p.name == "skills" and p.parent.name == ".agents":
                    agents_roots.add(p.resolve())

    report: dict[str, Any] = {
        "scope": scope,
        "cwd": str(cwd),
        "host_tool": host_tool,
        "tools_filter": sorted(tool_filter) if tool_filter else None,
        "tools": [],
    }

    for tool, path_map in TOOL_PATHS.items():
        if tool_filter and tool not in tool_filter:
            continue
        for sc in scopes:
            for rel in path_map.get(sc, []):
                skills_dir = expand_path(rel, cwd)
                if not skills_dir.exists():
                    continue
                skills = list_skills_in_dir(skills_dir, agents_roots)
                non_unified = [s for s in skills if not s.get("unified")]
                report["tools"].append(
                    {
                        "tool": tool,
                        "scope": sc,
                        "skills_dir": str(skills_dir),
                        "exists": True,
                        "skills": skills,
                        "non_unified_count": len(non_unified),
                        "non_unified": non_unified,
                    }
                )
    return report


def print_human(report: dict[str, Any]) -> None:
    """人类可读输出。"""
    filt = report.get("tools_filter")
    host = report.get("host_tool")
    extra = ""
    if host:
        extra = f", host_tool={host}"
    elif filt:
        extra = f", tools={','.join(filt)}"
    print(f"Skills detection (scope={report['scope']}, cwd={report['cwd']}{extra})\n")
    for tool_info in report["tools"]:
        print(f"## {tool_info['tool']} ({tool_info['scope']})")
        print(f"   Path: {tool_info['skills_dir']}")
        print(f"   Skills: {len(tool_info['skills'])}, non-unified: {tool_info['non_unified_count']}")
        for s in tool_info["skills"]:
            flag = "✓ unified" if s.get("unified") else "✗ entity/separate"
            print(f"   - {s['name']} [{s['type']}] {flag}")
        print()


def main() -> None:
    parser = argparse.ArgumentParser(description="Detect tool-specific skills directories")
    parser.add_argument("--scope", choices=["project", "user", "all"], default="project")
    parser.add_argument(
        "--tool",
        action="append",
        dest="tools",
        help="Only this tool (repeatable). e.g. --tool cursor",
    )
    parser.add_argument(
        "--host-only",
        action="store_true",
        help="Only detect current host tool (infer from env, or skills-config invoke.host_tool)",
    )
    parser.add_argument("--host-tool", help="Override host tool name (e.g. cursor)")
    parser.add_argument("--json", action="store_true", help="Output JSON")
    parser.add_argument("--cwd", default=".", help="Working directory for project paths")
    args = parser.parse_args()

    host_tool: str | None = None
    tools: list[str] | None = args.tools

    if args.host_tool:
        host_tool = args.host_tool.lower()
        tools = None
    elif args.host_only:
        host_tool = infer_host_tool()
        if not host_tool:
            # 尝试从 skills-config 读取
            sys_path = Path(__file__).resolve().parent
            try:
                import sys

                sys.path.insert(0, str(sys_path))
                from skills_config import load_config

                cfg = load_config(cwd=Path(args.cwd))
                host_tool = (cfg.get("invoke") or {}).get("host_tool")
            except Exception:
                host_tool = None
        if not host_tool:
            print(
                "ERROR: cannot infer host tool; use --host-tool cursor or --tool cursor",
                file=__import__("sys").stderr,
            )
            raise SystemExit(2)
        tools = None

    report = detect(
        args.scope,
        Path(args.cwd).resolve(),
        tools=tools,
        host_tool=host_tool,
    )
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print_human(report)


if __name__ == "__main__":
    main()
