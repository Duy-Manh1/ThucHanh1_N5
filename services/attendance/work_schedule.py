from datetime import date

import config
from database import db


def month_start(day):
    return day.replace(day=1)


def next_month(day):
    return date(day.year + (day.month == 12), day.month % 12 + 1, 1)


def scheduled_on(day, assigned_days, weekly_days, roster_months):
    """A day with a shift wins; otherwise use a personal week or the monthly roster/default."""
    if day in assigned_days:
        return True
    if weekly_days is not None:
        return day.weekday() in weekly_days
    return month_start(day) not in roster_months and day.weekday() not in config.NGAY_NGHI_TUAN


def weekly_history(through, employee_id=None):
    scope = " AND MaNV=?" if employee_id is not None else ""
    params = (through, employee_id) if employee_id is not None else (through,)
    _, rows = db.query(
        "SELECT MaNV,TuNgay,WeekMask FROM LichTuanHieuLuc WHERE TuNgay<=?" + scope
        + " ORDER BY MaNV,TuNgay DESC", params,
    )
    result = {}
    for employee, start, mask in rows:
        result.setdefault(employee, []).append((start, {day for day in range(7) if mask & (1 << day)}))
    return result


def weekly_days_at(history, day):
    return next((days for start, days in history if start <= day), None)


def save_weekly_schedule(employee_id, days, effective_date):
    with db.transaction() as tx:
        if tx.scalar("SELECT MaNV FROM NhanVien WITH (UPDLOCK,HOLDLOCK) WHERE MaNV=?", (employee_id,)) is None:
            raise ValueError("Không tìm thấy nhân viên.")
        tx.execute("DELETE FROM LichLamViecNhanVien WHERE MaNV=?", (employee_id,))
        tx.execute_batches([
            ("INSERT INTO LichLamViecNhanVien(MaNV,Thu) VALUES(?,?)",
             [(employee_id, day) for day in sorted(days)]),
        ])
        mask = sum(1 << day for day in days)
        saved = tx.execute(
            "UPDATE LichTuanHieuLuc SET WeekMask=? WHERE MaNV=? AND TuNgay=?",
            (mask, employee_id, effective_date),
        )
        if not saved:
            tx.execute("INSERT INTO LichTuanHieuLuc(MaNV,TuNgay,WeekMask) VALUES(?,?,?)",
                       (employee_id, effective_date, mask))


def expected_days_cte():
    """Single-month reporting calendar. Parameters are start, end, roster start/end and cutoff."""
    days_off = tuple(config.NGAY_NGHI_TUAN)
    weekday = "DATEDIFF(day,CONVERT(date,'19000101'),d.WorkDate)%7"
    default_week = f"{weekday} NOT IN ({','.join('?' for _ in days_off)})" if days_off else "1=1"
    return f"""WITH Calendar AS (
        SELECT CAST(? AS date) AS WorkDate UNION ALL
        SELECT DATEADD(day,1,WorkDate) FROM Calendar WHERE WorkDate<DATEADD(day,-1,CAST(? AS date))
    ), Roster AS (
        SELECT DISTINCT MaNV FROM PhanCaNhanVien WHERE Ngay>=? AND Ngay<?
    ), ExpectedDays AS (
        SELECT n.MaNV,d.WorkDate FROM Calendar d CROSS JOIN NhanVien n
        LEFT JOIN Roster r ON r.MaNV=n.MaNV
        OUTER APPLY (SELECT TOP (1) h.WeekMask FROM LichTuanHieuLuc h WHERE h.MaNV=n.MaNV
                     AND h.TuNgay<=d.WorkDate ORDER BY h.TuNgay DESC) w
        WHERE d.WorkDate<=?
          AND EXISTS(SELECT 1 FROM DotLamViec e WHERE e.MaNV=n.MaNV
                     AND e.TuNgay<=d.WorkDate AND (e.DenNgay IS NULL OR e.DenNgay>d.WorkDate))
          AND (EXISTS(SELECT 1 FROM PhanCaNhanVien p WHERE p.MaNV=n.MaNV AND p.Ngay=d.WorkDate)
               OR (w.WeekMask & POWER(2,{weekday}))<>0
               OR (r.MaNV IS NULL AND w.WeekMask IS NULL AND {default_week}))
          AND NOT EXISTS(SELECT 1 FROM LichNgayLe h WHERE h.Ngay=d.WorkDate)
    )""", days_off
