from datetime import datetime, timedelta

import config


def assigned_shifts(database, employee, day):
    return database.query("""SELECT p.MaPhanCa,COALESCE(p.GioBatDauOverride,c.GioBatDau),
        COALESCE(p.GioKetThucOverride,c.GioKetThuc),c.PhutAnHan,p.Ngay
        FROM PhanCaNhanVien p WITH (HOLDLOCK) JOIN CaLamViec c ON c.MaCa=p.MaCa
        WHERE p.MaNV=? AND p.Ngay=? ORDER BY 2,p.MaPhanCa""", (employee, day))[1]


def default_shift(day):
    start = datetime.strptime(config.GIO_VAO_CHUAN, '%H:%M').time()
    end = datetime.strptime(config.GIO_RA_CHUAN, '%H:%M').time()
    return None, start, end, 0, day


def day_punches(database, employee, day):
    return database.query("""SELECT MaSuKien,ThoiDiem,LoaiSuKien,MaPhanCa FROM ChamCongSuKienHieuLuc
        WHERE MaNV=? AND NgayCong=? ORDER BY ThoiDiem,MaSuKien""", (employee, day))[1]


def group_punches(shifts, punches):
    candidates = [(key, day, start, end) for key, start, end, _, day in shifts]
    groups = {}
    open_legacy = None
    for event in sorted(punches, key=lambda event: (event[1], event[0])):
        _, stamp, action, key = event
        if key is None:
            if action == 'in':
                open_legacy = choose_assignment(candidates, stamp, action)
                if open_legacy is None and len(shifts) == 1:
                    open_legacy = shifts[0][0]
                key = open_legacy
            else:
                key = open_legacy if open_legacy is not None else choose_assignment(candidates, stamp, action)
                open_legacy = None
        groups.setdefault(key, []).append(event)
    return groups


def punch_intervals(events):
    return [(left[1], right[1]) for left, right in zip(events, events[1:])
            if left[2] == 'in' and right[2] == 'out' and left[1] <= right[1]]


def choose_assignment(shifts, stamp, action):
    candidates = []
    for assignment, day, start, end in shifts:
        starts = datetime.combine(day, start)
        ends = datetime.combine(day + timedelta(days=end < start), end)
        if starts - timedelta(hours=2) <= stamp <= ends + timedelta(hours=2):
            boundary = starts if action == 'in' else ends
            candidates.append((not starts <= stamp <= ends, abs(stamp - boundary), assignment))
    return min(candidates)[2] if candidates else None


def event_assignment(database, employee, work_date, stamp, action):
    if action not in ('in', 'out'):
        return None
    if action == 'out':
        last = database.query("""SELECT TOP (1) LoaiSuKien,MaPhanCa FROM ChamCongSuKienHieuLuc
            WHERE MaNV=? AND NgayCong=? ORDER BY ThoiDiem DESC,MaSuKien DESC""", (employee, work_date))[1]
        if last and last[0][0] == 'in':
            return last[0][1]
    shifts = assigned_shifts(database, employee, work_date)
    return choose_assignment([(key, day, start, end) for key, start, end, _, day in shifts], stamp, action)


def shift_summary(database, employee, first, end):
    return database.query("""SELECT p.MaPhanCa,n.HoTen,p.Ngay,c.TenCa,
           COALESCE(p.GioBatDauOverride,c.GioBatDau),COALESCE(p.GioKetThucOverride,c.GioKetThuc),
           MIN(CASE WHEN e.LoaiSuKien=N'in' THEN e.ThoiDiem END),
           MAX(CASE WHEN e.LoaiSuKien=N'out' THEN e.ThoiDiem END),
           COUNT(CASE WHEN e.LoaiSuKien=N'in' THEN 1 END),COUNT(CASE WHEN e.LoaiSuKien=N'out' THEN 1 END),
           c.PhutAnHan
        FROM PhanCaNhanVien p JOIN NhanVien n ON n.MaNV=p.MaNV JOIN CaLamViec c ON c.MaCa=p.MaCa
        LEFT JOIN ChamCongSuKienHieuLuc e ON e.MaPhanCa=p.MaPhanCa
        WHERE p.Ngay>=? AND p.Ngay<? AND (? IS NULL OR p.MaNV=?)
        GROUP BY p.MaPhanCa,n.HoTen,p.Ngay,c.TenCa,p.GioBatDauOverride,p.GioKetThucOverride,c.GioBatDau,c.GioKetThuc,c.PhutAnHan
        ORDER BY p.Ngay,n.HoTen,5,p.MaPhanCa""", (first, end, employee, employee))[1]


def shift_deviations(day, start, end, entered, exited, grace):
    starts = datetime.combine(day, start)
    ends = datetime.combine(day + timedelta(days=end < start), end)
    late = max(0, int((entered - starts).total_seconds() // 60) - grace) if entered else None
    early = max(0, int((ends - exited).total_seconds() // 60)) if exited else None
    return late, early
