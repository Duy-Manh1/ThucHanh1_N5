from datetime import datetime, timedelta

from database import db
from services.attendance.attendance_service import _audit_attendance, _lock_attendance_day, _sync_attendance_day
from services.attendance.shift_events import assigned_shifts, day_punches, default_shift, group_punches, punch_intervals


def plan_correction(shift, groups, clock_in, clock_out):
    key, start, end, _, day = shift
    entries = groups.get(key, [])
    superseded, replacements = [], []
    for action, clock in (('in', clock_in), ('out', clock_out)):
        if clock is None:
            continue
        candidates = entries if action == 'in' else reversed(entries)
        original = next((event for event in candidates if event[2] == action), None)
        event_day = day + timedelta(days=end < start and clock < start)
        if action == 'out' and key is None and end >= start:
            arrival = clock_in or next((event[1].time() for event in entries if event[2] == 'in'), None)
            if arrival and clock < arrival:
                event_day = day + timedelta(days=1)
        stamp = datetime.combine(event_day, clock)
        if original and original[1] == stamp:
            continue
        if original:
            superseded.append(original[0])
        replacements.append((stamp, action))
    retained = [event for event in entries if event[0] not in superseded]
    adjusted = sorted(retained + [(float('inf'), stamp, action, key) for stamp, action in replacements],
                      key=lambda event: (event[1], event[0]))
    if any(a[2] == b[2] for a, b in zip(adjusted, adjusted[1:])) or (
        len(adjusted) >= 2 and adjusted[0][2] == 'out' and adjusted[1][2] == 'in'
    ):
        raise ValueError('Giờ đã sửa chưa khớp thứ tự vào/ra của ca.')
    others = [interval for group, events in groups.items() if group != key for interval in punch_intervals(events)]
    if any(lo < other_hi and hi > other_lo for lo, hi in punch_intervals(adjusted) for other_lo, other_hi in others):
        raise ValueError('Giờ đã sửa trùng khoảng chấm công của ca khác.')
    return superseded, replacements, [event[0] for event in retained if event[3] is None and key is not None]


def resolve_attendance_complaint(complaint, employee, day, assignment, clock_in, clock_out, status, note, actor):
    with db.transaction() as tx:
        _lock_attendance_day(tx, employee, day)
        if not tx.scalar("SELECT MaKN FROM KhieuNaiChamCong WITH (UPDLOCK,HOLDLOCK) WHERE MaKN=? AND TrangThai=N'Chờ xử lý'", (complaint,)):
            raise ValueError('Khiếu nại đã được xử lý.')
        shifts = assigned_shifts(tx, employee, day) or [default_shift(day)]
        if assignment is None and len(shifts) == 1:
            assignment = shifts[0][0]
        shift = next((row for row in shifts if row[0] == assignment), None)
        if shift is None:
            raise ValueError('Chọn đúng ca của nhân viên vào ngày khiếu nại.')
        if len(shifts) > 1 and status in ('Nghỉ phép', 'Nghỉ không phép'):
            raise ValueError('Dùng bảng chấm công ngày để đổi trạng thái nghỉ cho cả ngày.')
        detail = f'KN {complaint} · Ca {assignment}' if assignment is not None else f'KN {complaint} · Ngày công'
        if clock_in is None and clock_out is None and status not in ('Nghỉ phép', 'Nghỉ không phép'):
            _close_complaint(tx, complaint, employee, actor, note, detail)
            return
        punches = day_punches(tx, employee, day)
        groups = group_punches(shifts, punches)
        summary = tx.query('SELECT MaCC,GioVao,GioRa FROM ChamCong WHERE MaNV=? AND Ngay=?', (employee, day))[1]
        if summary and not punches and len(shifts) == 1:
            # Preserve the other endpoint for records created before the event stream.
            clock_in = clock_in or summary[0][1]
            clock_out = clock_out or summary[0][2]
        removed, additions, unlinked = plan_correction(shift, groups, clock_in, clock_out)
        if not summary:
            tx.execute('INSERT INTO ChamCong(MaNV,Ngay,TrangThai) VALUES(?,?,?)', (employee, day, status))
        attendance_id = summary[0][0] if summary else tx.scalar('SELECT MaCC FROM ChamCong WHERE MaNV=? AND Ngay=?', (employee, day))
        tx.execute_batches([
            ('UPDATE ChamCongSuKien SET MaKNThayThe=? WHERE MaSuKien=?', [(complaint, key) for key in removed]),
            ('UPDATE ChamCongSuKien SET MaPhanCa=? WHERE MaSuKien=?', [(assignment, key) for key in unlinked]),
            ("""INSERT INTO ChamCongSuKien(MaNV,NgayCong,MaCC,ThoiDiem,LoaiSuKien,Nguon,KetQua,NguoiThucHien,ChiTiet,MaPhanCa)
                VALUES(?,?,?,?,?,N'admin',N'corrected',?,?,?)""",
             [(employee, day, attendance_id, stamp, action, actor, detail, assignment) for stamp, action in additions]),
        ])
        _sync_attendance_day(tx, employee, day, status=status if status in ('Nghỉ phép', 'Nghỉ không phép') else None)
        _close_complaint(tx, complaint, employee, actor, note, detail)


def _close_complaint(tx, complaint, employee, actor, note, detail):
    tx.execute("UPDATE KhieuNaiChamCong SET TrangThai=N'Đã xử lý',PhanHoi=?,NguoiXuLy=?,XuLyLuc=SYSUTCDATETIME() WHERE MaKN=?",
               (note, actor, complaint))
    _audit_attendance(employee, 'admin', 'resolve_complaint', 'updated', actor=actor,
                      detail=f'{detail}: {note}', database=tx)
