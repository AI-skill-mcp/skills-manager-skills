#!/usr/bin/env python3
"""
检索远程 Organization 下的 skill 仓库，并与本地中心目录对比；支持选择性 clone 到本地。

依赖：GitHub CLI（gh）已登录，或 GITHUB_TOKEN 环境变量。

用法：
  python scripts/remote_skills.py list --org my-org
  python scripts/remote_skills.py list --org my-org --compare-local
  python scripts/remote_skills.py pull --org my-org --skills foo,bar
  python scripts/remote_skills.py pull --org my-org --all-remote-only
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent))

from skills_config import load_config, skills_root_path, is_initialized


def _github_token() -> str | None:
    """从 gh auth 或环境变量获取 GitHub token。"""
    import os

    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        return token
    proc = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True)
    if proc.returncode == 0 and proc.stdout.strip():
        return proc.stdout.strip()
    return None


def _gh_json(args: list[str]) -> Any:
    """调用 gh 并解析 JSON 输出。"""
    proc = subprocess.run(["gh", *args], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or proc.stdout.strip() or "gh command failed")
    return json.loads(proc.stdout)


def list_org_repos(org: str, limit: int = 200) -> list[dict[str, Any]]:
    """
    列出 Organization 下所有仓库。

    输入：组织名、数量上限
    输出：仓库信息列表 [{name, url, description, updatedAt, isPrivate}]
    """
    return _gh_json(
        [
            "repo",
            "list",
            org,
            f"--limit={limit}",
            "--json",
            "name,url,description,updatedAt,isPrivate,defaultBranchRef",
        ]
    )


def repo_has_skill_md(org: str, repo: str, token: str | None) -> bool:
    """
    检测远程仓库根目录是否存在 SKILL.md。

    输入：组织、仓库名、可选 token
    输出：是否为 skill 仓库
    """
    url = f"https://api.github.com/repos/{org}/{repo}/contents/SKILL.md"
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "skills-manager"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = Request(url, headers=headers)
    try:
        with urlopen(req, timeout=15) as resp:
            return resp.status == 200
    except HTTPError as e:
        if e.code == 404:
            return False
        raise


def discover_remote_skills(org: str, check_skill_md: bool = True) -> list[dict[str, Any]]:
    """
    发现 Organization 下的 skill 仓库。

    输入：组织名、是否校验 SKILL.md
    输出：[{name, url, description, updated_at, is_private, has_skill_md}]
    """
    token = _github_token() if check_skill_md else None
    repos = list_org_repos(org)
    skills: list[dict[str, Any]] = []

    for repo in repos:
        name = repo.get("name", "")
        if not name:
            continue
        has_md = True
        if check_skill_md:
            try:
                has_md = repo_has_skill_md(org, name, token)
            except Exception as exc:
                print(f"  WARN: cannot check SKILL.md for {name}: {exc}", file=sys.stderr)
                has_md = False
        if not check_skill_md or has_md:
            skills.append(
                {
                    "name": name,
                    "url": repo.get("url") or f"https://github.com/{org}/{name}",
                    "clone_url": f"https://github.com/{org}/{name}.git",
                    "description": (repo.get("description") or "")[:200],
                    "updated_at": repo.get("updatedAt", "")[:10],
                    "is_private": repo.get("isPrivate", False),
                    "has_skill_md": has_md,
                }
            )
    return skills


def list_local_skill_names(root: Path) -> set[str]:
    """列出本地中心目录已有 skill 名称。"""
    names: set[str] = set()
    if not root.is_dir():
        return names
    for child in root.iterdir():
        if child.is_dir() and not child.name.startswith(".") and (child / "SKILL.md").is_file():
            names.add(child.name)
    return names


def compare_remote_local(
    remote: list[dict[str, Any]], local_names: set[str]
) -> dict[str, list[dict[str, Any]]]:
    """
    对比远程与本地 skill 清单。

    输出：remote_only / local_only / both
    """
    remote_names = {s["name"] for s in remote}
    remote_only = [s for s in remote if s["name"] not in local_names]
    both = [s for s in remote if s["name"] in local_names]
    local_only = sorted(local_names - remote_names)
    return {"remote_only": remote_only, "both": both, "local_only": local_only}


def clone_skill(clone_url: str, dest: Path, dry_run: bool = False) -> bool:
    """
    克隆 skill 仓库到本地中心目录。

    输入：clone URL、目标目录
    输出：是否成功
    """
    if dest.exists():
        print(f"  skip (exists): {dest.name}")
        return False
    if dry_run:
        print(f"  [dry-run] git clone {clone_url} {dest}")
        return True
    dest.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        ["git", "clone", "--depth", "1", clone_url, str(dest)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        print(f"  ERROR clone {dest.name}: {proc.stderr.strip()}", file=sys.stderr)
        return False
    print(f"  cloned: {dest.name}")
    return True


def cmd_list(args: argparse.Namespace) -> int:
    """列出远程 Organization 下的 skills。"""
    org = args.org
    if not org:
        cfg = load_config()
        org = (cfg.get("remote") or {}).get("organization")
    if not org:
        print("ERROR: provide --org or configure remote.organization", file=sys.stderr)
        return 1

    try:
        remote = discover_remote_skills(org, check_skill_md=not args.no_skill_check)
    except RuntimeError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        print("Hint: install gh and run `gh auth login`", file=sys.stderr)
        return 2

    local_root = Path(args.skills_root).resolve() if args.skills_root else None
    if local_root is None and is_initialized(load_config()):
        local_root = skills_root_path(load_config())
    local_names = list_local_skill_names(local_root) if local_root and args.compare_local else set()

    if args.compare_local and local_root:
        cmp = compare_remote_local(remote, local_names)
        result = {
            "organization": org,
            "skills_root": str(local_root),
            "remote_skills": remote,
            "comparison": cmp,
        }
    else:
        result = {"organization": org, "remote_skills": remote}

    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0

    print(f"## Remote skills in {org} ({len(remote)})\n")
    for s in remote:
        flag = ""
        if args.compare_local:
            if s["name"] in local_names:
                flag = " [local ✓]"
            else:
                flag = " [remote only]"
        priv = "private" if s.get("is_private") else "public"
        print(f"  - {s['name']} ({priv}, updated {s.get('updated_at', '?')}){flag}")
        if s.get("description"):
            print(f"      {s['description'][:80]}")

    if args.compare_local and local_root:
        cmp = compare_remote_local(remote, local_names)
        print(f"\n## Comparison (local: {local_root})")
        print(f"  Remote only: {len(cmp['remote_only'])}")
        print(f"  Both:          {len(cmp['both'])}")
        print(f"  Local only:    {len(cmp['local_only'])}")
        if cmp["local_only"]:
            print(f"    {', '.join(cmp['local_only'])}")
    return 0


def cmd_pull(args: argparse.Namespace) -> int:
    """将远程 skill 克隆到本地中心目录。"""
    org = args.org
    cfg = load_config()
    if not org:
        org = (cfg.get("remote") or {}).get("organization")
    if not org:
        print("ERROR: provide --org", file=sys.stderr)
        return 1

    if args.skills_root:
        root = Path(args.skills_root).resolve()
    elif is_initialized(cfg):
        root = skills_root_path(cfg)
    else:
        print("ERROR: provide --skills-root or run skills_config.py init first", file=sys.stderr)
        return 1

    root.mkdir(parents=True, exist_ok=True)

    if args.all_remote_only:
        remote = discover_remote_skills(org)
        local_names = list_local_skill_names(root)
        targets = [s for s in remote if s["name"] not in local_names]
    elif args.skills:
        names = [n.strip() for n in args.skills.split(",") if n.strip()]
        targets = [
            {"name": n, "clone_url": f"https://github.com/{org}/{n}.git"} for n in names
        ]
    else:
        print("ERROR: provide --skills or --all-remote-only", file=sys.stderr)
        return 1

    cloned = 0
    for s in targets:
        dest = root / s["name"]
        if clone_skill(s["clone_url"], dest, dry_run=args.dry_run):
            cloned += 1

    print(f"\nPulled {cloned} skill(s) to {root}")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="List and pull remote org skills")
    sub = parser.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("list", help="List skill repos in GitHub organization")
    p_list.add_argument("--org", help="GitHub organization")
    p_list.add_argument("--compare-local", action="store_true", help="Compare with local skills root")
    p_list.add_argument("--skills-root", help="Local skills center (default from config)")
    p_list.add_argument("--no-skill-check", action="store_true", help="List all repos, skip SKILL.md check")
    p_list.add_argument("--json", action="store_true")
    p_list.set_defaults(func=cmd_list)

    p_pull = sub.add_parser("pull", help="Clone remote skills to local center")
    p_pull.add_argument("--org", help="GitHub organization")
    p_pull.add_argument("--skills", help="Comma-separated skill repo names")
    p_pull.add_argument("--all-remote-only", action="store_true", help="Clone all remote-only skills")
    p_pull.add_argument("--skills-root", help="Local skills center")
    p_pull.add_argument("--dry-run", action="store_true")
    p_pull.set_defaults(func=cmd_pull)

    args = parser.parse_args()
    sys.exit(args.func(args))


if __name__ == "__main__":
    main()
