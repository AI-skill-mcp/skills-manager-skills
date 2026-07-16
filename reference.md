# Skills 中心化管理 — 参考手册

## 一、各工具 Skills 路径

> 路径会随版本微调；检测脚本 `detect_tools.py` 以「目录存在 + 含 SKILL.md 子目录」为准。

### 用户级（全局）

| 工具 | 默认路径 | 备注 |
| :--- | :--- | :--- |
| Cursor | `~/.cursor/skills/` | 部分版本也认 `~/.cursor/skills-cursor/`（内置，**勿迁移**） |
| Claude Code | `~/.claude/skills/` | |
| Codex | `~/.codex/skills/` 或 `~/.agents/skills/` | Codex 已认 `.agents/skills/` |
| 跨工具约定 | `~/.agents/skills/` | **推荐真身** |
| WorkBuddy / CodeBuddy | `~/.workbuddy/skills/` 或 `~/.codebuddy/skills/` | |
| OpenClaw | `~/.openclaw/skills/` | 亦可通过 `extraDirs` 挂中央仓 |

### 项目级

| 工具 | 默认路径 | 备注 |
| :--- | :--- | :--- |
| Cursor | `.cursor/skills/` | 部分也认 `.agents/skills/` |
| Claude Code | `.claude/skills/` | |
| Codex | `.agents/skills/` 或 `.codex/skills/` | |
| 跨工具约定 | `.agents/skills/` | **推荐真身** |
| WorkBuddy / CodeBuddy | `.codebuddy/skills/` | |
| OpenClaw | `workspace/skills`、`workspace/.agents/skills` | 注意 `allowSymlinkTargets` |

### 软链判定

```bash
# 已是统一管理软链
readlink .cursor/skills/my-skill
# → 应指向 .agents/skills/my-skill（相对或绝对路径均可）
```

---

## 二、配置文件 Schema

### skills-config.yaml（初始化确认项，权威配置源）

路径：**本技能包根目录**（与 `SKILL.md` 同级），例如：

```text
<skills-manager>/skills-config.yaml
```

不放在 `.agents/` 下，避免用户更换 `workspace.skills_root` 后丢失配置入口。

```yaml
version: 1
initialized_at: "2026-07-16T14:00:00+08:00"

workspace:
  root: /abs/path/to/project      # 工作区根
  scope: project                  # project | user
  skills_root: .agents/skills     # 本地 skills 存储中心（初始化时与用户确认）
  tool_skills_dir: ~/.workbuddy/skills  # 当前宿主工具的 skills 目录；留 null 自动探测
  extra_roots: []                 # 额外要扫描的 skills 根目录列表

remote:
  enabled: true
  provider: github
  organization: my-org            # 默认远程 Git Organization
  visibility: private
  push_policy: ask                # ask | always | never
  url_template: "https://github.com/{organization}/{skill_name}.git"

git:
  auto_commit: ask                # ask | always | never — skill 更新后是否自动提交
  auto_commit_message: "chore(skills): update {skill_name}"

watch:
  check_on_invoke: true           # 每次 invoke 是否检查各 skill 变动

invoke:
  host_tool: cursor               # 当前宿主工具；统一管理默认仅处理该工具
```

| 配置块 | 初始化确认项 |
| :--- | :--- |
| `workspace.skills_root` | 本地 skills 中心目录 |
| `workspace.tool_skills_dir` | 当前宿主工具的 skills 目录（如 WorkBuddy 自带 skills）；留空自动探测 |
| `workspace.extra_roots` | 额外要扫描的 skills 根目录列表 |
| `remote.organization` | 默认远程存储组织 |
| `git.auto_commit` | 更新后是否自动 Git 提交 |
| `watch.check_on_invoke` | 是否每次自动检查变动 |
| `invoke.host_tool` | 当前宿主工具（统一管理默认 scope） |

### skills-registry.yaml（技能索引，运行时生成）

路径：与配置同目录（本技能包根目录）：

```text
<skills-manager>/skills-registry.yaml
```

```yaml
version: 1
updated_at: "2026-07-16T14:00:00+08:00"

managed_contexts:
  - scope: project
    path: /abs/path/to/repo
    managed_at: "2026-07-16"
    tools:
      - name: cursor
        skills_dir: .cursor/skills
        symlink_only: true

skills:
  - name: skills-manager
    use_cases:
      - 管理skills
    summary: 跨工具 Skills 中心化管理
    updated_at: "2026-07-16"
    path: .agents/skills/skills-manager
    real_path: /abs/path/to/.agents/skills/skills-manager   # 真实路径（已解析软链）
    contexts: [central, workbuddy]        # 该 skill 出现于哪些扫描根（多根去重后合并）
    locations:
      central: /abs/path/to/.agents/skills/skills-manager
      workbuddy: /abs/path/to/.workbuddy/skills/skills-manager   # 若为软链则指向真身
    git_managed: true
    has_local_changes: false
    source: local
    git:
      managed: true
      remote_url: "https://github.com/my-org/skills-manager.git"
      push_remote: false
      push_status: synced
      dirty: false
      suggested_remote_url: null
```

> **多根扫描说明**：扫描会覆盖 `central`（中心化目录）+ `tool_skills_dir`（宿主工具目录，如 `~/.workbuddy/skills`）+ `extra_roots`。按 `real_path` 去重：同一 skill 在多个根出现时只记一条，`contexts` 记录所有出现位置，`locations` 记录每个根下的实际路径。宿主工具自带、未纳入中心化的 skill（如 WorkBuddy 内置 12 个）也会出现在索引中。

> **注意**：`remote_defaults` 已迁移至 `skills-config.yaml` 的 `remote` 块；registry 仅保留 per-skill 运行时状态。

### git 字段说明

| 字段 | 含义 |
| :--- | :--- |
| `remote_url` | 已配置的远程仓库 URL |
| `push_remote` | **是否需要推送**（索引记录；可由 git 状态推导或用户手动设置） |
| `push_status` | 本地与远程同步状态 |
| `suggested_remote_url` | 未配置 remote 时，按 `skills-config.remote.organization` 推导 |
| `dirty` | 是否有未提交本地变动 |

---

## 三、冲突对比维度

`migrate_skill.py --diff` 应检查：

| 维度 | 说明 |
| :--- | :--- |
| `SKILL.md` frontmatter | `name`、`description` 差异 |
| `SKILL.md` body | 行级 diff |
| 附属文件 | `scripts/`、`reference.md`、`examples.md` 等 |
| Git 状态 | 哪侧有未提交改动 |

展示给用户时按 **文件** 分组，标注 `仅源有` / `仅真身有` / `双方不同`。

---

## 四、迁移安全规则

1. **先备份**：实体目录迁移前复制到 `.agents/skills/.backup/<ISO8601>/`
2. **再移动**：`mv <source> <canonical>`（同文件系统内）
3. **后软链**：`ln -s <canonical> <source>`（source 原路径）
4. **禁覆盖**：真身已存在时 **禁止** 静默覆盖，必须走冲突流程
5. **禁 copy 安装**：`npx skills add` 必须避免 `--copy`

---

## 五、Windows / 沙箱注意

- symlink 在 Windows 需开发者模式或管理员权限
- 部分云端 Agent 无法读本地真身 → 需单独说明，不纳入 `managed_contexts`
- OpenClaw workspace 根可能禁止越界 symlink → 配置 `allowSymlinkTargets`

---

## 六、成熟方案组合（P1 + P2）

```text
Git 管理的真身（.agents/skills/ 或 ~/.agents/skills/）
  → symlink 铺到各 Agent 目录（治 P1）
  → 只在真身仓改；上游用 npx skills update（治 P2）
  → 可选：Skilled / Adept 做 drift 检测（演进层）
```

| 场景 | 组合 |
| :--- | :--- |
| 多工具，很少改 Skill | `.agents/skills/` + symlink |
| 多工具，常改但能守纪律 | 上者 + 每 skill 独立 Git |
| 多工具，难守纪律 | 上者 + Skilled/Adept drift 检测 |

---

## 七、远程 Organization Skills 检索（初始化）

脚本：`scripts/remote_skills.py`（依赖 `gh auth login` 或 `GITHUB_TOKEN`）

```bash
python scripts/remote_skills.py list --org my-org --compare-local --skills-root .agents/skills
python scripts/remote_skills.py pull --org my-org --all-remote-only --skills-root .agents/skills
python scripts/remote_skills.py pull --org my-org --skills foo,bar --skills-root .agents/skills
```

初始化 AskQuestion 流程见 [workflows/init.md](workflows/init.md) 步骤 1.2.1。
