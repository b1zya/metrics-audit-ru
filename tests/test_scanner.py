# -*- coding: utf-8 -*-
"""Каждое правило сканера: пример, где оно обязано сработать, и законный код, где не должно.   python tests/test_scanner.py"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "metrics-audit-ru" / "scripts"))
import scan_metrics as S  # noqa: E402

# правило, расширение файла, код с ошибкой, законный код
CASES = [
('среднее долей','.sql','select avg(margin_pct) from d','select avg(total) from d'),
('среднее отношений','.sql','select avg(margin/revenue) from d','select sum(margin)/sum(revenue) from d'),
('mean долей','.py',"x=df['margin_pct'].mean()","x=df['total'].mean()"),
('среднее средних','.py','m=statistics.mean(check for _, check in days)','m=statistics.mean(total for _, total in orders)'),
('sum distinct','.sql','select sum(distinct amount) from o','select sum(amount) from o'),
('not in подзапрос','.sql','select 1 from a where x not in (select y from b)','select 1 from a where not exists (select 1 from b where b.y=a.x)'),
('целое деление','.sql','select count(*) filter (where ok)/count(*) from o','select count(*)::numeric/count(*) from o'),
('деление на ноль → 0','.sql','select coalesce(sum(a)/nullif(sum(b),0),0) from o','select sum(a)/nullif(sum(b),0) from o'),
('закупка неизвестна → 0','.sql','select sum(i.qty*coalesce(i.cost,0)) from items i','select sum(i.qty*i.cost) from items i where i.cost is not null'),
('остаток сложен','.sql','select sum(value) from stock_daily where day between 1 and 2','select sum(value) from sales_daily'),
('уникальные по дням','.sql','select date(ts), count(distinct client_id) from o group by 1','select count(distinct client_id) from o'),
('уникальные по дням','.sql','select day, count(distinct c) from o group by day','select store, count(distinct day) from o group by store'),
('остаток сложен','.sql','select sum(balance) from acc','select sum(in_stock) from p'),
('нет данных → 0','.py','x = a / b if b else 0','x = a / b if b else None'),
('нет данных → 0','.ts','const x = b ? a / b : 0','const x = b ? a / b : null'),
('среднее с нулями','.sql','select avg(coalesce(x,0)) from o','select avg(x) from o'),
('fillna(0) и среднее','.py',"df['x'].fillna(0).mean()","df['x'].mean()"),
('between по времени','.sql',"select 1 from o where created_at between '2026-01-01' and '2026-01-31'","select 1 from o where created_at >= '2026-01-01' and created_at < '2026-02-01'"),
('дата без пояса','.sql','select created_at::date from o',"select (created_at at time zone 'Europe/Moscow')::date from o"),
('округление до суммы','.sql','select sum(round(x)) from o','select round(sum(x)) from o'),
('округление до суммы','.py','t = sum(round(v / 1000) for v in a)','t = round(sum(a) / 1000)'),
('toFixed в расчёте','.ts','const x = Number(a.toFixed(2)) + 1','const x = `${a.toFixed(2)} ₽`'),
('дата в UTC','.ts','const d = now.toISOString().slice(0, 10)','const d = fmt.format(now)'),
('отбор по статусу не везде','.py','a="select sum(total) from orders where status = 1"\nb="select count(*) from orders where store = 2"','a="select sum(total) from orders where status = 1"\nb="select count(*) from orders where status = 1 and store = 2"\nc="select name from orders"'),
('отбор по статусу не везде','.py','a="select sum(total) from orders where status = 1"\nb="select count(*) from orders"','a="select sum(total) from orders where status = 1"\nb="select status, count(*) from orders group by status"'),
('отбор по статусу не везде','.py','a="select sum(total) from orders where status = 1"\nb="select avg(total) from orders"','a="with p as (select 1) select sum(x) from p where status = 1"\nb="with p as (select 1) select count(*) from p"'),
('отбор по статусу не везде','.sql','select sum(total) from orders where status = 1; select count(*) from orders','select sum(total) from orders where status = 1; select count(*) from clients'),
('среднее долей в reduce','.ts','const m = rows.reduce((s, r) => s + r.marginPct, 0) / rows.length','const m = rows.reduce((s, r) => s + r.total, 0) / rows.length'),
('merge без validate','.py',"x = a.merge(b, on='id')","x = a.merge(b, on='id', validate='many_to_one')"),
('деньги дробным','.sql','create table t(price real); select 1 from t','create table t(price numeric); select 1 from t'),
('where отменяет left join','.sql',"select 1 from o left join p on p.oid=o.id where p.st='ok'","select 1 from o left join p on p.oid=o.id and p.st='ok'"),
('count(*) после left join','.sql','select o.id, count(*) from o left join p on p.oid=o.id group by o.id','select o.id, count(p.id) from o left join p on p.oid=o.id group by o.id'),
('сумма после соединения','.sql','select sum(o.total) from orders o join items i on i.order_id=o.id','select sum(r.amount) from refunds r join orders o on o.id = r.order_id')]


def rules(code, ext):
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / ("x" + ext)
        p.write_text(code, encoding="utf-8")
        return {h["rule"] for h in S.scan(p) if h}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    failed = []
    for name, ext, bad, good in CASES:
        if name not in rules(bad, ext):
            failed.append(f"не поймал: {name} ({ext})")
        if name in rules(good, ext):
            failed.append(f"сработал на законном коде: {name} ({ext})")
    missing = {k.strip() for k in S.LINE} - {c[0] for c in CASES}
    failed += [f"нет примера: {m}" for m in sorted(missing)]
    print("\n".join(failed) or f"Правила сканера: {len(CASES)} примеров, все верно")
    return len(failed)


if __name__ == "__main__":
    sys.exit(main())
