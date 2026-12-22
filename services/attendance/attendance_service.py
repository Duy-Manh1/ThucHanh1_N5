from __future__ import annotations

import math
import hmac
from datetime import date, datetime, timedelta, timezone

from cryptography.fernet import Fernet
from flask import current_app, jsonify, request, session

import config
from database import db
from services.attendance.shift_events import assigned_shifts, day_punches, default_shift, event_assignment, group_punches, punch_intervals, shift_deviations
from services.payroll.payroll_engine import exclude_daily_breaks, merge_intervals

_face_purge_day = None
_VN_TIMEZONE = timezone(timedelta(hours=7))


def now_vietnam():
    """Application-local wall time for DATETIME2 attendance timestamps."""
    return datetime.now(_VN_TIMEZONE).replace(tzinfo=None)


def today_vietnam():
    return now_vietnam().date()


def _purge_expired_face_templates():
    global _face_purge_day
    today = today_vietnam()
    if _face_purge_day == today:
        return
    try:
        db.execute(
            "SET XACT_ABORT ON; BEGIN TRAN; INSERT INTO NhatKyChamCong(MaNV,Nguon,ThaoTac,KetQua,ChiTiet) SELECT MaNV,N'system',N'retention_delete',N'deleted',N'Mẫu khuôn mặt hết thời hạn lưu' FROM NhanVienKhuonMat WHERE ConsentAt<DATEADD(day,-?,SYSUTCDATETIME()); DELETE FROM NhanVienKhuonMat WHERE ConsentAt<DATEADD(day,-?,SYSUTCDATETIME()); COMMIT;",
            (config.FACE_RETENTION_DAYS, config.FACE_RETENTION_DAYS),
        )
    except Exception:
        current_app.logger.exception("Face template retention purge failed")
        return
    _face_purge_day = today

def _face_cipher():
    if not config.FACE_ENCRYPTION_KEY:
        raise RuntimeError(
            "Quản trị viên cần cấu hình FACE_ENCRYPTION_KEY trước khi dùng nhận diện khuôn mặt."
        )
    try:
        return Fernet(config.FACE_ENCRYPTION_KEY.encode("ascii"))
    except (ValueError, TypeError):
        raise RuntimeError("FACE_ENCRYPTION_KEY không hợp lệ; hãy tạo khóa Fernet mới.")

def _audit_attendance(
    manv, source, action, result, attendance_id=None, similarity=None, actor=None, detail=None, *, database=db
):
    database.execute(
        "INSERT INTO NhatKyChamCong(MaCC,MaNV,Nguon,ThaoTac,KetQua,Similarity,NguoiThucHien,ChiTiet) VALUES(?,?,?,?,?,?,?,?)",
        (
            attendance_id,
            manv,
            source,
            action,
            result,
            similarity,
            actor,
            (detail or "")[:500] or None,
        ),
    )

def _record_attendance_event(
    manv,
    attendance_id,
    action,
    source,
    result,
    actor,
    detail=None,
    similarity=None,
    happened_at=None,
    work_date=None,
    *,
    database=db,
):
    """Append an event while retaining its business date and legacy summary link."""
    happened_at = happened_at or now_vietnam()
    event_date = work_date or happened_at.date()
    assignment = event_assignment(database, manv, event_date, happened_at, action)
    database.execute(
        "INSERT INTO ChamCongSuKien(MaNV,NgayCong,MaCC,ThoiDiem,LoaiSuKien,Nguon,KetQua,Similarity,NguoiThucHien,ChiTiet,MaPhanCa) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (
            manv,
            event_date,
            attendance_id,
            happened_at,
            action,
            source,
            result,
            similarity,
            actor,
            (detail or "")[:500],
            assignment,
        ),
    )

def _attendance_work_date(manv, occurred_at, action=None):
    work_date = occurred_at.date()
    previous_day = work_date - timedelta(days=1)
    overnight_shifts = db.query(
        "SELECT COALESCE(p.GioKetThucOverride,c.GioKetThuc) FROM PhanCaNhanVien p JOIN CaLamViec c ON c.MaCa=p.MaCa WHERE p.MaNV=? AND p.Ngay=? AND ((p.GioBatDauOverride IS NOT NULL OR p.GioKetThucOverride IS NOT NULL) AND COALESCE(p.GioKetThucOverride,c.GioKetThuc)<COALESCE(p.GioBatDauOverride,c.GioBatDau) OR p.GioBatDauOverride IS NULL AND p.GioKetThucOverride IS NULL AND c.QuaDem=1)",
        (manv, previous_day),
    )[1]
    within_night = any(occurred_at.time() <= shift_end for (shift_end,) in overnight_shifts)
    if overnight_shifts and (action == "out" or (action == "in" and within_night)):
        latest = db.query(
            """SELECT TOP (1) NgayCong,LoaiSuKien FROM ChamCongSuKienHieuLuc
               WHERE MaNV=? AND NgayCong IN (?,?) ORDER BY ThoiDiem DESC,MaSuKien DESC""", (manv, previous_day, work_date),
        )[1]
        if latest and latest[0][1] == "in":
            return latest[0][0]
        if action == "in" and (latest or event_assignment(db, manv, work_date, occurred_at, action) is not None):
            return work_date
    return previous_day if within_night else work_date


_ATTENDANCE_DAY_LOCK = """
    DECLARE @lock_result INT,
        @resource NVARCHAR(255)=CONCAT(N'attendance:',@employee_id,N':',CONVERT(NVARCHAR(10),@work_date,23));
    EXEC @lock_result=sys.sp_getapplock
        @Resource=@resource,
        @LockMode='Exclusive',@LockOwner='Transaction',@LockTimeout=5000,@DbPrincipal='public';
    IF @lock_result<0 THROW 51010,'Attendance record is busy.',1;
"""


def _lock_attendance_day(database, employee_id, work_date):
    database.execute(
        "SET NOCOUNT ON; SET XACT_ABORT ON; IF @@TRANCOUNT=0 BEGIN TRAN; DECLARE @employee_id INT=?, @work_date DATE=?;"
        + _ATTENDANCE_DAY_LOCK, (employee_id, work_date),
    )


def _record_attendance_cycle(
    manv, work_date, action, source, result, actor, detail=None, similarity=None, occurred_at=None
):
    """Atomically append an in/out event and update the compatible daily summary."""
    occurred_at = occurred_at or now_vietnam()
    sql = """
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    DECLARE @action NVARCHAR(20)=?, @employee_id INT=?, @work_date DATE=?,
            @event_at DATETIME2=?, @source NVARCHAR(20)=?,
            @result NVARCHAR(30)=?, @similarity DECIMAL(7,5)=?,
            @actor NVARCHAR(50)=?, @detail NVARCHAR(500)=?, @assignment BIGINT=?, @attendance_id INT,
            @last_action NVARCHAR(20), @last_assignment BIGINT;
    SELECT TOP (1) @last_action=LoaiSuKien,@last_assignment=MaPhanCa
      FROM ChamCongSuKienHieuLuc
     WHERE MaNV=@employee_id AND NgayCong=@work_date
     ORDER BY ThoiDiem DESC,MaSuKien DESC;
    IF @action=N'in' AND @last_action=N'in' THROW 51011,'An in event is already open.',1;
    IF @action=N'out' AND ISNULL(@last_action,N'')<>N'in' THROW 51012,'There is no open in event.',1;
    SELECT @attendance_id=MaCC FROM ChamCong WITH (UPDLOCK,HOLDLOCK)
     WHERE MaNV=@employee_id AND Ngay=@work_date;
    IF @attendance_id IS NULL
        INSERT INTO ChamCong(MaNV,Ngay) VALUES(@employee_id,@work_date);
    SELECT @attendance_id=MaCC FROM ChamCong WHERE MaNV=@employee_id AND Ngay=@work_date;
    INSERT INTO ChamCongSuKien(MaNV,NgayCong,MaCC,ThoiDiem,LoaiSuKien,Nguon,KetQua,Similarity,NguoiThucHien,ChiTiet,MaPhanCa)
    VALUES(@employee_id,@work_date,@attendance_id,@event_at,@action,@source,@result,@similarity,@actor,@detail,
           CASE WHEN @action=N'out' THEN @last_assignment ELSE @assignment END);
    INSERT INTO NhatKyChamCong(MaCC,MaNV,Nguon,ThaoTac,KetQua,Similarity,NguoiThucHien,ChiTiet)
    VALUES(@attendance_id,@employee_id,@source,@action,@result,@similarity,@actor,@detail);
    """
    try:
        with db.transaction() as tx:
            _lock_attendance_day(tx, manv, work_date)
            assignment = event_assignment(tx, manv, work_date, occurred_at, action) if action == 'in' else None
            tx.execute(sql, (
                action,
                manv,
                work_date,
                occurred_at,
                source,
                result,
                similarity,
                actor,
                (detail or "")[:500],
                assignment,
            ))
            _sync_attendance_day(tx, manv, work_date)
    except Exception as error:
        message = str(error)
        if "51010" in message:
            raise ValueError("Đang ghi nhận chấm công khác cho ngày này. Hãy thử lại.") from error
        if "51011" in message:
            raise ValueError("Chưa chấm ra khỏi lượt làm trước đó.") from error
        if "51012" in message:
            raise ValueError("Cần chấm vào trước khi chấm ra.") from error
        raise

def _attendance_intervals(employee_id, start_at, end_at):
    rows = db.query(
        """WITH Paired AS (
            SELECT ThoiDiem,LoaiSuKien,
                LEAD(LoaiSuKien) OVER(PARTITION BY NgayCong,MaPhanCa ORDER BY ThoiDiem,MaSuKien) AS NextType,
                LEAD(ThoiDiem) OVER(PARTITION BY NgayCong,MaPhanCa ORDER BY ThoiDiem,MaSuKien) AS NextTime
            FROM ChamCongSuKienHieuLuc WHERE MaNV=? AND ThoiDiem BETWEEN ? AND ?
        )
        SELECT ThoiDiem,NextTime FROM Paired WHERE LoaiSuKien=N'in' AND NextType=N'out'""",
        (employee_id, start_at - timedelta(days=1), end_at + timedelta(days=1)),
    )[1]
    return rows

def _observed_overtime_hours(employee_id, start_at, end_at):
    clipped = [
        (max(start, start_at), min(end, end_at))
        for start, end in _attendance_intervals(employee_id, start_at, end_at)
        if min(end, end_at) > max(start, start_at)
    ]
    worked = exclude_daily_breaks(
        clipped, config.GIO_NGHI_TRUA_BAT_DAU, config.GIO_NGHI_TRUA_KET_THUC
    )
    seconds = sum((end - start).total_seconds() for start, end in worked)
    return round(seconds / 3600, 2)


def _sync_attendance_day(database, employee, day, *, status=None):
    shifts = assigned_shifts(database, employee, day)
    punches = day_punches(database, employee, day)
    planned = shifts or [default_shift(day)]
    groups = group_punches(planned, punches)
    late = early = 0
    for key, start, end, grace, _ in planned:
        entries = groups.get(key, [])
        entered = next((p[1] for p in entries if p[2] == 'in'), None)
        exited = next((p[1] for p in reversed(entries) if p[2] == 'out'), None)
        shift_late, shift_early = shift_deviations(day, start, end, entered, exited, grace)
        late += shift_late or 0
        if entries and entries[-1][2] == 'out':
            early += shift_early or 0
    intervals = [interval for events in groups.values() for interval in punch_intervals(events)]
    worked = exclude_daily_breaks(
        merge_intervals(intervals), config.GIO_NGHI_TRUA_BAT_DAU, config.GIO_NGHI_TRUA_KET_THUC,
    )
    minutes = round(sum((end - start).total_seconds() for start, end in worked) / 60)
    first_in = next((p[1].time() for p in punches if p[2] == 'in'), None)
    last_out = next((p[1].time() for p in reversed(punches) if p[2] == 'out'), None)
    if any(events[-1][2] == 'in' for events in groups.values()):
        last_out = None
    status = status or ('Đi muộn' if late else 'Đi làm')
    database.execute("""UPDATE ChamCong SET GioVao=?,GioRa=?,SoPhutLamViec=?,SoPhutMuon=?,SoPhutVeSom=?,TrangThai=?
        WHERE MaNV=? AND Ngay=?""", (first_in,last_out,minutes,late,early,status,employee,day))
    return minutes


def valid_face_csrf():
    token = request.headers.get("X-Face-CSRF", "")
    return bool(token) and hmac.compare_digest(token, session.get("face_csrf", ""))


def face_payload(*, require_embedding=True):
    if not valid_face_csrf():
        return None, (jsonify(error="Phiên làm việc hết hạn. Hãy tải lại trang."), 400)
    if request.content_length and request.content_length > 65536:
        return None, (jsonify(error="Dữ liệu quét quá lớn. Hãy thử lại."), 413)
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return None, (jsonify(error="Dữ liệu quét không hợp lệ. Hãy thử lại."), 400)
    if not require_embedding:
        return data, None
    embedding = data.get("embedding")
    if (
        not isinstance(embedding, list)
        or len(embedding) != 1024
        or any(
            isinstance(v, bool)
            or not isinstance(v, (int, float))
            or not math.isfinite(v)
            or abs(v) > 10
            for v in embedding
        )
    ):
        return None, (jsonify(error="Mẫu khuôn mặt không hợp lệ. Hãy quét lại."), 400)
    return data, None

def face_employee_id(data):
    if session.get("user", {}).get("role") == "QuanTri":
        raise ValueError("Chấm công bằng khuôn mặt chỉ dành cho tài khoản nhân viên.")
    try:
        manv = int(session["user"].get("manv") or 0)
    except (TypeError, ValueError):
        manv = 0
    if not manv:
        raise ValueError("Tài khoản chưa gắn với nhân viên nào hoặc chưa chọn nhân viên.")
    if not db.scalar(
        "SELECT COUNT(*) FROM NhanVien WHERE MaNV=? AND TrangThai=N'Đang làm'", (manv,)
    ):
        raise ValueError("Nhân viên không tồn tại hoặc đã nghỉ việc.")
    return manv


FACE_MATCH_THRESHOLD = config.FACE_MATCH_THRESHOLD


def _parse_optional_shift_time(value):
    value = (value or "").strip()
    return datetime.strptime(value, "%H:%M").time() if value else None

def _validate_employee_shift_assignment(
    employee_id, work_date, start, end, overnight, exclude_ids=(), *, database=db
):
    if start == end or (end < start) != bool(overnight):
        raise ValueError("Giờ bắt đầu/kết thúc của ca không hợp lệ.")
    rows = database.query(
        "SELECT p.MaPhanCa,p.Ngay,COALESCE(p.GioBatDauOverride,c.GioBatDau),COALESCE(p.GioKetThucOverride,c.GioKetThuc),CASE WHEN p.GioBatDauOverride IS NOT NULL OR p.GioKetThucOverride IS NOT NULL THEN CASE WHEN COALESCE(p.GioKetThucOverride,c.GioKetThuc)<COALESCE(p.GioBatDauOverride,c.GioBatDau) THEN 1 ELSE 0 END ELSE c.QuaDem END FROM PhanCaNhanVien p JOIN CaLamViec c ON c.MaCa=p.MaCa WHERE p.MaNV=? AND p.Ngay BETWEEN DATEADD(day,-1,?) AND DATEADD(day,1,?)",
        (employee_id, work_date, work_date),
    )[1]
    start_min = start.hour * 60 + start.minute
    end_min = end.hour * 60 + end.minute + (1440 if overnight else 0)
    excluded = {int(value) for value in exclude_ids}
    for assignment_id, old_day, old_start, old_end, old_overnight in rows:
        if int(assignment_id) in excluded:
            continue
        offset = (old_day - work_date).days * 1440
        old_start_min = offset + old_start.hour * 60 + old_start.minute
        old_end_min = offset + old_end.hour * 60 + old_end.minute + (1440 if old_overnight else 0)
        if max(start_min, old_start_min) < min(end_min, old_end_min):
            raise ValueError("Ca bị trùng giờ với một ca đã phân cho nhân viên.")
