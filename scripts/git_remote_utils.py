#!/usr/bin/env python3
"""
Git 远程仓库工具函数：检测 remote URL、推送状态、推导默认远程地址。

供 scan_skills.py、remote_config.py 共用。
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any


DEFAULT_URL_TEMPLATE = "https://github.com/{organization}/{skill_name}.git"


def run_git(skill_dir: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """在 skill 目录执行 git 命令。"""
    return subprocess.run(
        ["git", "-C", str(skill_dir), *args],
        capture_output=True,
        text=True,
    )


def has_git(skill_dir: Path) -> bool:
    """判断目录是否为 Git 仓库。"""
    return (skill_dir / ".git").is_dir()


def get_remote_url(skill_dir: Path, remote_name: str = "origin") -> str | None:
    """
    获取 skill 仓库配置的远程 URL。

    输入：skill 目录、remote 名称
    输出：远程 URL；未配置返回 None
    """
    if not has_git(skill_dir):
        return None
    proc = run_git(skill_dir, "remote", "get-url", remote_name)
    if proc.returncode != 0:
        return None
    return proc.stdout.strip() or None


def get_push_status(skill_dir: Path, remote_name: str = "origin") -> str:
    """
    检测本地相对远程的推送状态。

    输入：skill 目录
    输出：no_git | no_remote | no_upstream | synced | ahead | behind | diverged
    """
    if not has_git(skill_dir):
        return "no_git"
    if not get_remote_url(skill_dir, remote_name):
        return "no_remote"

    # 检查 upstream 是否配置
    proc = run_git(skill_dir, "rev-parse", "--abbrev-ref", "@{u}")
    if proc.returncode != 0:
        return "no_upstream"

    ahead_proc = run_git(skill_dir, "rev-list", "--count", f"@{remote_name}..HEAD")
    behind_proc = run_git(skill_dir, "rev-list", "--count", f"HEAD..@{remote_name}")
    if ahead_proc.returncode != 0 or behind_proc.returncode != 0:
        return "no_upstream"

    ahead = int(ahead_proc.stdout.strip() or "0")
    behind = int(behind_proc.stdout.strip() or "0")

    if ahead > 0 and behind > 0:
        return "diverged"
    if ahead > 0:
        return "ahead"
    if behind > 0:
        return "behind"
    return "synced"


def needs_push(skill_dir: Path, remote_name: str = "origin") -> bool:
    """
    判断 skill 是否有待推送提交。

    输入：skill 目录
    输出：True 表示本地领先远程，需要 push
    """
    return get_push_status(skill_dir, remote_name) in ("ahead", "diverged")


def suggest_remote_url(
    skill_name: str,
    organization: str,
    template: str = DEFAULT_URL_TEMPLATE,
) -> str:
    """
    根据默认 Organization 推导 skill 远程仓库 URL。

    输入：skill 名、组织名、URL 模板
    输出：建议的 remote URL
    """
    return template.format(organization=organization, skill_name=skill_name)


def build_git_meta(
    skill_dir: Path,
    skill_name: str,
    remote_defaults: dict[str, Any] | None = None,
    existing_git: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    构建索引中单个 skill 的 git 元数据块。

    输入：skill 目录、名称、remote_defaults、已有索引 git 块（用于保留 push_remote 偏好）
    输出：git 元数据字典
    """
    remote_defaults = remote_defaults or {}
    existing_git = existing_git or {}
    org = remote_defaults.get("organization")

    meta: dict[str, Any] = {
        "managed": has_git(skill_dir),
        "remote_url": None,
        "remote_name": "origin",
        "push_remote": existing_git.get("push_remote", False),
        "push_status": "no_git",
        "suggested_remote_url": None,
    }

    if not meta["managed"]:
        if org:
            meta["suggested_remote_url"] = suggest_remote_url(
                skill_name,
                org,
                remote_defaults.get("url_template", DEFAULT_URL_TEMPLATE),
            )
            # 无 Git 时沿用策略：always 则标记待推送配置
            if remote_defaults.get("push_policy") == "always":
                meta["push_remote"] = True
        return meta

    remote_url = get_remote_url(skill_dir)
    push_status = get_push_status(skill_dir)
    meta["remote_url"] = remote_url
    meta["push_status"] = push_status

    if remote_url is None and org:
        meta["suggested_remote_url"] = suggest_remote_url(
            skill_name,
            org,
            remote_defaults.get("url_template", DEFAULT_URL_TEMPLATE),
        )

    # 推导 push_remote：已有手动设置则保留；否则按状态与策略
    if "push_remote" not in existing_git or existing_git.get("push_remote") is None:
        policy = remote_defaults.get("push_policy", "ask")
        if push_status in ("ahead", "diverged"):
            meta["push_remote"] = policy != "never"
        elif push_status == "no_remote" and org and policy == "always":
            meta["push_remote"] = True
        else:
            meta["push_remote"] = False
    else:
        meta["push_remote"] = bool(existing_git["push_remote"])

    # 若标记 push_remote 且状态为 ahead/diverged，确认需要推送
    if meta["push_remote"] and push_status in ("ahead", "diverged"):
        meta["push_remote"] = True
    elif push_status == "synced":
        meta["push_remote"] = False

    return meta


def setup_remote(skill_dir: Path, remote_url: str, remote_name: str = "origin") -> None:
    """
    为 skill 仓库添加或更新 remote。

    输入：skill 目录、远程 URL
    """
    if not has_git(skill_dir):
        raise RuntimeError(f"Not a git repo: {skill_dir}")
    existing = get_remote_url(skill_dir, remote_name)
    if existing:
        run_git(skill_dir, "remote", "set-url", remote_name, remote_url)
    else:
        run_git(skill_dir, "remote", "add", remote_name, remote_url)


def push_skill(skill_dir: Path, remote_name: str = "origin", branch: str | None = None) -> None:
    """
    推送 skill 仓库到远程。

    输入：skill 目录；可选分支（默认当前分支）
    """
    if branch is None:
        branch_proc = run_git(skill_dir, "branch", "--show-current")
        branch = branch_proc.stdout.strip() or "main"
    proc = run_git(skill_dir, "push", "-u", remote_name, branch)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or proc.stdout.strip() or "git push failed")
