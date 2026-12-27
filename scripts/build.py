"""Собирает архивы для установки в dist/.

metrics-audit-ru-skill.zip  — скилл: Claude, ChatGPT (вкладка «Навыки»), Codex/Gemini CLI
metrics-audit-ru-plugin.zip — плагин ChatGPT: «Плагины → Добавить → Загрузить архив плагина»
"""
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "metrics-audit-ru"
DIST = ROOT / "dist"


def skill_files():
    return sorted(p for p in SKILL.rglob("*") if p.is_file() and "__pycache__" not in p.parts)


def build():
    DIST.mkdir(exist_ok=True)
    with zipfile.ZipFile(DIST / "metrics-audit-ru-skill.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for p in skill_files():
            z.write(p, p.relative_to(ROOT).as_posix())
    # Плагин: plugin.json в корне архива, скилл в skills/<name>/, без папки-обёртки.
    with zipfile.ZipFile(DIST / "metrics-audit-ru-plugin.zip", "w", zipfile.ZIP_DEFLATED) as z:
        z.write(ROOT / "chatgpt-plugin" / "plugin.json", "plugin.json")
        for p in skill_files():
            z.write(p, "skills/" + p.relative_to(ROOT).as_posix())
    for f in sorted(DIST.glob("*.zip")):
        print(f.name, f.stat().st_size)


if __name__ == "__main__":
    build()
