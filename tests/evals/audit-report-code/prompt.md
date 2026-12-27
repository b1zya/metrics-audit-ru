---
tags: [metrics-audit-ru]
max_turns: 60
timeout_seconds: 1200
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

Собственник говорит, что цифры в отчёте странные: запас какой-то космический, а рост в декабре −31 %, хотя магазины вроде работают нормально. Проверь report.py, правильно ли он считает показатели. Описание показателей в metrics.md, база shop.db. Код не меняй, нужен отчёт, что неверно и на сколько.

Input files: metrics.md, report.py, shop.db
