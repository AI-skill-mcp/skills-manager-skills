# Skills 中心化管理 — 示例

> 低频流程完整步骤见 `workflows/`；此处只给典型命令。

## 示例 1：安装 skill（高频）

**用户**：安装 pdf-processing

```bash
# 中心目录无 → 装入真身
npx skills add owner/pdf-processing   # 禁止 --copy

python scripts/init_skill_git.py --setup-remote --only pdf-processing
python scripts/migrate_skill.py --link-only \
  --canonical .agents/skills/pdf-processing \
  --link-back .cursor/skills/pdf-processing
python scripts/scan_skills.py --write-registry
```

---

## 示例 2：skill 更新后推送远程（高频）

**用户**：更新了 pdf-processing，推送到远程

```bash
cd .agents/skills/pdf-processing && git commit -am "feat: …"
python scripts/remote_config.py push-status
python scripts/remote_config.py push --skill pdf-processing
python scripts/scan_skills.py --write-registry
```

---

## 示例 3：首次初始化（低频 → 读 workflows/init.md）

**用户**：首次安装 skills-manager

Agent **读取** [workflows/init.md](workflows/init.md)，AskQuestion 后：

```bash
python scripts/skills_config.py init \
  --skills-root .agents/skills \
  --remote-enabled --org "my-github-org" \
  --auto-commit ask --check-on-invoke true --host-tool cursor
# → 写入本技能目录 skills-config.yaml（非 .agents/）
python scripts/scan_skills.py --write-registry
# → 写入本技能目录 skills-registry.yaml
python scripts/init_skill_git.py --setup-remote
```

---

## 示例 4a：统一管理 — 仅当前工具（低频 → 读 workflows/unify.md）

**用户**（Cursor）：统一管理skills

Agent **读取** [workflows/unify.md](workflows/unify.md)：

```bash
python scripts/detect_tools.py --scope project --host-only
python scripts/migrate_skill.py --apply \
  --source .cursor/skills/foo \
  --canonical .agents/skills/foo \
  --link-back .cursor/skills/foo
```

---

## 示例 4b：管理全部应用（低频 → 读 workflows/unify.md）

**用户**：管理全部应用的skills

```bash
python scripts/detect_tools.py --scope all
# 再按 unify.md 阶段 B 对各工具迁移
```

---

## 示例 5：单独安装（跳过中心化）

**用户**：单独安装到 ~/.claude/skills/

按指定路径安装，不写 `managed_contexts`，不软链。
