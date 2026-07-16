# 首次初始化（低频 · 按需载入）

**何时读本文件**：本技能目录下 `skills-config.yaml` 不存在 / `initialized_at` 为空；或用户首次安装本 skill。

> **配置铁律**：与用户逐项确认后，**全部写入本技能目录下的 `skills-config.yaml`**（与 `SKILL.md` 同级），不写到 `.agents/`。这样即使用户把 `workspace.skills_root` 改成其它路径，配置仍可找到。

## 步骤 0：读取/生成建议配置

```bash
python scripts/skills_config.py propose
python scripts/skills_config.py show    # 若已部分初始化
```

## 步骤 1：AskQuestion 确认项（不可跳过）

### 1.1 本地 Skills 中心目录

> 本地 Skills 存储中心目录（所有 skill 真身存放于此）？

| 字段 | 默认 | 说明 |
| :--- | :--- | :--- |
| `workspace.skills_root` | `.agents/skills` | 相对项目/用户根目录 |
| `workspace.scope` | `project` / `user` | 项目级或用户级 |

用户可改为其它路径（如 `~/my-skills`），确认后创建该目录。

### 1.2 远程默认 Organization

> 是否配置 Skills 远程 Git 备份的默认 Organization？

| 选项 | 含义 |
| :--- | :--- |
| `skip` | `remote.enabled: false`，仅本地 Git |
| `configure` | 填写 `remote.organization` 等 |

若 `configure`：

| 字段 | 默认 |
| :--- | :--- |
| `remote.organization` | 用户输入 |
| `remote.provider` | `github` |
| `remote.visibility` | `private` |
| `remote.push_policy` | `ask`（`ask` / `always` / `never`） |

#### 1.2.1 检索远程 Organization 已有 skills（仅 `configure` 时）

用户确认 Organization 后，**立即检索**该组织下含 `SKILL.md` 的仓库：

```bash
python scripts/remote_skills.py list --org "<organization>" \
  --compare-local --skills-root "<skills_root>"
```

向用户展示清单（Markdown 表格）：

```markdown
## 远程 Organization `<org>` Skills 清单

| Skill | 可见性 | 更新日期 | 本地状态 |
| :--- | :--- | :--- | :--- |
| pdf-processing | private | 2026-07-10 | 远程仅有 |
| skills-manager | private | 2026-07-16 | 本地已有 ✓ |
```

**AskQuestion**：

> 是否将远程 Organization 中的 skills **先下载到本地中心目录**？

| 选项 | 含义 |
| :--- | :--- |
| `skip` | 不下载，继续初始化 |
| `all` | 下载全部「远程仅有」的 skills |
| `partial` | 用户勾选要下载的 skill 列表 |

执行下载（用户确认后）：

```bash
# 全部远程仅有（使用 1.1 确认的中心目录）
python scripts/remote_skills.py pull --org "<organization>" --all-remote-only \
  --skills-root "<skills_root>"

# 或指定部分
python scripts/remote_skills.py pull --org "<organization>" --skills "foo,bar" \
  --skills-root "<skills_root>"
```

下载完成后继续 1.3–1.4，再执行步骤 2 持久化配置。

依赖：`gh auth login` 或 `GITHUB_TOKEN`。无法访问远程时提示用户并允许跳过。

### 1.3 Skills 更新后是否自动提交

| 值 | 行为 |
| :--- | :--- |
| `ask` | 检测到变动时 AskQuestion 确认是否提交 |
| `always` | 自动 `git add` + `git commit` |
| `never` | 仅检测变动，不自动提交 |

写入 `git.auto_commit`。

### 1.4 是否每次自动检查变动

| 值 | 行为 |
| :--- | :--- |
| `true` | 每次执行前扫描所有 skill 的 git dirty 状态 |
| `false` | 仅手动 `--check-changes` 时检查 |

写入 `watch.check_on_invoke`。

同时写入 `invoke.host_tool`（当前宿主：`cursor` / `claude-code` / …）。

## 步骤 2：持久化配置

```bash
python scripts/skills_config.py init \
  --skills-root ".agents/skills" \
  --scope project \
  --remote-enabled \
  --org "<organization>" \
  --push-policy ask \
  --auto-commit ask \
  --check-on-invoke true \
  --host-tool cursor
```

不启用远程时省略 `--remote-enabled --org`（跳过 1.2.1）。

> **推荐顺序**：1.2 确认 org → **1.2.1 检索并可选下载远程 skills** → 1.3–1.4 其余项 → 步骤 2 持久化。

## 步骤 3：扫描现有 skills

```bash
python scripts/scan_skills.py --update-registry
```

扫描：名称、场景、简介、更新日期、远程 URL、推送状态、本地未提交变动。

## 步骤 4：Git 版本初始化

对中心目录下**每个尚未纳入 Git** 的 skill 子目录单独 `git init`：

```bash
python scripts/init_skill_git.py
# 若 remote.enabled：
python scripts/init_skill_git.py --setup-remote
```

- 已有 `.git/` 的跳过
- 首次 commit：`chore: initialize skill repository`
- 不要强行合并为 monorepo（除非用户明确要求）

## 步骤 5：写索引并汇报

```bash
python scripts/scan_skills.py --write-registry
```

汇报：中心目录、配置路径、技能数量、有变动数、待推送数。

## 配置 Schema

详见 [../reference.md](../reference.md)。
