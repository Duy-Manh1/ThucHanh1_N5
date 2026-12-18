"""Công thức tính lương tháng.

Tổng lương hiện tại = Lương cơ bản
                + Thưởng chuyên cần (đi làm >= CHUYEN_CAN_SO_NGAY ngày -> + CHUYEN_CAN_TY_LE x lương cơ bản)
                + Tiền tăng ca
                - Ghi nhận đi muộn; mặc định không tự khấu trừ lương
                - Trừ nghỉ không phép (mỗi ngày trừ NGHI_KP_TRU_NGAY ngày lương)
Ngày lương = Lương cơ bản / CONG_CHUAN.
Mọi tham số chỉnh trong config.py.
Tổng hợp công, tính tiền, duyệt kỳ và áp dụng chính sách tháng được tách thành các hàm riêng.
"""

import calendar
import json
from datetime import date, datetime, time, timedelta

import config
from database.reporting_history import PAYROLL_DEPARTMENT_SOURCE
from services.attendance.work_schedule import month_start, scheduled_on, weekly_days_at


def _to_date(v):
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def _to_time(v):
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.time()
    if isinstance(v, time):
        return v
    try:
        p = [int(x) for x in str(v).split(".")[0].split(":")]
        return time(p[0], p[1] if len(p) > 1 else 0)
    except (ValueError, IndexError):
        return None


def _hm(t):
    return t.hour * 60 + t.minute


def summarize_attendance(
    ngay_vao,
    cham_cong,
    nghi_phep,
    year,
    month,
    today=None,
    work_weekdays=None,
    scheduled_shifts=None,
    holidays=None,
    employment_periods=None,
    weekly_schedule=None,
):
    """Tổng hợp công theo ca được phân, lịch tuần cá nhân hoặc lịch mặc định."""
    today = today or date.today()
    first = date(year, month, 1)
    last = date(year, month, calendar.monthrange(year, month)[1])
    present, excused, so_muon, phut_tc = set(), set(), 0, 0
    gio_vao_chuan = _hm(_to_time(config.GIO_VAO_CHUAN))
    gio_ra_chuan = _hm(_to_time(config.GIO_RA_CHUAN))
    work_weekdays = set(work_weekdays) if work_weekdays is not None else None
    scheduled_shifts = scheduled_shifts or {}
    roster_months = {month_start(day) for day in scheduled_shifts}
    holidays = set(holidays or ())
    employed_days = None
    if employment_periods is not None:
        days = (first + timedelta(days=offset) for offset in range((last - first).days + 1))
        employed_days = {
            day for day in days if any(
                start <= day and (end is None or day < end) for start, end in employment_periods
            )
        }

    for ngay, gio_vao, gio_ra, trang_thai in cham_cong:
        d = _to_date(ngay)
        if d is None or (employed_days is not None and d not in employed_days):
            continue
        if trang_thai == "Nghỉ phép":
            excused.add(d)
            continue
        if trang_thai in ("Nghỉ", "Nghỉ không phép"):
            continue
        tv, tr = _to_time(gio_vao), _to_time(gio_ra)
        if tv is None and tr is None:
            continue
        present.add(d)
        shifts = scheduled_shifts.get(d, ())
        if shifts and tv:
            start_time, grace_minutes = min(
                shifts, key=lambda item: _hm(_to_time(item[0]) or time.min)
            )
            shift_threshold = (_hm(_to_time(start_time)) + int(grace_minutes or 0)) % 1440
            is_late = _hm(tv) > shift_threshold
        else:
            is_late = bool(tv and _hm(tv) > gio_vao_chuan)
        if trang_thai == "Đi muộn" or is_late:
            so_muon += 1
        if tr and _hm(tr) > gio_ra_chuan:
            phut_tc += _hm(tr) - gio_ra_chuan

    for tu, den in nghi_phep:
        tu, den = _to_date(tu), _to_date(den)
        if tu and den:
            d = max(tu, first)
            while d <= min(den, last):
                excused.add(d)
                d += timedelta(days=1)

    start = max(first, _to_date(ngay_vao) or first)
    end = last if last < today else today - timedelta(days=1)
    nghi_kp, d = 0, start
    while d <= end:
        weekdays = weekly_days_at(weekly_schedule, d) if weekly_schedule is not None else work_weekdays
        expected_workday = scheduled_on(d, scheduled_shifts, weekdays, roster_months)
        if (expected_workday and (employed_days is None or d in employed_days)
                and d not in holidays and d not in present and d not in excused):
            nghi_kp += 1
        d += timedelta(days=1)

    return {
        "ngay_di_lam": len(present),
        "gio_tang_ca": round(phut_tc / 60, 2),
        "so_lan_muon": so_muon,
        "so_ngay_nghi_kp": nghi_kp,
    }


def summarize_attendance_intervals(database, year, month):
    """Return validated in/out intervals by employee for the selected month."""
    first = date(year, month, 1)
    rows = database.query(
        """WITH EffectiveEvents AS (
               SELECT e.MaNV,e.NgayCong,e.MaPhanCa,e.MaSuKien,e.ThoiDiem,e.LoaiSuKien
               FROM ChamCongSuKienHieuLuc e
               JOIN ChamCong c ON c.MaNV=e.MaNV AND c.Ngay=e.NgayCong
               WHERE e.NgayCong>=? AND e.NgayCong<DATEADD(month,1,?)
                 AND c.TrangThai IN (N'Đi làm',N'Đi muộn')
                  AND EXISTS(SELECT 1 FROM DotLamViec p WHERE p.MaNV=e.MaNV
                      AND p.TuNgay<=e.NgayCong AND (p.DenNgay IS NULL OR p.DenNgay>e.NgayCong))
           ), OrderedEvents AS (
               SELECT MaNV,NgayCong,LoaiSuKien,ThoiDiem,
                   LEAD(LoaiSuKien) OVER(PARTITION BY MaNV,NgayCong,MaPhanCa ORDER BY ThoiDiem,MaSuKien) AS NextType,
                   LEAD(ThoiDiem) OVER(PARTITION BY MaNV,NgayCong,MaPhanCa ORDER BY ThoiDiem,MaSuKien) AS NextTime
               FROM EffectiveEvents
           )
           SELECT MaNV,ThoiDiem,NextTime FROM OrderedEvents
           WHERE LoaiSuKien=N'in' AND NextType=N'out' AND NextTime>=ThoiDiem""",
        (first, first),
    )[1]
    intervals = {}
    for employee_id, start, end in rows:
        intervals.setdefault(int(employee_id), []).append((start, end))
    return intervals


def calculate_payroll(
    base_salary,
    days,
    overtime_hours,
    late_count,
    unpaid_days,
    bonus_rate,
    overtime_factor,
    extra_bonus=0,
    standard_workdays=None,
    hours_per_workday=None,
    attendance_bonus_min_days=None,
    overtime_pay_override=None,
    night_premium=0,
):
    """Tính các khoản lương từ số liệu công đã tổng hợp và chính sách kỳ lương."""
    if standard_workdays is None:
        standard_workdays = config.CONG_CHUAN
    if hours_per_workday is None:
        hours_per_workday = config.GIO_LAM_NGAY
    if attendance_bonus_min_days is None:
        attendance_bonus_min_days = config.CHUYEN_CAN_SO_NGAY
    daily = float(base_salary or 0) / standard_workdays
    attendance_bonus = (
        round(float(base_salary or 0) * bonus_rate)
        if (days or 0) >= attendance_bonus_min_days
        else 0
    )
    overtime_pay = (
        round(float(overtime_hours or 0) * daily / hours_per_workday * overtime_factor)
        if overtime_pay_override is None
        else round(float(overtime_pay_override))
    ) + round(float(night_premium or 0))
    late_deduction = round((late_count or 0) * config.MUON_TRU_NGAY * daily)
    unpaid_deduction = round((unpaid_days or 0) * config.NGHI_KP_TRU_NGAY * daily)
    deductions = late_deduction + unpaid_deduction
    total = max(
        0,
        round(float(base_salary or 0))
        + attendance_bonus
        + overtime_pay
        + float(extra_bonus or 0)
        - deductions,
    )
    return (
        attendance_bonus,
        overtime_pay,
        late_deduction,
        unpaid_deduction,
        deductions,
        total,
    )


def get_period_status(database, year, month):
    rows = database.query("SELECT TrangThai FROM LuongKy WHERE Nam=? AND Thang=?", (year, month))[1]
    return rows[0][0] if rows else "Nháp"


def _check_payroll_finalization(tx, year, month, required_state):
    _, rows = tx.query(
        "SELECT TrangThai,TinhLuc FROM LuongKy WITH (UPDLOCK,HOLDLOCK) WHERE Nam=? AND Thang=?",
        (year, month),
    )
    if required_state == "Đã duyệt" and rows and rows[0][0] == required_state and rows[0][1] is None:
        raise ValueError("Dữ liệu nguồn đã thay đổi. Hãy mở lại kỳ lương, tính lại và phê duyệt trước khi khóa.")
    if not rows or rows[0][0] != required_state or rows[0][1] is None:
        if required_state == "Nháp":
            raise ValueError("Hãy tính lại kỳ lương nháp trước khi phê duyệt.")
        raise ValueError("Chỉ có thể khóa kỳ lương đã tính và đã duyệt.")
    ready = tx.scalar("""
        WITH CurrentPolicy AS (
            SELECT TOP (1) MaChinhSach FROM PayrollPolicyVersion
            WHERE TrangThai=N'Đã duyệt' AND NgayHieuLuc<=DATEFROMPARTS(?,?,1)
            ORDER BY NgayHieuLuc DESC,MaChinhSach DESC
        )
        SELECT CASE WHEN EXISTS(SELECT 1 FROM Luong WHERE Nam=? AND Thang=?)
            AND NOT EXISTS(
                SELECT 1 FROM Luong l WHERE l.Nam=? AND l.Thang=?
                AND NOT EXISTS(
                    SELECT 1 FROM PayrollResultSnapshot s JOIN CurrentPolicy p ON p.MaChinhSach=s.MaChinhSach
                    WHERE s.MaLuong=l.MaLuong
                )
            ) THEN 1 ELSE 0 END
    """, (year, month, year, month, year, month))
    if not ready:
        raise ValueError("Hãy tính lại toàn bộ kỳ bằng chính sách lương đã duyệt trước khi duyệt hoặc khóa.")
    if tx.scalar("""SELECT COUNT(*) FROM DotLamViec e
        WHERE e.TuNgay<DATEADD(month,1,DATEFROMPARTS(?,?,1))
          AND (e.DenNgay IS NULL OR e.DenNgay>DATEFROMPARTS(?,?,1))
          AND NOT EXISTS(SELECT 1 FROM Luong l WHERE l.MaNV=e.MaNV AND l.Nam=? AND l.Thang=?)""",
        (year, month, year, month, year, month)):
        raise ValueError("Kỳ còn thiếu phiếu lương cho nhân viên thuộc kỳ. Hãy tính lại trước khi duyệt hoặc khóa.")
    if tx.scalar("""SELECT COUNT(*) FROM KPI_Danhgia e
        WHERE e.TrangThai=N'Đã xác nhận' AND e.TienThuong>0
          AND e.DenNgay>=DATEFROMPARTS(?,?,1) AND e.DenNgay<DATEADD(month,1,DATEFROMPARTS(?,?,1))
          AND NOT EXISTS(SELECT 1 FROM PayrollItem p WHERE p.KPIReviewId=e.MaDanhGia
              AND p.MaNV=e.MaNV AND p.Nam=? AND p.Thang=? AND p.SoTien=e.TienThuong)""",
        (year, month, year, month, year, month)):
        raise ValueError("Có thưởng KPI chưa khớp bảng lương. Hãy đối soát tại mục KPI & thưởng trước khi tiếp tục.")


def approve_period(database, year, month, username, reason):
    with database.transaction() as tx:
        _check_payroll_finalization(tx, year, month, "Nháp")
        tx.execute(
            "UPDATE LuongKy SET TrangThai=N'Đã duyệt',DuyetLuc=SYSUTCDATETIME(),DuyetBoi=? WHERE Nam=? AND Thang=?",
            (username, year, month),
        )
        tx.execute(
            """INSERT INTO NhatKyLuong(MaNV,Thang,Nam,HanhDong,GiaTriCu,GiaTriMoi,LyDo,NguoiThucHien)
               VALUES(NULL,?,?,N'Phê duyệt kỳ lương',N'Nháp',N'Đã duyệt',?,?)""",
            (month, year, reason, username),
        )


def lock_period(database, year, month, username, reason):
    with database.transaction() as tx:
        _check_payroll_finalization(tx, year, month, "Đã duyệt")
        if tx.scalar("""SELECT COUNT(*) FROM PayrollItem p WHERE p.Nam=? AND p.Thang=?
                     AND NOT EXISTS (SELECT 1 FROM XacNhanKhoanLuong a WHERE a.MaKhoan=p.MaKhoan)""", (year, month)):
            raise ValueError("Hãy xác nhận các khoản điều chỉnh trong màn hình Đối soát trước khi khóa kỳ.")
        tx.execute(
            "UPDATE LuongKy SET TrangThai=N'Đã khóa',KhoaLuc=SYSUTCDATETIME(),KhoaBoi=? WHERE Nam=? AND Thang=?",
            (username, year, month),
        )
        tx.execute(
            f"""UPDATE l SET MaPBKyLuong=historical_department.MaPB,DaChotPhongBan=1
                FROM Luong l {PAYROLL_DEPARTMENT_SOURCE} WHERE l.Nam=? AND l.Thang=?""",
            (year, month),
        )
        tx.execute(
            """INSERT INTO NhatKyLuong(MaNV,Thang,Nam,HanhDong,GiaTriCu,GiaTriMoi,LyDo,NguoiThucHien)
               VALUES(NULL,?,?,N'Khóa kỳ lương',N'Đã duyệt',N'Đã khóa',?,?)""",
            (month, year, reason, username),
        )


def apply_month_rules(
    database, year, month, bonus_rate, overtime_factor, old_rules, reason, username
):
    rows = database.query(
        "SELECT MaNV,LuongCB,NgayCong,GioTangCa,SoLanMuon,SoNgayNghiKP,ISNULL(ThuongThem,0),TienTangCa FROM Luong WHERE Nam=? AND Thang=?",
        (year, month),
    )[1]
    updates = []
    for manv, base_salary, days, overtime_hours, late_count, unpaid_days, extra_bonus, overtime_pay in rows:
        bonus, overtime, late, unpaid, deductions, total = calculate_payroll(
            base_salary,
            days,
            overtime_hours,
            late_count,
            unpaid_days,
            bonus_rate,
            overtime_factor,
            extra_bonus,
            overtime_pay_override=overtime_pay,
        )
        updates.append(
            (bonus, overtime, bonus + overtime, late, unpaid, deductions, total, manv, month, year)
        )
    database.execute_batches(
        [
            (
                "IF NOT EXISTS(SELECT 1 FROM LuongKy WITH(UPDLOCK,HOLDLOCK) WHERE Nam=? AND Thang=?) INSERT INTO LuongKy(Nam,Thang,TrangThai) VALUES(?, ?, N'Nháp')",
                [(year, month, year, month)],
            ),
            (
                "IF EXISTS(SELECT 1 FROM LuongCauHinhThang WHERE Nam=? AND Thang=?) UPDATE LuongCauHinhThang SET TyLeThuongCC=?,HeSoTangCa=? WHERE Nam=? AND Thang=? ELSE INSERT INTO LuongCauHinhThang(Nam,Thang,TyLeThuongCC,HeSoTangCa) VALUES(?,?,?,?)",
                [
                    (
                        year,
                        month,
                        bonus_rate,
                        overtime_factor,
                        year,
                        month,
                        year,
                        month,
                        bonus_rate,
                        overtime_factor,
                    )
                ],
            ),
            (
                "UPDATE Luong SET ThuongCC=?,TienTangCa=?,PhuCap=?,TruMuon=?,TruNghiKP=?,KhauTru=?,TongLuong=? WHERE MaNV=? AND Thang=? AND Nam=?",
                updates,
            ),
            (
                "INSERT INTO NhatKyLuong(MaNV,Thang,Nam,HanhDong,GiaTriCu,GiaTriMoi,LyDo,NguoiThucHien) VALUES(NULL,?,?,N'Điều chỉnh chung tháng',?,?,?,?)",
                [
                    (
                        month,
                        year,
                        json.dumps(old_rules, ensure_ascii=False),
                        json.dumps(
                            {"TyLeThuongCC": bonus_rate * 100, "HeSoTangCa": overtime_factor},
                            ensure_ascii=False,
                        ),
                        reason,
                        username,
                    )
                ],
            ),
            (
                "UPDATE LuongKy SET TinhBoi=?,PhienBan=PhienBan+1 WHERE Nam=? AND Thang=? AND TrangThai=N'Nháp'; IF @@ROWCOUNT<>1 THROW 50005,'Kỳ lương không còn ở trạng thái nháp.',1",
                [(username, year, month)],
            ),
        ]
    )


def reopen_period(database, year, month, username, reason):
    database.execute(
        """SET NOCOUNT ON; SET XACT_ABORT ON; BEGIN TRAN;
        DECLARE @previous TABLE (TrangThai nvarchar(20));
        UPDATE LuongKy SET TrangThai=N'Nháp',TinhLuc=NULL,TinhBoi=NULL,
            DuyetLuc=NULL,DuyetBoi=NULL,KhoaLuc=NULL,KhoaBoi=NULL,PhienBan=PhienBan+1
        OUTPUT deleted.TrangThai INTO @previous
        WHERE Nam=? AND Thang=? AND TrangThai IN (N'Đã duyệt',N'Đã khóa');
        IF @@ROWCOUNT<>1 THROW 50003,'Chỉ có thể mở lại kỳ lương đã duyệt hoặc khóa.',1;
        INSERT INTO NhatKyLuong(MaNV,Thang,Nam,HanhDong,GiaTriCu,GiaTriMoi,LyDo,NguoiThucHien)
            SELECT NULL,?,?,N'Mở lại kỳ lương',TrangThai,N'Nháp',?,? FROM @previous;
        COMMIT;""", (year, month, month, year, reason, username),
    )


def touch_period(database, year, month, username):
    database.execute(
        "UPDATE LuongKy SET TinhBoi=?,PhienBan=PhienBan+1 WHERE Nam=? AND Thang=? AND TrangThai=N'Nháp'",
        (username, year, month),
    )


def invalidate_period(database, year, month, username):
    """Mark a draft calculation stale after a source input or policy changes."""
    database.execute(
        "UPDATE LuongKy SET TinhLuc=NULL,TinhBoi=?,PhienBan=PhienBan+1 WHERE Nam=? AND Thang=? AND TrangThai=N'Nháp'",
        (username, year, month),
    )


def lock_draft_period(database, year, month):
    """Hold the period lock until its caller's transaction ends."""
    row = database.query(
        "SELECT TrangThai,PhienBan FROM LuongKy WITH (UPDLOCK,HOLDLOCK) WHERE Nam=? AND Thang=?",
        (year, month),
    )[1]
    if not row:
        database.execute("INSERT INTO LuongKy(Nam,Thang) VALUES(?,?)", (year, month))
        return 0
    status, version = row[0]
    if status != "Nháp":
        raise ValueError("Kỳ lương đã được duyệt hoặc khóa; không thể thay đổi.")
    return version


def save_payroll_calculation(
    database, year, month, username, expected_version, updates, inserts, policy, snapshots, *, obsolete=(),
):
    with database.transaction() as tx:
        version = lock_draft_period(tx, year, month)
        if version != expected_version:
            raise ValueError("Kỳ lương vừa thay đổi. Hãy tính lại để lấy dữ liệu mới nhất.")
        if obsolete:
            tx.execute_batches([(
                """SET NOCOUNT ON;
                   DELETE l FROM Luong l
                   WHERE l.MaNV=? AND l.Nam=? AND l.Thang=?
                     AND l.LuongDieuChinh IS NULL AND ISNULL(l.ThuongThem,0)=0
                     AND NOT EXISTS(SELECT 1 FROM PayrollItem i WHERE i.MaNV=l.MaNV AND i.Nam=l.Nam AND i.Thang=l.Thang);
                   IF @@ROWCOUNT<>1 THROW 50014,'Obsolete payroll line needs reconciliation.',1;
                   INSERT INTO NhatKyLuong(MaNV,Nam,Thang,HanhDong,LyDo,NguoiThucHien)
                   VALUES(?,?,?,N'Loại dòng khỏi bản tính',N'Không thuộc đợt làm việc trong kỳ',?);""",
                [(employee, year, month, employee, year, month, username) for employee in obsolete],
            )])
        tx.execute_batches([
            (
                """UPDATE Luong SET NgayCong=?,LuongCB=?,PhuCap=?,KhauTru=?,TongLuong=?,
                   ThuongCC=?,GioTangCa=?,TienTangCa=?,SoLanMuon=?,TruMuon=?,SoNgayNghiKP=?,
                   TruNghiKP=?,GioGhiNhan=?,ThueTNCN=?,BHXH_NLD=?,BHYT_NLD=?,BHTN_NLD=?,
                   BHXHDN=?,BHYTDN=?,BHTNDN=?,BH_TNLDBNN_DN=?,LuongThucLinh=?
                   WHERE MaNV=? AND Thang=? AND Nam=?""",
                updates,
            ),
            (
                """INSERT INTO Luong(NgayCong,LuongCB,PhuCap,KhauTru,TongLuong,ThuongCC,
                   GioTangCa,TienTangCa,SoLanMuon,TruMuon,SoNgayNghiKP,TruNghiKP,GioGhiNhan,
                   ThueTNCN,BHXH_NLD,BHYT_NLD,BHTN_NLD,BHXHDN,BHYTDN,BHTNDN,BH_TNLDBNN_DN,
                   LuongThucLinh,MaNV,Thang,Nam)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                inserts,
            ),
        ])
        if snapshots:
            line_ids = dict(tx.query(
                "SELECT MaNV,MaLuong FROM Luong WHERE Nam=? AND Thang=?", (year, month)
            )[1])
            snapshot_rows = []
            for employee_id, inputs_json, result_json in snapshots:
                line_id = line_ids[employee_id]
                values = (policy[0], policy[3], inputs_json, result_json, line_id)
                snapshot_rows.append((line_id, *values, *values))
            tx.execute_batches([
                (
                    """IF EXISTS(SELECT 1 FROM PayrollResultSnapshot WHERE MaLuong=?)
                       UPDATE PayrollResultSnapshot SET MaChinhSach=?,QuyTacJson=?,
                         DuLieuDauVaoJson=?,ChiTietTinhJson=?,TaoLuc=SYSUTCDATETIME() WHERE MaLuong=?
                       ELSE INSERT INTO PayrollResultSnapshot
                         (MaChinhSach,QuyTacJson,DuLieuDauVaoJson,ChiTietTinhJson,MaLuong)
                         VALUES(?,?,?,?,?)""",
                    snapshot_rows,
                )
            ])
        elif not policy and updates:
            tx.execute(
                """DELETE s FROM PayrollResultSnapshot s JOIN Luong l ON l.MaLuong=s.MaLuong
                   WHERE l.Nam=? AND l.Thang=?""", (year, month),
            )
        tx.execute(
            """UPDATE LuongKy SET TinhLuc=SYSUTCDATETIME(),TinhBoi=?,PhienBan=PhienBan+1
               WHERE Nam=? AND Thang=?""",
            (username, year, month),
        )
