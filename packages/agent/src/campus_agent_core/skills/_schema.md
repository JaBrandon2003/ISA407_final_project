# Skill 规范

每个 skill 是一个目录，目录下必须有 `SKILL.md`，可选 `tools.py`。

## SKILL.md 格式

```markdown
---
name: notice_lookup
description: 按公众号 / 时间 / 关键词定位具体通知
triggers: 找通知, 最近的通知, 某部门发了什么
tools: search_articles, list_articles, get_current_time
model_hint: 需要严格标注来源
---

## 何时使用
...

## 步骤
1. ...
2. ...

## 输出格式
...

## 边界
- 知识库未收录时明确说明，不得编造。
```

## 约定

- `name` 与目录名一致，全局唯一。
- `description` 一句话说明能解决什么问题。
- `triggers` 逗号分隔的用户说法，便于 router 选择。
- `tools` 逗号分隔，必须是 `campus_agent_core.tools.ALL_TOOLS` 中的工具名。
- 正文只写流程与格式，不重复工具说明，避免上下文膨胀。
