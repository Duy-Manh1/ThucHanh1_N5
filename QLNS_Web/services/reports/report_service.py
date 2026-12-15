from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP
from itertools import groupby

import config
from database import db
from database.reporting_history import department_at
from services.attendance.shift_events import group_punches, punch_intervals, shift_deviations
from services.attendance.attendance_service import now_vietnam, today_vietnam
from services.attendance.work_schedule import expected_days_cte
from services.attendance.leave_service import EFFECTIVE_LEAVE_SQL
from services.contract_status_service import sync_contract_statuses
from services.payroll.payroll_engine import exclude_daily_breaks, merge_intervals
from utils.app_catalog import ATTENDANCE_PROGRESS_SQL, REPORTS


def _hr_dashboard_summary():
    today = today_vietnam()
    sync_contract_statuses(today=today)
    columns, rows = db.query(
        """SELECT
            (SELECT COUNT(*) FROM NhanVien WHERE TrangThai=N'Đang làm') AS staff,
            (SELECT COUNT(*) FROM PhongBan) AS departments,
            (SELECT COUNT(*) FROM HopDong WHERE TrangThai IN (N'Còn hiệu lực',N'Đã ký') AND NgayBatDau<=? AND (NgayKetThuc IS NULL OR NgayKetThuc>=?)) AS contracts,
            (SELECT COUNT(*) FROM NghiPhep WHERE TrangThai LIKE N'Chờ%') AS leaves""",
        (today, today),
    )
    return dict(zip(columns, rows[0])) if rows else {}

_EMPLOYER_COST = (
    "l.TongLuong+ISNULL(l.BHXHDN,0)+ISNULL(l.BHYTDN,0)+"
    "ISNULL(l.BHTNDN,0)+ISNULL(l.BH_TNLDBNN_DN,0)"
)
_PAYROLL_ITEMS_JOIN = """LEFT JOIN (
    SELECT MaNV,Nam,Thang,SUM(SoTien) AS KhoanCongThem
    FROM PayrollItem WHERE Loai=N'earning' GROUP BY MaNV,Nam,Thang
) pi ON pi.MaNV=l.MaNV AND pi.Nam=l.Nam AND pi.Thang=l.Thang"""
_PAYROLL_EXTRA = "SUM(ISNULL(l.ThuongCC,0)+ISNULL(l.ThuongThem,0)+ISNULL(pi.KhoanCongThem,0))"
_PAYROLL_SNAPSHOT_JOIN = "LEFT JOIN PayrollResultSnapshot s ON s.MaLuong=l.MaLuong"


def _sum_calculated_payroll(expression):
    return f"CASE WHEN COUNT(l.MaLuong)=COUNT(s.MaLuong) THEN SUM({expression}) END"


def _payroll_report_query(name, year, month, department):
    department_filter = " AND l.MaPBKyLuong=?" if department is not None else ""
    params = (year, month) + ((department,) if department is not None else ())
    source = "FROM Luong l JOIN LuongKy k ON k.Nam=l.Nam AND k.Thang=l.Thang " + _PAYROLL_SNAPSHOT_JOIN
    scope = "WHERE l.Nam=? AND l.Thang=? AND k.TrangThai=N'Đã khóa'" + department_filter
    cost = _sum_calculated_payroll(_EMPLOYER_COST)
    net = _sum_calculated_payroll("l.LuongThucLinh")
    if name == "Chi phí nhân sự (kỳ lương đã khóa)":
        return f"""SELECT COUNT(*) AS [Số nhân viên],{cost} AS [Chi phí nhân sự đã khóa]
            {source} {scope} HAVING COUNT(*)>0""", params
    if name == "Quỹ lương theo phòng ban":
        return f"""SELECT
            CASE WHEN l.MaPBKyLuong IS NULL THEN N'Chưa xác định phòng ban kỳ lương'
                 ELSE COALESCE(p.TenPB,CONCAT(N'Phòng ban #',l.MaPBKyLuong)) END AS [Phòng ban],
            COUNT(*) AS [Nhân viên],SUM(l.LuongCB) AS [Lương cơ bản],SUM(l.PhuCap) AS [Phụ cấp],
            {_PAYROLL_EXTRA} AS [Thưởng/khoản cộng thêm],SUM(l.TienTangCa) AS [Tiền tăng ca],
            SUM(l.TongLuong) AS [Tổng trước khấu trừ],{net} AS [Thực lĩnh],
            {cost} AS [Chi phí nhân sự]
            {source} LEFT JOIN PhongBan p ON p.MaPB=l.MaPBKyLuong {_PAYROLL_ITEMS_JOIN}
            {scope} GROUP BY l.MaPBKyLuong,p.TenPB ORDER BY SUM(l.TongLuong) DESC""", params
    if name == REPORT_PAYROLL_MIX:
        return f"""SELECT SUM(l.LuongCB) AS [Lương cơ bản],SUM(l.PhuCap) AS [Phụ cấp],
            {_PAYROLL_EXTRA} AS [Thưởng/khoản cộng thêm],SUM(l.TienTangCa) AS [Tăng ca],
            {_sum_calculated_payroll("l.TongLuong-l.LuongThucLinh")} AS [Khấu trừ],{net} AS [Thực lĩnh],
            {cost} AS [Tổng chi phí]
            {source} {_PAYROLL_ITEMS_JOIN} {scope} HAVING COUNT(*)>0""", params
    return f"""WITH Months AS (
          SELECT m.MonthOffset,DATEADD(month,-m.MonthOffset,DATEFROMPARTS(?,?,1)) AS MonthStart
          FROM (VALUES(0),(1),(2),(3),(4),(5)) m(MonthOffset)
        )
        SELECT CONVERT(char(7),m.MonthStart,126) AS [Tháng],SUM(l.TongLuong) AS [Tổng lương],
          {net} AS [Thực lĩnh],{cost} AS [Tổng chi phí],
          CASE WHEN k.Nam IS NULL THEN N'Kỳ lương chưa khóa'
               WHEN COUNT(l.MaLuong)=0 THEN N'Kỳ đã khóa, không có dòng lương trong phạm vi lọc'
               WHEN COUNT(l.MaLuong)<>COUNT(s.MaLuong) THEN N'Chưa tính đủ theo chính sách'
               ELSE N'Có dữ liệu' END AS [Tình trạng]
        FROM Months m
        LEFT JOIN LuongKy k ON k.Nam=YEAR(m.MonthStart) AND k.Thang=MONTH(m.MonthStart) AND k.TrangThai=N'Đã khóa'
        LEFT JOIN Luong l ON l.Nam=k.Nam AND l.Thang=k.Thang{department_filter}
        {_PAYROLL_SNAPSHOT_JOIN}
        GROUP BY m.MonthOffset,m.MonthStart,k.Nam ORDER BY m.MonthOffset DESC""", params


def _extended_report_query(name, year, month, department=None):
    first = date(year, month, 1)
    following = date(year + (month == 12), month % 12 + 1, 1)
    last = following - timedelta(days=1)
    if name == "Tỷ lệ vắng mặt":
        calendar, days_off = expected_days_cte()
        dept_join = department_at("d.MaNV", "d.WorkDate") if department is not None else ""
        scope = "WHERE historical_department.MaPB=?" if department is not None else ""
        sql = f"""{calendar}, Attendance AS (
            SELECT CASE WHEN cc.TrangThai IN (N'Nghỉ',N'Nghỉ phép',N'Nghỉ không phép')
                OR EXISTS(SELECT 1 FROM ({EFFECTIVE_LEAVE_SQL}) leave_days WHERE leave_days.MaNV=d.MaNV
                          AND leave_days.TuNgay<=d.WorkDate AND leave_days.DenNgay>=d.WorkDate)
                THEN 1 ELSE 0 END AS Absent
            FROM ExpectedDays d
            LEFT JOIN ChamCong cc ON cc.MaNV=d.MaNV AND cc.Ngay=d.WorkDate
            {dept_join}
            {scope}
        )
        SELECT COALESCE(SUM(Absent),0) AS [Ngày vắng có ghi nhận],
            COUNT(*) AS [Ngày phải làm],
            CAST(SUM(Absent)*100.0/NULLIF(COUNT(*),0) AS decimal(7,2)) AS [Tỷ lệ vắng mặt (%)]
        FROM Attendance OPTION(MAXRECURSION 31)"""
        params = (first, following, first, following, today_vietnam() - timedelta(days=1), *days_off)
        return sql, params + ((department,) if department is not None else ())
    if name in PAYROLL_REPORTS:
        return _payroll_report_query(name, year, month, department)
    if name in ("Biến động nhân sự", "Biến động nhân sự theo phòng ban", REPORT_TURNOVER):
        return _turnover_report_query(name, first, last, following, department)
    department_filter = " AND historical_department.MaPB=?" if department is not None else ""
    kpi_department = department_at("d.MaNV", "d.DenNgay")
    kpi_params = (first, following) + ((department,) if department is not None else ())
    if name == "KPI theo phòng ban":
        sql = f"""SELECT COALESCE(pb.TenPB,N'(Chưa xác định phòng ban)') AS [Phòng ban],COUNT(*) AS [Số đánh giá],
            CAST(AVG(d.DiemTong) AS DECIMAL(7,2)) AS [Điểm KPI trung bình],
            CAST(AVG(CASE WHEN d.TrangThai=N'Đã xác nhận' THEN 100.0 ELSE 0 END) AS DECIMAL(7,2)) AS [Tỷ lệ hoàn thành (%)],
            SUM(CASE WHEN d.TrangThai=N'Đã xác nhận' THEN ISNULL(d.TienThuong,0) ELSE 0 END) AS [Tổng thưởng KPI]
            FROM KPI_Danhgia d JOIN NhanVien n ON n.MaNV=d.MaNV
            {kpi_department} LEFT JOIN PhongBan pb ON pb.MaPB=historical_department.MaPB
            WHERE d.DenNgay>=? AND d.DenNgay<? AND d.DiemTong IS NOT NULL{department_filter} GROUP BY historical_department.MaPB,pb.TenPB ORDER BY AVG(d.DiemTong) DESC"""
        return sql, kpi_params
    if name == "KPI theo nhân viên":
        sql = f"""SELECT n.HoTen AS [Nhân viên],COALESCE(pb.TenPB,N'(Chưa xác định phòng ban)') AS [Phòng ban],
            d.Ky AS [Kỳ],d.DiemTong AS [Điểm KPI],d.TrangThai AS [Trạng thái],ISNULL(d.TienThuong,0) AS [Thưởng KPI]
            FROM KPI_Danhgia d JOIN NhanVien n ON n.MaNV=d.MaNV
            {kpi_department} LEFT JOIN PhongBan pb ON pb.MaPB=historical_department.MaPB
            WHERE d.DenNgay>=? AND d.DenNgay<? AND d.DiemTong IS NOT NULL{department_filter} ORDER BY d.DiemTong DESC,n.HoTen"""
        return sql, kpi_params
    raise ValueError("Unknown report")


def _turnover_report_query(name, first, last, following, department):
    scoped = department is not None or name == "Biến động nhân sự theo phòng ban"
    scope = "WHERE historical_department.MaPB=?" if department is not None else ""
    params = (first, last, following) + ((department,) if department is not None else ())
    department_label = "COALESCE(pb.TenPB,N'(Chưa xác định phòng ban)')"
    aggregate = f"""SELECT {department_label} AS Department,
            COUNT(CASE WHEN point.Metric=1 THEN 1 END) AS Opening,
            COUNT(CASE WHEN point.Metric=2 THEN 1 END) AS Closing,
            COUNT(CASE WHEN point.Metric=3 THEN 1 END) AS Hires,
            COUNT(CASE WHEN point.Metric=4 THEN 1 END) AS Exits
        FROM Points point
        {department_at("point.MaNV", "point.ReferenceDate")}
        LEFT JOIN PhongBan pb ON pb.MaPB=historical_department.MaPB
        {scope} GROUP BY historical_department.MaPB,pb.TenPB
    """ if scoped else """SELECT
            COUNT(CASE WHEN Metric=1 THEN 1 END) AS Opening,
            COUNT(CASE WHEN Metric=2 THEN 1 END) AS Closing,
            COUNT(CASE WHEN Metric=3 THEN 1 END) AS Hires,
            COUNT(CASE WHEN Metric=4 THEN 1 END) AS Exits
        FROM Points"""
    return f"""WITH Period AS (
            SELECT CAST(? AS date) AS FirstDay,CAST(? AS date) AS LastDay,CAST(? AS date) AS FollowingDay
        ), Points AS (
            SELECT e.MaNV,point.Metric,point.ReferenceDate
            FROM DotLamViec e CROSS JOIN Period p
            CROSS APPLY (VALUES
              (1, DATEADD(day,-1,p.FirstDay), CASE WHEN e.TuNgay<p.FirstDay
                   AND (e.DenNgay IS NULL OR e.DenNgay>=p.FirstDay) THEN 1 ELSE 0 END),
              (2, p.LastDay, CASE WHEN e.TuNgay<=p.LastDay
                   AND (e.DenNgay IS NULL OR e.DenNgay>p.LastDay) THEN 1 ELSE 0 END),
              (3, e.TuNgay, CASE WHEN e.TuNgay>=p.FirstDay AND e.TuNgay<p.FollowingDay THEN 1 ELSE 0 END),
              (4, DATEADD(day,-1,e.DenNgay), CASE WHEN e.DenNgay>=p.FirstDay AND e.DenNgay<p.FollowingDay
                   THEN 1 ELSE 0 END)
            ) point(Metric,ReferenceDate,Included)
            WHERE point.Included=1
        ), Counts AS ({aggregate})
        SELECT {"Department AS [Phòng ban]," if scoped else ""}
            Opening AS [Đầu kỳ],Closing AS [Cuối kỳ],Hires AS [Tuyển mới],Exits AS [Nghỉ việc],
            CAST((Opening+Closing)/2.0 AS decimal(18,2)) AS [Bình quân],
            CAST(Exits*200.0/NULLIF(Opening+Closing,0) AS decimal(18,2)) AS [Tỷ lệ nghỉ việc (%)]
        FROM Counts {"ORDER BY Department" if scoped else ""}""", params


_ATTENDANCE_COLUMNS = [
    "Phòng ban", "Ngày đạt", "Ngày phải làm đã kết thúc", "Tỷ lệ chuyên cần (%)",
    "Thiếu chấm công", "Lượt đi muộn", "Lượt về sớm", "Phút muộn", "Phút về sớm",
]


def _attendance_report(first, following, department, now):
    calendar, days_off = expected_days_cte()
    scope = "AND historical_department.MaPB=?" if department is not None else ""
    params = (first, following, first, following, now.date(), *days_off)
    if department is not None:
        params += (department,)
    _, source = db.query(f"""
        {calendar}
        SELECT d.MaNV,d.WorkDate,historical_department.MaPB,pb.TenPB,
            COALESCE(p.GioBatDauOverride,ca.GioBatDau),COALESCE(p.GioKetThucOverride,ca.GioKetThuc),
            ca.PhutAnHan,CASE WHEN p.GioBatDauOverride IS NOT NULL OR p.GioKetThucOverride IS NOT NULL
                  THEN CASE WHEN COALESCE(p.GioKetThucOverride,ca.GioKetThuc)<
                                 COALESCE(p.GioBatDauOverride,ca.GioBatDau) THEN 1 ELSE 0 END ELSE ca.QuaDem END,
            cc.GioVao,cc.GioRa,cc.TrangThai,cc.SoPhutLamViec,events.Punches,p.MaPhanCa
        FROM ExpectedDays d
        LEFT JOIN PhanCaNhanVien p ON p.MaNV=d.MaNV AND p.Ngay=d.WorkDate
        LEFT JOIN CaLamViec ca ON ca.MaCa=p.MaCa
        LEFT JOIN ChamCong cc ON cc.MaNV=d.MaNV AND cc.Ngay=d.WorkDate
        {department_at("d.MaNV", "d.WorkDate")}
        LEFT JOIN PhongBan pb ON pb.MaPB=historical_department.MaPB
        OUTER APPLY (
            SELECT (
                SELECT log.ThoiDiem AS stamp,log.LoaiSuKien AS action,log.MaPhanCa AS assignment
                FROM ChamCongSuKienHieuLuc log
                WHERE log.MaNV=d.MaNV AND log.NgayCong=d.WorkDate
                ORDER BY log.ThoiDiem,log.MaSuKien FOR JSON PATH
            ) AS Punches
        ) events
        WHERE NOT EXISTS(SELECT 1 FROM ({EFFECTIVE_LEAVE_SQL}) np WHERE np.MaNV=d.MaNV
                         AND np.TuNgay<=d.WorkDate AND np.DenNgay>=d.WorkDate)
          {scope}
        ORDER BY d.MaNV,d.WorkDate,p.MaPhanCa OPTION(MAXRECURSION 31)
    """, params)
    weekly_start = time.fromisoformat(config.GIO_VAO_CHUAN)
    weekly_end = time.fromisoformat(config.GIO_RA_CHUAN)
    weekly = [(weekly_start, weekly_end, 0, weekly_end < weekly_start)]
    totals = {}
    for (_, day), records in groupby(source, key=lambda row: (row[0], row[1])):
        records = list(records)
        row = records[0]
        label = row[3] or "(Chưa xác định phòng ban)"
        counts = totals.setdefault((row[2], label), [0] * 7)
        shifts = [entry[4:8] for entry in records if entry[4] is not None] or weekly
        assignment_ids = [entry[13] for entry in records if entry[4] is not None]
        events = json.loads(row[12]) if row[12] else []
        result = _attendance_day(day, shifts, row[8:12], now, events, assignment_ids=assignment_ids)
        if result is None:
            continue
        passed, missing, late, early = result
        increments = (passed, 1, missing, int(late > 0), int(early > 0), late, early)
        for index, value in enumerate(increments):
            counts[index] += value
    rows = []
    for (_, label), (passed, expected, *metrics) in sorted(totals.items(), key=lambda entry: entry[0][1]):
        rate = _percent(passed, expected)
        rows.append([label, passed, expected, rate, *metrics])
    return _ATTENDANCE_COLUMNS, rows


def _attendance_day(day, shifts, attendance, now, events=(), *, assignment_ids=None):
    ids = assignment_ids or range(1, len(shifts) + 1)
    planned = [(key, start, end, grace or 0, day) for key, (start, end, grace, _) in zip(ids, shifts)]
    ends = [datetime.combine(day + timedelta(days=bool(overnight)), end)
            for _, end, _, overnight in shifts]
    if now < max(ends):
        return None
    check_in, check_out, status, recorded_minutes = attendance
    if events:
        punches = [(index, datetime.fromisoformat(event['stamp']), event['action'], event.get('assignment'))
                   for index, event in enumerate(events)]
        grouped = group_punches(planned, [event for event in punches if event[1] <= now])
    elif len(shifts) == 1 and check_in is not None and check_out is not None:
        arrived, left = datetime.combine(day, check_in), datetime.combine(day, check_out)
        if ends[0].date() > day and left < arrived:
            left += timedelta(days=1)
        grouped = {planned[0][0]: [(0, arrived, 'in', None), (1, left, 'out', None)]} if left <= now else {}
    else:
        grouped = {}
    missing = late = early = 0
    passed = status in ('Đi làm', 'Đi muộn')
    for (key, start_time, end_time, grace, _), end in zip(planned, ends):
        punches = grouped.get(key, [])
        intervals = punch_intervals(punches)
        if not intervals or len(intervals) * 2 != len(punches):
            missing = 1
            continue
        start = datetime.combine(day, start_time)
        shift_late, shift_early = shift_deviations(day, start_time, end_time, intervals[0][0], intervals[-1][1], grace)
        late += shift_late
        early += shift_early
        in_shift = [(max(arrived, start), min(left, end)) for arrived, left in intervals if arrived < end and left > start]
        worked = _work_minutes(in_shift)
        if not events and recorded_minutes is not None and recorded_minutes > 0:
            worked = min(worked, recorded_minutes)
        grace_credit = min(grace, max(0, int((intervals[0][0] - start).total_seconds() // 60)))
        passed = passed and not shift_late and not shift_early and worked + grace_credit >= _work_minutes([(start, end)])
    return int(passed and not missing), missing, late, early


def _work_minutes(intervals):
    working = exclude_daily_breaks(
        merge_intervals(intervals), config.GIO_NGHI_TRUA_BAT_DAU, config.GIO_NGHI_TRUA_KET_THUC,
    )
    return round(sum((end - start).total_seconds() for start, end in working) / 60)


EXTENDED_REPORTS = (
    "Tỷ lệ vắng mặt",
    "Chi phí nhân sự (kỳ lương đã khóa)",
    "Quỹ lương theo phòng ban",
    "Cơ cấu quỹ lương",
    "Biến động quỹ lương 6 tháng",
    "Biến động nhân sự",
    "Biến động nhân sự theo phòng ban",
    "Tỷ lệ nghỉ việc",
    "Chuyên cần theo phòng ban",
    "KPI theo phòng ban",
    "KPI theo nhân viên",
)

REPORT_TURNOVER = "Tỷ lệ nghỉ việc"
REPORT_ATTENDANCE = "Chuyên cần theo phòng ban"
REPORT_PAYROLL_MIX = "Cơ cấu quỹ lương"
REPORT_OVERVIEW = "Tổng hợp theo phòng ban"
PAYROLL_REPORTS = frozenset((
    "Chi phí nhân sự (kỳ lương đã khóa)",
    "Quỹ lương theo phòng ban",
    REPORT_PAYROLL_MIX,
    "Biến động quỹ lương 6 tháng",
))

PERSONAL_REPORTS = (
    "Chấm công cá nhân",
    "Nghỉ phép cá nhân",
    "Lương cá nhân",
)

UNDEFINED_REPORT_VALUES = {
    "Tỷ lệ vắng mặt (%)": "Không có ngày phải làm",
    "Tỷ lệ nghỉ việc (%)": "Không tính được tỷ lệ",
    "Tỷ lệ chuyên cần (%)": "Không có ngày phải làm",
    "Thực lĩnh": "—",
    "Chi phí nhân sự": "—",
    "Chi phí nhân sự đã khóa": "—",
    "Tổng chi phí": "—",
    "Khấu trừ": "—",
    "Thuế TNCN": "—",
}

DEPARTMENT_REPORTS = PAYROLL_REPORTS | {
    REPORT_OVERVIEW, REPORT_TURNOVER, REPORT_ATTENDANCE, "Biến động nhân sự",
    "Biến động nhân sự theo phòng ban", "KPI theo phòng ban", "KPI theo nhân viên", "Tỷ lệ vắng mặt",
}


@dataclass
class ReportResult:
    title: str
    year: int
    month: int
    department: int | None
    department_label: str
    columns: list
    rows: list
    message: str | None = None
    totals: tuple = ()
    overview: dict | None = None


def load_report(name, args, employee_id=None, *, include_payroll=False):
    today = today_vietnam()
    try:
        if "period" in args:
            period = date.fromisoformat(f'{args["period"]}-01')
            year, month = period.year, period.month
        else:
            year = int(args.get("year", today.year))
            month = int(args.get("month", today.month))
    except (TypeError, ValueError):
        raise ValueError("Tháng hoặc năm báo cáo không hợp lệ.") from None
    if not (2000 <= year <= today.year and 1 <= month <= 12):
        raise ValueError("Tháng hoặc năm báo cáo không hợp lệ.")
    if name == "Ngày công theo nhân viên" and (year, month) > (today.year, today.month):
        raise ValueError("Tháng hoặc năm báo cáo không hợp lệ.")
    department = None
    department_label = "Tất cả phòng ban"
    if name in DEPARTMENT_REPORTS and args.get("department"):
        try:
            department = int(args["department"])
            if not 1 <= department <= 2_147_483_647:
                raise ValueError
        except (TypeError, ValueError):
            raise ValueError("Phòng ban báo cáo không hợp lệ.") from None
        department_label = db.scalar("SELECT TenPB FROM PhongBan WHERE MaPB=?", (department,))
        if department_label is None:
            raise ValueError("Phòng ban báo cáo không tồn tại.")
    if name == REPORT_OVERVIEW:
        return _overview_report(year, month, department, department_label, include_payroll)
    if name == REPORT_ATTENDANCE:
        first = date(year, month, 1)
        following = date(year + (month == 12), month % 12 + 1, 1)
        columns, rows = _attendance_report(first, following, department, now_vietnam())
        if not rows and department is not None:
            rows = [[department_label, 0, 0, None, 0, 0, 0, 0, 0]]
        return ReportResult(name, year, month, department, department_label, columns, rows,
                            message=None if any(row[2] for row in rows) else "Không có ngày phải làm.")
    if name == "Ngày công theo nhân viên":
        first = date(year, month, 1)
        query = ATTENDANCE_PROGRESS_SQL, (first, first, config.CONG_CHUAN, config.CONG_CHUAN)
    elif name in EXTENDED_REPORTS:
        query = _extended_report_query(name, year, month, department)
    elif name in PERSONAL_REPORTS:
        query = _personal_report_query(name, employee_id, year, month)
    else:
        query = REPORTS[name]
    single_payroll_period = name in PAYROLL_REPORTS and name != "Biến động quỹ lương 6 tháng"
    state = None
    if single_payroll_period:
        with db.transaction() as database:
            state = database.scalar("SELECT TrangThai FROM LuongKy WITH (HOLDLOCK) WHERE Nam=? AND Thang=?",
                                    (year, month))
            columns, rows = database.query(*query)
    else:
        columns, rows = db.query(*query)
    result = ReportResult(name, year, month, department, department_label, columns, rows)
    if single_payroll_period and not rows:
        result.message = ("Kỳ đã khóa, không có dòng lương trong phạm vi lọc."
                          if state == "Đã khóa" else "Kỳ lương chưa khóa.")
    if name in (REPORT_TURNOVER, "Biến động nhân sự", "Biến động nhân sự theo phòng ban"):
        if not rows and department is not None:
            result.rows = [[department_label, 0, 0, 0, 0, Decimal("0.00"), None]]
        if not rows or all(row[-1] is None for row in rows):
            result.message = "Không tính được tỷ lệ."
    if single_payroll_period and rows:
        labels = set(columns) & {"Thực lĩnh", "Chi phí nhân sự", "Chi phí nhân sự đã khóa", "Tổng chi phí", "Khấu trừ"}
        missing = any(row[columns.index(label)] is None for row in rows for label in labels)
        if missing:
            result.message = "Một số dòng lương thiếu kết quả tính theo chính sách. Các số chưa xác định được để trống."
        if name == "Quỹ lương theo phòng ban":
            totals = []
            for label in ("Tổng trước khấu trừ", "Thực lĩnh", "Chi phí nhân sự"):
                values = [row[columns.index(label)] for row in rows]
                totals.append((label, sum(values) if None not in values else None))
            result.totals = tuple(totals)
    if name == "Lương cá nhân" and rows and rows[0][-1] is None:
        result.message = "Kỳ này chưa có kết quả tính thuế và thực lĩnh theo chính sách."
    return result


def _overview_report(year, month, department, department_label, include_payroll):
    first = date(year, month, 1)
    following = date(year + (month == 12), month % 12 + 1, 1)
    _, attendance = _attendance_report(first, following, department, now_vietnam())
    _, turnover = db.query(*_turnover_report_query(
        "Biến động nhân sự theo phòng ban", first, following - timedelta(days=1), following, department,
    ))
    gross_by_department = {}
    trend = []
    if include_payroll:
        _, wages = db.query(*_payroll_report_query("Quỹ lương theo phòng ban", year, month, department))
        gross_by_department = {row[0]: row[6] for row in wages}
        _, trend = db.query(*_payroll_report_query("Biến động quỹ lương 6 tháng", year, month, department))

    attendance_by_department = {row[0]: row[3] for row in attendance}
    exits_by_department = {row[0]: row[4] for row in turnover}
    labels = sorted(
        attendance_by_department.keys() | exits_by_department.keys() | gross_by_department.keys(),
        key=lambda label: (label not in gross_by_department, -gross_by_department.get(label, 0), label.casefold()),
    )
    columns = ["Phòng ban"]
    if include_payroll:
        columns.append("Quỹ lương trước khấu trừ")
    columns += ["Lượt nghỉ việc", "Tỷ lệ chuyên cần (%)"]
    rows = [
        [label, *([gross_by_department.get(label)] if include_payroll else []),
         exits_by_department.get(label, 0), attendance_by_department.get(label)]
        for label in labels
    ]
    expected = sum(row[2] for row in attendance)
    headcount = sum(row[1] + row[2] for row in turnover)
    overview = {
        "show_payroll": include_payroll,
        "gross": sum(gross_by_department.values()) if gross_by_department else None,
        "payroll_status": trend[-1][4] if trend and trend[-1][1] is None else None,
        "turnover": _percent(sum(exits_by_department.values()) * 2, headcount),
        "attendance": _percent(sum(row[1] for row in attendance), expected),
        "rates": [(label, attendance_by_department[label]) for label in labels
                  if attendance_by_department.get(label) is not None],
        "trend": [(row[0], row[1], row[4]) for row in trend],
    }
    return ReportResult(REPORT_OVERVIEW, year, month, department, department_label, columns, rows,
                        overview=overview)


def _percent(numerator, denominator):
    return (Decimal(numerator * 100) / denominator).quantize(Decimal("0.01"), ROUND_HALF_UP) if denominator else None


def _personal_report_query(name, employee_id, year, month):
    """Personal reports are always scoped by the authenticated employee id."""
    if name == "Chấm công cá nhân":
        first = date(year, month, 1)
        following = date(year + (month == 12), month % 12 + 1, 1)
        return ("SELECT Ngay AS [Ngày],GioVao AS [Giờ vào],GioRa AS [Giờ ra],"
                "SoPhutLamViec AS [Phút làm việc],SoPhutMuon AS [Phút muộn],"
                "SoPhutVeSom AS [Phút về sớm],TrangThai AS [Trạng thái] "
                "FROM ChamCong WHERE MaNV=? AND Ngay>=? AND Ngay<? ORDER BY Ngay",
                (employee_id, first, following))
    if name == "Nghỉ phép cá nhân":
        first = date(year, month, 1)
        following = date(year + (month == 12), month % 12 + 1, 1)
        return ("SELECT TuNgay AS [Từ ngày],DenNgay AS [Đến ngày],SoNgay AS [Số ngày],"
                "LoaiNghi AS [Loại nghỉ],LyDo AS [Lý do],TrangThai AS [Trạng thái] "
                "FROM NghiPhep WHERE MaNV=? AND TuNgay<? AND DenNgay>=? ORDER BY TuNgay",
                (employee_id, following, first))
    if name == "Lương cá nhân":
        return ("SELECT l.Thang AS [Tháng],l.Nam AS [Năm],l.LuongCB AS [Lương cơ bản],"
                "l.PhuCap AS [Phụ cấp],l.ThuongCC+ISNULL(l.ThuongThem,0)+ISNULL((SELECT SUM(SoTien) FROM PayrollItem i WHERE i.MaNV=l.MaNV AND i.Nam=l.Nam AND i.Thang=l.Thang AND i.Loai=N'earning'),0) AS [Thưởng/khoản cộng thêm],"
                "l.TienTangCa AS [Tiền tăng ca],l.TongLuong AS [Tổng trước khấu trừ],"
                "CASE WHEN s.MaLuong IS NOT NULL THEN l.ThueTNCN END AS [Thuế TNCN],"
                "CASE WHEN s.MaLuong IS NOT NULL THEN l.LuongThucLinh END AS [Thực lĩnh] "
                "FROM Luong l JOIN LuongKy k ON k.Nam=l.Nam AND k.Thang=l.Thang "
                + _PAYROLL_SNAPSHOT_JOIN + " "
                "WHERE l.MaNV=? AND l.Nam=? AND l.Thang=? AND k.TrangThai=N'Đã khóa'",
                (employee_id, year, month))
    raise ValueError("Unknown personal report")


def _payroll_trend(year, month):
    sql, params = _extended_report_query("Biến động quỹ lương 6 tháng", year, month)
    return db.query(sql, params)[1]

