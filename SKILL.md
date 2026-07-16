---
name: skills-manager
description: >-
  跨工具 Skills 中心化管理：安装 skill、skill 变更后远程推送、变动检测与自动提交；
  当用户说「安装 skill」「添加 skill」「推送 skills」「更新 skill 远程」时优先使用；
  当用户说「管理skills」「统一管理skills」或首次安装需初始化时，按需读取 workflows/ 下低频流程。
  默认仅管理当前宿主工具；明确「管理全部应用的skills」时才跨工具。
---

# Skills 中心化管理 (Skills Manager)

真身目录（默认 `.agents/skills/`）+ 软链接；禁止 copy 实体副本。

## 路由（先判定再读文档）

| 场景 | 动作 |
| :--- | :--- |
| 「安装 / 添加 skill」 | 下方 [安装 Skill](#安装-skill)（单独安装则跳过中心化） |
| 「推送 skills」/ skill 已更新需同步远程 | 下方 [远程推送](#远程推送) |
| `watch.check_on_invoke: true` 或检测到本地变动 | 下方 [变动检测与自动提交](#变动检测与自动提交) |
| 未初始化 / 首次安装本 skill | **按需读取** [workflows/init.md](workflows/init.md) |
| 「管理skills」「统一管理skills」 | **按需读取** [workflows/unify.md](workflows/unify.md)（默认仅当前工具） |
| 「管理全部应用的skills」「所有工具」 | **按需读取** [workflows/unify.md](workflows/unify.md)（`--scope all`） |

> 初始化与统一管理为**低频路径**，不要在安装/推送流程中预先加载。

## 目录速查

| 路径 | 职责 |
| :--- | :--- |
| **本技能目录** `/skills-config.yaml` | 配置（中心目录、远程 org、自动提交等）— **固定在本 skill 包内** |
| **本技能目录** `/skills-registry.yaml` | 技能索引与推送状态 — **同上，不随中心目录迁移** |
| `workspace.skills_root` | 用户配置的本地真身中心（默认 `.agents/skills/`，可改） |
| `workspace.tool_skills_dir` | **当前运行工具**的 skills 目录（如 `~/.workbuddy/skills`），留空自动探测 |
| `workspace.extra_roots` | 额外要扫描的 skills 根目录列表 |

> 配置/索引保存在本技能目录，避免用户更换 `skills_root` 后找不到配置。

## 多根扫描（中心化 + 宿主工具 + 额外）

本技能**默认同时扫描多个 skills 根目录**，不再只扫中心化目录：

1. `workspace.skills_root` —— 中心化真身目录（标签 `central`）
2. `workspace.tool_skills_dir` 或自动探测的宿主工具目录（标签如 `workbuddy`）—— 解决「扫不到 WorkBuddy 自带 skills」的问题
3. `workspace.extra_roots` —— 额外根列表（标签 `extra1`、`extra2`…）

去重规则：按**真实路径（realpath）**合并。若同一 skill 在多个根出现（如 WorkBuddy 以软链指向中心化真身），只计一条，并在索引里记录所有 `contexts`（例如 `learn-new-knowledge` 显示为 `[central,workbuddy]`）。

```bash
python scripts/scan_skills.py                 # 扫描全部根，输出概览
python scripts/scan_skills.py --write-registry  # 写 skills-registry.yaml（含 contexts/locations）
python scripts/skills_config.py check-changes   # 跨全部根检测本地变动（同按 realpath 去重）
```

未初始化时先读 [workflows/init.md](workflows/init.md)。Schema 见 [reference.md](reference.md)。

---

## 安装 Skill

已登记中心化管理的工具/项目：**默认走中心化**（除非用户明确「单独安装」「个性化安装」）。

```
1. 在中心目录查找该 skill
   ├─ 有 → 软链到当前宿主工具目录
   └─ 无 → 下载/创建到中心目录 → Git init → 绑定 remote（若已配置 org）
         → 更新索引 → 软链到当前宿主工具
```

### 安装来源

| 来源 | 方式 |
| :--- | :--- |
| 中心目录已有 | `migrate_skill.py --link-only` |
| 社区/远程 | `npx skills add <owner/repo>`（**禁止 `--copy`**） |
| 用户本地路径 | 移入中心目录后软链 |
| 手动创建 | 在中心目录创建并 `init_skill_git.py` |

### 软链（默认仅当前宿主）

```bash
# 例：Cursor；真身路径取自 skills-config.yaml → workspace.skills_root
python scripts/migrate_skill.py --link-only \
  --canonical <skills_root>/<skill-name> \
  --link-back .cursor/skills/<skill-name>
```

仅当用户要求「全部应用」时，再对其余工具重复 `--link-back`。

### 安装后远程

若 `remote.enabled` 且已配置 `organization`：

```bash
python scripts/init_skill_git.py --setup-remote --only <skill-name>
# 按需创建远程仓并推送（见下方远程推送）
python scripts/scan_skills.py --write-registry
```

确认：真身路径、已软链工具、远程 URL、待推送状态。

---

## 变动检测与自动提交

若 `watch.check_on_invoke: true`：

```bash
python scripts/skills_config.py check-changes
python scripts/scan_skills.py --update-registry
```

| `git.auto_commit` | 行为 |
| :--- | :--- |
| `always` | 自动提交有变动的 skill |
| `ask` | 展示列表，AskQuestion 后提交 |
| `never` | 仅报告，不提交 |

```bash
python scripts/skills_config.py auto-commit --force   # 用户确认后
python scripts/scan_skills.py --write-registry
```

---

## 远程推送

skill 本地 commit 后，或索引中 `git.push_remote: true` 时执行。

```bash
python scripts/remote_config.py push-status
python scripts/remote_config.py suggest-url --skill <skill-name>   # 无 remote 时
python scripts/remote_config.py setup-remote --skill <skill-name>
# 可选：gh repo create <org>/<skill-name> --private --source <skills_root>/<skill-name> --push
python scripts/remote_config.py push --skill <skill-name>
python scripts/scan_skills.py --write-registry
```

| `remote.push_policy` | 行为 |
| :--- | :--- |
| `ask` | 待推送时 AskQuestion |
| `always` | 更新后标记并提示推送 |
| `never` | 仅本地 Git |

```bash
python scripts/remote_config.py set-push-remote --skill <name> --push-remote true
```

---

## 高频自检

- [ ] 中心目录下每个 skill 至多一份实体
- [ ] 工具目录为软链指向真身
- [ ] 索引已更新（含 `git.remote_url` / `push_remote`）
- [ ] 未使用 `--copy`

## 按需资源

| 文档 | 何时读取 |
| :--- | :--- |
| [workflows/init.md](workflows/init.md) | 首次初始化（含远程 org skills 检索与本地化） |
| [workflows/unify.md](workflows/unify.md) | 统一管理 / 迁移 |
| [reference.md](reference.md) | 路径表、配置 Schema |
| [examples.md](examples.md) | 操作示例 |
