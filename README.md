# skills-manager

跨工具 Skills 中心化管理。文档按**渐进式披露**组织。

![Skills 中心化管理总体架构](assets/skills-manager-architecture.png)

**架构要点**：各宿主工具（Cursor / Claude / Codex 等）的 `skills/` 仅为软链接；物理真身集中在用户配置的 `workspace.skills_root`；`skills-config.yaml` 与 `skills-registry.yaml` 固定在本技能包内，与中心目录解耦；远程 Git Organization 负责推送与本地化拉取。

**配置与索引固定在本技能目录**（`skills-config.yaml` / `skills-registry.yaml`），与用户配置的 `workspace.skills_root`（默认 `.agents/skills/`）解耦——更换中心目录后仍能找到配置。

**多根扫描**：默认同时扫描 `workspace.skills_root`（中心化真身，标签 `central`）+ `workspace.tool_skills_dir` 或自动探测的宿主工具目录（如 `~/.workbuddy/skills`，标签 `workbuddy`）+ `extra_roots`。按真实路径去重，软链到中心化的 skill 只计一条（如 `learn-new-knowledge` 显示为 `[central,workbuddy]`），宿主工具自带、未纳入中心化的 skill 也会被纳入管理。

| 文件 | 频率 | 内容 |
| :--- | :--- | :--- |
| `SKILL.md` | 高频 | 安装 skill、变动检测、远程推送 |
| `workflows/init.md` | 低频 | 首次初始化（按需载入） |
| `workflows/unify.md` | 低频 | 统一管理 / 迁移（按需载入） |
| `reference.md` | 按需 | 路径表、配置 Schema |
| `examples.md` | 按需 | 命令示例 |

## 结构

```
skills-manager-skills/          # 本技能包
├── SKILL.md
├── skills-config.yaml          # 初始化后生成（固定在此）
├── skills-registry.yaml        # 扫描后生成（固定在此）
├── workflows/
│   ├── init.md
│   └── unify.md
├── reference.md
├── examples.md
└── scripts/
    ├── skills_config.py
    ├── scan_skills.py
    ├── init_skill_git.py
    ├── remote_config.py
    ├── git_remote_utils.py
    ├── detect_tools.py
    ├── remote_skills.py      # 远程 org skills 检索与本地化
    └── migrate_skill.py
```

## 依赖

Python 3.10+ · PyYAML · Git · gh（可选）
