"""Ищет в коде места, где показатели часто считают неверно. Только читает файлы.

    python scan_metrics.py ПУТЬ [ПУТЬ…] [--level все] [--rule имя] [--tests] [--json]

Это список мест для проверки, а не список ошибок: сканер не знает, что означают столбцы.
Что делать с находкой — references/errors.md и references/code.md.
"""
import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

SKIP = {".git", "node_modules", ".venv", "venv", "dist", "build", "__pycache__", ".next", "vendor", "coverage", ".mypy_cache"}
KINDS = {".sql": "sql", ".py": "py", ".ts": "js", ".tsx": "js", ".js": "js", ".jsx": "js", ".mjs": "js"}
LEVELS = ["вероятно", "проверить", "слабо"]
SHARE = r"(?:pct|percent|perc|rate|ratio|share|conversion|conv|ctr|markup|margin_p|avg|mean|доля|процент)"
COST = r"(?:cost|purchase|buy_price|price_in|закуп|себестоим)"
STOCK = r"(?:(?<!in_)stock|balance|on_hand|inventory|остат|баланс)"
DAY = r"(?:\bday\b|\bdate\b|_date\b|_day\b|\bdate_trunc\b|\bto_char\b)"
STATUS = r"(?:status|state|is_deleted|deleted_at|is_cancell?ed|cancell?ed_at)"
MONEY = r"(?:price|amount|total|revenue|cost|sum|margin|profit|salary|balance)"

# правило → (уровень, языки, выражение, что не так)
LINE = {
    "среднее долей": ("вероятно", "sql py js", rf"\bavg\(\s*(?:distinct\s+)?[\w.\"]*{SHARE}\w*\"?\s*(?:::\w+)?\s*\)", "среднее готовых долей: нужна сумма / сумма"),
    "среднее отношений": ("вероятно", "sql", r"\bavg\([^()]*(?:\([^()]*\)[^()]*)*/[^()]*(?:\([^()]*\)[^()]*)*\)", "среднее построчных отношений: нужна сумма / сумма"),
    "среднее средних": ("проверить", "py", r"\b(?:mean|fmean|average)\(\s*\w*(?:check|price|rate|avg|mean|pct|share|conv|ratio)\w*\s+for\b", "среднее уже усреднённых по дням или точкам: нужна сумма / сумма"),
    "mean долей": ("вероятно", "py", rf"\[\s*['\"]\w*{SHARE}\w*['\"]\s*\]\s*\.\s*(?:mean|median)\(|\b(?:mean|fmean)\([^)\n]*{SHARE}", "среднее готовых долей"),
    "sum distinct": ("вероятно", "sql", r"\bsum\(\s*distinct\b", "прячет задвоение и теряет одинаковые суммы"),
    "not in подзапрос": ("вероятно", "sql", r"\bnot\s+in\s*\(\s*select\b", "с NULL внутри не вернёт ни одной строки"),
    "целое деление": ("вероятно", "sql", r"\bcount\([^()]*\)(?:\s*filter\s*\([^()]*\))?\s*/\s*(?:nullif\(\s*)?(?:count\(|sum\(\s*\w+\s*\))", "целое деление: приведите к numeric"),
    "деление на ноль → 0": ("вероятно", "sql", r"\bcoalesce\([^,]*/\s*nullif\([^()]*(?:\([^()]*\)[^()]*)*\)[^,]*,\s*0(?:\.0+)?\s*\)", "«нет данных» показано нулём"),
    "нет данных → 0": ("проверить", "py", r"/\s*[\w.\[\]'\"()]+\s*\)?\s+if\s+[^\n]{1,60}?\s+else\s+0(?:\.0+)?\b", "деление без знаменателя даёт 0, а не «нет данных»"),
    "нет данных → 0 ": ("проверить", "js", r"\?\s*[^?:;\n]{1,80}/\s*[^?:;\n]{1,60}:\s*0\b", "деление без знаменателя даёт 0, а не «нет данных»"),
    "закупка неизвестна → 0": ("вероятно", "sql", rf"\b(?:coalesce|ifnull|nvl)\(\s*[\w.\"]*{COST}\w*\"?\s*,\s*0(?:\.0+)?\s*\)", "товар без закупки даёт маржу 100 %: считайте по строкам, где закупка известна"),
    "остаток сложен": ("проверить", "sql", rf"\bsum\(\s*[\w.\"]*{STOCK}\w*\"?\s*\)|\bsum\([^()]*\)(?=[^;]{{0,80}}\bfrom\s+[\w.\"]*{STOCK})", "остаток, долг, баланс: по точкам складывают, по дням — нет"),
    "среднее с нулями": ("проверить", "sql", r"\bavg\(\s*coalesce\([^()]*,\s*0\s*\)\s*\)", "пропуски усреднены как нули"),
    "fillna(0) и среднее": ("проверить", "py", r"\.fillna\(\s*0(?:\.0)?\s*\)[^\n]*\.(?:mean|median|std)\(", "пропуски усреднены как нули"),
    "between по времени": ("проверить", "sql", r"\b[\w.]*(?:_at|_ts|time|timestamp|created|updated)\b\s+between\b", "последний день может быть отрезан"),
    "дата без пояса": ("слабо", "sql", r"\b[\w.]*(?:_at|_ts|timestamp)\s*::\s*date\b", "день в поясе сессии, а не бизнеса"),
    "округление до суммы": ("проверить", "sql py", r"\bsum\(\s*round\(", "сначала сложить, потом округлить"),
    "toFixed в расчёте": ("проверить", "js", r"(?:Number|parseFloat)\(\s*[^()\n]*(?:\([^()\n]*\)[^()\n]*)*\.toFixed\(\d?\)\s*\)|\.toFixed\(\d?\)\s*[*/-]", "округлили до расчёта"),
    "дата в UTC": ("проверить", "js", r"\.toISOString\(\)\s*\.\s*(?:slice\(\s*0\s*,\s*(?:7|10)\s*\)|substring\(\s*0\s*,\s*(?:7|10)\s*\)|split\(\s*['\"]T['\"]\s*\))", "ночью по Москве это вчерашний день"),
    "среднее долей в reduce": ("вероятно", "js", rf"\.reduce\([^;\n]*{SHARE}[^;\n]*\)\s*/\s*[\w.]+\.length", "среднее готовых долей"),
    "merge без validate": ("слабо", "py", r"\.merge\((?:(?!validate|\)\n)[^\n])*\)\s*$", "повтор ключа молча размножит строки"),
    "деньги дробным": ("слабо", "sql", rf"\b\w*{MONEY}\w*\s+(?:real|double\s+precision|float\d?)\b", "для денег нужен numeric"),
}
LINE = {k: (lv, set(ln.split()), re.compile(rx, re.I | re.M), why) for k, (lv, ln, rx, why) in LINE.items()}


def blank(text, start, end):
    return text[:start] + re.sub(r"[^\n]", " ", text[start:end]) + text[end:]


def sql_parts(text, kind):
    """(смещение, текст запроса) — из .sql целиком, из кода только строки с SELECT."""
    if kind == "sql":
        found = [(0, text)]
    else:
        rx = r'("""|\'\'\')(.*?)\1|"((?:[^"\\\n]|\\.)*)"' if kind == "py" else r"(`)((?:[^`\\]|\\.)*)`"
        found = [(m.start(2) if m.group(2) is not None else m.start(3), m.group(2) if m.group(2) is not None else m.group(3)) for m in re.finditer(rx, text, re.S)]
    for at, body in found:
        if re.search(r"\bselect\b", body, re.I) and re.search(r"\bfrom\b", body, re.I):
            body = re.sub(r"--[^\n]*", lambda m: " " * len(m.group()), body)
            yield at, re.sub(r"/\*.*?\*/", lambda m: re.sub(r"[^\n]", " ", m.group()), body, flags=re.S)


def selects(body):
    """Каждый SELECT отдельно: вложенные подзапросы закрашены пробелами, чтобы не путать уровни."""
    stack, inner, out = [], [], []
    for i, ch in enumerate(body):
        if ch == "(":
            stack.append(i)
        elif ch == ")" and stack:
            a = stack.pop()
            if re.match(r"\(\s*(?:select|with)\b", body[a:a + 40], re.I):
                inner.append((a + 1, i))
    for a, b in inner + [(0, len(body))]:
        part = body[a:b]
        for x, y in inner:
            if a <= x and y <= b and (x, y) != (a, b):
                part = blank(part, x - a, y - a)
        base = a
        for piece in re.split(r"(;|\bunion(?:\s+all)?\b)", part, flags=re.I):
            if re.search(r"\bselect\b", piece, re.I):
                out.append((base, piece))
            base += len(piece)
    return out


def structural(q):
    """Ошибки, видные только по целому SELECT: где стоит соединение и что агрегируют."""
    unique = re.search(r"\bcount\(\s*distinct\b", q, re.I)
    keys = re.search(r"\bgroup\s+by\b(.*?)(?=\border\s+by\b|\bhaving\b|\blimit\b|$)", q, re.I | re.S)
    if unique and keys:
        first = re.search(r"\bselect\b([^,]*)", q, re.I)
        if re.search(DAY, keys.group(1), re.I) or (re.match(r"\s*1\b", keys.group(1)) and re.search(DAY, first.group(1), re.I)):
            yield unique.start(), "уникальные по дням", "проверить", "уникальных по дням нельзя сложить в месяц: считайте по всему периоду"
    joins = list(re.finditer(r"\b(left\s+(?:outer\s+)?|inner\s+|cross\s+)?join\s+(?:lateral\s+)?([\w.\"]+|\(\s*\))\s*(?:as\s+)?(\w+)?", q, re.I))
    if not joins:
        return
    after = q[joins[-1].end():]
    where = re.search(r"\bwhere\b(.*?)(?=\bgroup\s+by\b|\border\s+by\b|\bhaving\b|\blimit\b|$)", after, re.I | re.S)
    left = [j for j in joins if (j.group(1) or "").lower().startswith("left")]
    for j in left:
        name = j.group(3) if j.group(3) and j.group(3).lower() != "on" else j.group(2).split(".")[-1].strip('"')
        if where and re.match(r"\w+$", name or ""):
            m = re.search(rf"\b{name}\.\w+\s*(?:=|<>|!=|>=?|<=?|\bin\b|\blike\b|\bbetween\b|\bis\s+not\s+null\b)", where.group(1), re.I)
            around = where.group(1)[max(0, m.start() - 60):m.end() + 60] if m else ""
            if m and not re.search(r"\bis\s+null\b|coalesce|\bor\b", around, re.I):
                yield joins[-1].end() + where.start(1) + m.start(), "where отменяет left join", "проверить", f"условие на {name} в WHERE выбросит строки без пары"
    main = re.search(r"\bfrom\s+(?:only\s+)?([\w.\"]+)\s+(?:as\s+)?(\w+)?", q, re.I)
    name = main and main.group(2)
    if main and (not name or name.lower() in {"join", "left", "right", "full", "inner", "cross", "where", "on"}):
        name = main.group(1).split(".")[-1].strip('"')
    group = re.search(r"\bgroup\s+by\b(.*)", q, re.I | re.S)
    if left and name and group and (m := re.search(r"\bcount\(\s*(?:\*|1)\s*\)", q, re.I)):
        # подозрительно, только когда строки сворачивают до главной таблицы: тогда считают её пары
        key = rf"\b{re.escape(name)}\.\w*(?:id|key|uid)\b"
        if re.search(key, group.group(1), re.I) or (re.match(r"\s*1\b", group.group(1)) and re.match(rf"\s*select\s+{key}", q, re.I)):
            yield m.start(), "count(*) после left join", "проверить", "строка без пары считается за единицу"
    if name:
        m = re.search(rf"\bsum\(\s*{re.escape(name)}\.\w*{MONEY}\w*\s*\)", q, re.I)
        # соединение по чужому id (r JOIN orders o ON o.id = r.order_id) строк не множит: у пары один заказ
        single = lambda j: re.match(rf"\s*(?:\w+\s+)?on\s*\(?\s*(?:{j.group(3)}\.id\s*=\s*\w+\.\w*_id|\w+\.\w*_id\s*=\s*{j.group(3)}\.id)\b", q[j.end():], re.I) if j.group(3) else None
        if m and not all(single(j) for j in joins):
            yield m.start(), "сумма после соединения", "проверить", "если у строки несколько пар, сумма задвоится: сверните до JOIN"


def uneven_filters(queries, text):
    """Одна таблица в одном файле: где-то итог считают с отбором по статусу, где-то без него."""
    by_table = {}
    for at, q in queries:
        m = re.search(r"\bfrom\s+(?:only\s+)?([\w.\"]+)", q, re.I)
        if m and re.search(r"\b(?:sum|count|avg)\(", q, re.I):
            kept = re.search(rf"\b{STATUS}\b\s*(?:=|<>|!=|\bin\b|\bnot\b|\bis\b)", q, re.I)
            # статус в выводе или группировке виден читателю; условие из переменной отсюда не прочитать
            unknown = not kept and re.search(rf"\b{STATUS}\b|\{{\w*(?:where|cond|filter)\w*\}}|\bwhere\s+\{{", q, re.I)
            if not unknown:
                by_table.setdefault(m.group(1).lower(), []).append((at + m.start(), kept))
    for table, uses in by_table.items():
        temporary = re.search(rf"\b{re.escape(table)}\s+as\s+(?:not\s+)?(?:materialized\s+)?\(", text, re.I)
        if any(k for _, k in uses) and not temporary:
            for at, kept in uses:
                if not kept:
                    yield at, "отбор по статусу не везде", "проверить", f"в других запросах файла {table} отбирают по статусу, здесь нет: отменённые могли попасть в итог"


def scan(path):
    kind, text = KINDS[path.suffix], path.read_text(encoding="utf-8", errors="replace")
    lines, seen = text.split("\n"), set()

    def hit(at, rule, level, why):
        n = text.count("\n", 0, at) + 1
        if (n, rule) not in seen:
            seen.add((n, rule))
            return {"file": path.as_posix(), "line": n, "level": level, "rule": rule.strip(), "why": why, "code": lines[n - 1].strip()[:140]}

    whole = []
    for at, body in sql_parts(text, kind):
        for rule, (level, langs, rx, why) in LINE.items():
            if "sql" in langs:
                for m in rx.finditer(body):
                    yield hit(at + m.start(), rule, level, why)
        for base, q in selects(body):
            whole.append((at + base, q))
            for pos, rule, level, why in structural(q):
                yield hit(at + base + pos, rule, level, why)
    for pos, rule, level, why in uneven_filters(whole, text):
        yield hit(pos, rule, level, why)
    if kind != "sql":
        for rule, (level, langs, rx, why) in LINE.items():
            if kind in langs:
                for m in rx.finditer(text):
                    if not re.match(r"\s*(?:#|//|\*)", lines[text.count("\n", 0, m.start())]):
                        yield hit(m.start(), rule, level, why)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("paths", nargs="+")
    p.add_argument("--level", choices=LEVELS + ["все"], default="проверить", help="самый слабый уровень, который показывать")
    p.add_argument("--rule", help="только одно правило")
    p.add_argument("--tests", action="store_true", help="смотреть и тесты")
    p.add_argument("--json", action="store_true")
    a = p.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    files = []
    for root in map(Path, a.paths):
        if not root.exists():
            sys.exit(f"Нет такого пути: {root}")
        files += [root] if root.is_file() else [f for f in root.rglob("*") if f.suffix in KINDS and not SKIP & set(f.parts)]
    files = [f for f in files if f.suffix in KINDS and (a.tests or not re.search(r"(^|[/\\])tests?[/\\]|test_|\.test\.|\.spec\.|\.d\.ts$|\.min\.js$", str(f)))]
    limit = len(LEVELS) if a.level == "все" else LEVELS.index(a.level) + 1
    found = [h for f in files for h in scan(f) if h and LEVELS.index(h["level"]) < limit and (not a.rule or h["rule"] == a.rule)]
    found.sort(key=lambda h: (LEVELS.index(h["level"]), h["rule"], h["file"], h["line"]))
    if a.json:
        print(json.dumps(found, ensure_ascii=False, indent=1))
        return
    print(f"Файлов: {len(files)}. Мест для проверки: {len(found)}. Это не ошибки, пока не доказано.")
    last = None
    for h in found:
        if h["rule"] != last:
            last = h["rule"]
            print(f"\n[{h['level']}] {last} — {h['why']} · {Counter(x['rule'] for x in found)[last]}")
        print(f"  {h['file']}:{h['line']}  {h['code']}")


if __name__ == "__main__":
    main()
