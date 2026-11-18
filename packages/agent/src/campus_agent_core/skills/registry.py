"""Skill 注册表：扫描 `skills/*/SKILL.md` 的 front-matter，生成给 LLM 的清单。

对应 PROJECT_GUIDE 2.4：system prompt 只放 `name + description`，
选中后再把 SKILL.md 正文作为工具结果喂给模型（渐进披露）。
"""

from __future__ import annotations

from pathlib import Path

SKILLS_DIR = Path(__file__).resolve().parent


def parse_front_matter(text: str) -> dict[str, str]:
    if not text.startswith("---"):
        return {}
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}
    meta: dict[str, str] = {}
    for line in parts[1].strip().splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        meta[key.strip()] = value.strip().strip('"').strip("'")
    return meta


def load_skills() -> list[dict[str, str]]:
    skills: list[dict[str, str]] = []
    for path in sorted(SKILLS_DIR.glob("*/SKILL.md")):
        text = path.read_text(encoding="utf-8")
        meta = parse_front_matter(text)
        skills.append(
            {
                "name": meta.get("name") or path.parent.name,
                "description": meta.get("description", ""),
                "triggers": meta.get("triggers", ""),
                "tools": meta.get("tools", ""),
                "path": str(path),
            }
        )
    return skills


def get_skill_body(name: str) -> str | None:
    """读取指定 skill 的正文（去掉 front-matter），用于渐进披露。"""
    for path in SKILLS_DIR.glob("*/SKILL.md"):
        text = path.read_text(encoding="utf-8")
        if parse_front_matter(text).get("name") == name or path.parent.name == name:
            return text.split("---", 2)[-1].strip()
    return None


def skill_catalog_text() -> str:
    skills = load_skills()
    if not skills:
        return ""
    lines = ["可用 Skill（需要时先说明使用哪个，再按 SKILL.md 的步骤执行）："]
    for skill in skills:
        lines.append(f"- {skill['name']}：{skill['description']}（触发：{skill['triggers']}）")
    return "\n".join(lines)
