# 统一管理流程（低频 · 按需载入）

**何时读本文件**：用户说「管理skills」「统一管理skills」；或「管理全部应用的skills」。

**前置**：若未初始化，先读并执行 [init.md](init.md)。

## 管理范围（默认仅当前工具）

> **默认规则**：除非用户**明确**说「管理全部应用的 skills」「所有工具」「全部 Agent」，否则**只处理当前宿主工具**的 skills 目录。
>
> 例：在 Cursor 中说「统一管理」→ 仅 `.cursor/skills/`（及 `~/.cursor/skills/`），不触碰 Claude、Codex。

| 用户表述 | 检测命令 |
| :--- | :--- |
| 「统一管理 skills」（默认） | `python scripts/detect_tools.py --scope project --host-only` |
| 同上，含用户级 | 再加 `--scope user --host-only` |
| 「管理全部应用的 skills」 | `python scripts/detect_tools.py --scope all` |
| 指定单一工具 | `python scripts/detect_tools.py --scope project --tool cursor` |

宿主无法推断时用 `--host-tool`：

| 宿主 | 值 |
| :--- | :--- |
| Cursor | `cursor` |
| Claude Code | `claude-code` |
| Codex | `codex` |
| OpenClaw | `openclaw` |
| CodeBuddy | `codebuddy` |

`invoke.host_tool`（skills-config）供 `--host-only` 读取。

---

## 阶段 A：信息确认

1. 检测（默认 `--host-only`）：

```bash
python scripts/detect_tools.py --scope project --host-only
python scripts/detect_tools.py --scope user --host-only
# 仅当用户明确「全部应用」：
python scripts/detect_tools.py --scope all
```

2. AskQuestion：是否将**当前工具**（或全部工具）中非中心目录真身的 skills 纳入统一管理？

3. 列出候选（范围限于上一步检测结果）：

```markdown
## 待统一管理 Skills 清单（Cursor）

| 工具 | 路径 | Skill | 类型 |
| :--- | :--- | :--- | :--- |
| Cursor | `.cursor/skills/foo` | foo | 实体目录 |
```

4. AskQuestion 选择范围：

| 选项 | 含义 |
| :--- | :--- |
| `none` | 不统一管理 |
| `all` | 当前检测范围内全部纳入 |
| `partial` | 用户指定 skill 列表 |

选 `none` → 更新索引后结束。

---

## 阶段 B：迁移 + 软链

对每个选中 skill：

### B1. 校验

```bash
python scripts/migrate_skill.py --check \
  --source <工具路径>/<skill-name> \
  --canonical .agents/skills/<skill-name>
```

| 真身状态 | 动作 |
| :--- | :--- |
| 不存在 | 移动到真身 → 软链回源路径 |
| 已存在 | 进入 [冲突处理](#冲突处理) |

### B2. 执行

```bash
python scripts/migrate_skill.py --apply \
  --source <工具路径>/<skill-name> \
  --canonical .agents/skills/<skill-name> \
  --link-back <工具路径>/<skill-name>
```

规则：
- 真身只在中心目录
- 迁移前备份到 `.agents/skills/.backup/<timestamp>/`
- 验证软链可读、`SKILL.md` 存在

### B3. 用户级目录

对当前工具用户级路径同样迁移（如 `~/.cursor/skills/`）。  
仅当「全部应用」时才对其它工具重复 B1–B2。

---

## 冲突处理

```bash
python scripts/migrate_skill.py --diff \
  --source <源路径> \
  --canonical .agents/skills/<skill-name>
```

AskQuestion：

| 选项 | 动作 |
| :--- | :--- |
| `keep_canonical` | 保留真身，源改软链 |
| `keep_source` | 源覆盖真身（先备份），源改软链 |
| `merge` | 逐文件合并 |
| `skip` | 跳过 |

---

## 阶段 C：登记

更新本技能目录下 `skills-registry.yaml` → `managed_contexts`：

```yaml
managed_contexts:
  - scope: project
    path: /abs/path/to/project
    tools:
      - name: cursor
        skills_dir: .cursor/skills
        managed_at: "2026-07-16"
        symlink_only: true
```

输出报告：迁移数、软链数、冲突结果、索引路径。

工具路径表见 [../reference.md](../reference.md)。
