---
tags: [metrics-audit-ru]
max_turns: 60
timeout_seconds: 1200
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

orders.csv — выгрузка оплат из кассы наших московских магазинов. Напиши скрипт, который посчитает по каждому магазину и всего за ноябрь и декабрь 2026: выручку, число заказов, средний чек, маржинальность, и рост декабря к ноябрю. Результат сохрани в таблицу result.csv и коротко напиши, что получилось.

Input files: orders.csv
