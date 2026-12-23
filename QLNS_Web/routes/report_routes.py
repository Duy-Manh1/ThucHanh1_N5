from flask import Blueprint, current_app, flash, jsonify, redirect, render_template, request, session, url_for
from datetime import date
from decimal import Decimal
from math import ceil, floor
from utils.app_catalog import MODULES, REPORTS
from config import CONG_CHUAN
from database import db
from utils.export_utils import _export_response
from utils.permissions import ROLE_LABELS, module_permission
from utils.decorators import login_required
from services import audit_service as sensitive_audit
from services.common_service import _safe_error, admin, has_permission
from services.attendance.attendance_service import today_vietnam
from services.module_listing import audit_contract_ids, list_module_rows
from services.reports.report_service import (DEPARTMENT_REPORTS, EXTENDED_REPORTS, PAYROLL_REPORTS,
    PERSONAL_REPORTS, REPORT_OVERVIEW, UNDEFINED_REPORT_VALUES, _extended_report_query, _hr_dashboard_summary, load_report)

bp = Blueprint('reports', __name__)


@bp.get("/api/v1/reports/hr")
def api_v1_hr_summary():
    """Versioned, aggregate-only reporting endpoint for trusted HR consumers."""
    if not session.get("user"):
        return jsonify(
            {"error": {"code": "unauthorized", "message": "Authentication required."}}
        ), 401
    if not has_permission("reports.hr"):
        return jsonify({"error": {"code": "forbidden", "message": "Insufficient permission."}}), 403
    today = today_vietnam()
    try:
        year = int(request.args.get("year", today.year))
        month = int(request.args.get("month", today.month))
        if year not in range(2000, today.year + 1) or month not in range(1, 13):
            raise ValueError
        summary = _hr_dashboard_summary()
        metrics = {"active_headcount": summary.get("staff", 0)}
        if has_permission("payroll.view"):
            sql, params = _extended_report_query("Chi phí nhân sự (kỳ lương đã khóa)", year, month)
            _, rows = db.query(sql, params)
            metrics["locked_payroll_employer_cost"] = rows[0][1] if rows else 0
        return jsonify(
            {"api_version": "v1", "period": {"year": year, "month": month}, "metrics": metrics}
        )
    except ValueError:
        return jsonify(
            {"error": {"code": "invalid_period", "message": "Year or month is invalid."}}
        ), 400
    except Exception:
        current_app.logger.exception("HR summary API failed")
        return jsonify(
            {"error": {"code": "internal_error", "message": "Unable to load HR summary."}}
        ), 500


@bp.route("/baocao")
@login_required
def baocao():
    can_view_hr = has_permission("reports.hr")
    if not can_view_hr and not any(has_permission(p) for p in ("self.attendance", "self.leave", "self.payroll")):
        return redirect(url_for("dashboard.dashboard"))
    name = request.args.get("name", REPORT_OVERVIEW)
    report_names = (list(dict.fromkeys([REPORT_OVERVIEW, *REPORTS, *EXTENDED_REPORTS])) if can_view_hr else
                    [n for n, p in zip(PERSONAL_REPORTS, ("self.attendance", "self.leave", "self.payroll")) if has_permission(p)])
    if not can_view_hr and "name" not in request.args:
        name = report_names[0]
    if not can_view_hr and not session.get("user", {}).get("manv"):
        return "Tài khoản chưa được liên kết với hồ sơ nhân viên.", 403
    if name not in report_names:
        if not can_view_hr and name in (REPORT_OVERVIEW, *REPORTS, *EXTENDED_REPORTS, *PERSONAL_REPORTS):
            return "Bạn không có quyền xem báo cáo này.", 403
        return "Báo cáo không hợp lệ.", 400
    payroll_view = has_permission("payroll.view")
    if (name in PAYROLL_REPORTS and not payroll_view) or (name == "Lương cá nhân" and not has_permission("self.payroll")):
        return "Bạn không có quyền xem báo cáo quỹ lương.", 403
    if not payroll_view:
        report_names = [report for report in report_names if report not in PAYROLL_REPORTS]
    try:
        result = load_report(name, request.args, session["user"].get("manv"), include_payroll=payroll_view)
        _audit_report(result, "view")
        departments = db.query("SELECT MaPB,TenPB FROM PhongBan ORDER BY TenPB")[1] if can_view_hr else []
    except ValueError as error:
        return str(error), 400
    except Exception as error:
        flash(_safe_error(error, "Không tải được báo cáo."), "error")
        return render_template("reports/reports.html", names=report_names, name=name,
                               month=today_vietnam().month, year=today_vietnam().year), 500
    cols, rows = result.columns, result.rows
    chart = None
    if rows and result.overview is None:
        numeric = [
            i
            for i in range(len(cols))
            if any(isinstance(row[i], (int, float, Decimal)) for row in rows)
        ]
        if numeric:
            preferred = {
                "Tỷ lệ vắng mặt": "Tỷ lệ vắng mặt (%)",
                "Chi phí nhân sự (kỳ lương đã khóa)": "Chi phí nhân sự đã khóa",
                "Quỹ lương theo phòng ban": "Tổng trước khấu trừ",
                "Cơ cấu quỹ lương": "Tổng chi phí",
                "Biến động quỹ lương 6 tháng": "Tổng chi phí",
                "Tỷ lệ nghỉ việc": "Tỷ lệ nghỉ việc (%)",
                "Chuyên cần theo phòng ban": "Tỷ lệ chuyên cần (%)",
                "Biến động nhân sự theo phòng ban": "Nghỉ việc",
                "KPI theo phòng ban": "Điểm KPI trung bình",
                "KPI theo nhân viên": "Điểm KPI",
                "Lương cá nhân": "Thực lĩnh",
                "Nghỉ phép cá nhân": "Số ngày",
                "Chấm công cá nhân": "Phút làm việc",
            }
            preferred_column = preferred.get(name)
            metric = cols.index(preferred_column) if preferred_column in cols else next(
                (i for i in numeric if i > 0), numeric[0],
            )
            values = [None if row[metric] is None else float(row[metric]) for row in rows]
            maximum = max((value for value in values if value is not None), default=0)
            bars = []
            for i, row in enumerate(rows):
                value = values[i]
                if value is None:
                    continue
                label = str(row[0]) if metric > 0 and (len(rows) > 1 or cols[0] == "Phòng ban") else (
                    name if len(rows) == 1 else str(i + 1)
                )
                bars.append(
                    {
                        "label": label,
                        "value": value,
                        "display_value": f"{value:.2f}%"
                        if name == "Ngày công theo nhân viên" or cols[metric].endswith("(%)")
                        else f"{value:,.0f}",
                        "height": max(3, round(value * 100 / maximum))
                        if maximum > 0 and value > 0
                        else 0,
                    }
                )
            if bars:
                chart = {"title": cols[metric] if metric > 0 else name, "bars": bars}
        else:
            chart = {
                "title": "Số bản ghi",
                "bars": [
                    {
                        "label": name,
                        "value": len(rows),
                        "display_value": f"{len(rows):,}",
                        "height": 100,
                    }
                ],
            }
    return render_template(
        "reports/reports.html",
        names=report_names,
        name=name,
        cols=cols,
        rows=rows,
        chart=chart,
        month=result.month,
        year=result.year,
        departments=departments,
        department_reports=DEPARTMENT_REPORTS,
        show_department_filter=can_view_hr,
        department=result.department,
        message=result.message,
        totals=result.totals,
        overview=result.overview,
        payroll_axis=_payroll_axis(result.overview["trend"]) if result.overview else None,
        undefined_values=UNDEFINED_REPORT_VALUES,
        can_export=has_permission("payroll.export") if name in PAYROLL_REPORTS or (name == REPORT_OVERVIEW and payroll_view) else (
            has_permission("self.attendance_export") if name == PERSONAL_REPORTS[0] else True
        ),
        workday_standard=CONG_CHUAN,
        admin=admin(),
    )


def _payroll_axis(trend):
    values = [0, *(value for _, value, _ in trend if value is not None)]
    low, high = min(values), max(values)
    target = max(1, ceil((high - low) / 5))
    magnitude = 10 ** (len(str(target)) - 1)
    step = next(multiple * magnitude for multiple in (1, 2, 5, 10) if multiple * magnitude >= target)
    first = floor(low / step)
    last = max(ceil(high / step), first + 5)
    return {"ticks": [tick * step for tick in range(last, first - 1, -1)],
            "span": (last - first) * step, "zero": -first * 100 / (last - first)}


def _audit_report(result, action):
    user = session["user"]
    if result.title == "Lương cá nhân" and result.rows:
        sensitive_audit.record_many([user["manv"]], "Luong", action, user["user"])
    overview_payroll = result.overview and result.overview["show_payroll"]
    if result.title not in PAYROLL_REPORTS and not overview_payroll:
        return
    year, month = result.year, result.month
    sql = ("SELECT DISTINCT l.MaNV FROM Luong l JOIN LuongKy k ON k.Nam=l.Nam AND k.Thang=l.Thang "
           "WHERE k.TrangThai=N'Đã khóa' AND ")
    if result.title == "Biến động quỹ lương 6 tháng" or (overview_payroll and action == "view"):
        sql += ("DATEFROMPARTS(l.Nam,l.Thang,1) BETWEEN "
                "DATEADD(month,-5,DATEFROMPARTS(?,?,1)) AND DATEFROMPARTS(?,?,1)")
        params = (year, month, year, month)
    else:
        sql += "l.Nam=? AND l.Thang=?"
        params = (year, month)
    if result.department is not None:
        sql += " AND l.MaPBKyLuong=?"
        params += (result.department,)
    employee_ids = [row[0] for row in db.query(sql, params)[1]]
    sensitive_audit.record_many(employee_ids, "Luong", action, user["user"])


@bp.route("/nhat-ky-truy-cap")
@login_required
def sensitive_access_audit():
    if not has_permission("audit.view"):
        return "Chỉ quản trị viên được xem nhật ký truy cập.", 403
    _, rows = db.query(
        """SELECT TOP 500 a.MaNhatKy,a.MaNV,ISNULL(n.HoTen,N'(Hồ sơ đã xóa)'),
                  a.LoaiDuLieu,a.ThaoTac,a.NguoiThucHien,a.TaoLuc
           FROM (
               SELECT MaNhatKy,MaNV,LoaiDuLieu,ThaoTac,NguoiThucHien,TaoLuc,0 AS Nguon
               FROM NhatKyTruyCapNhanSu
               UNION ALL
               SELECT MaNhatKy,MaNV,N'HoSoDienTu',
                      CASE ThaoTac WHEN N'download_denied' THEN N'Từ chối tải tài liệu'
                                   ELSE N'Từ chối xem tài liệu' END,
                      NguoiThucHien,TaoLuc,1
               FROM NhatKyHoSoTep
               WHERE ThaoTac IN (N'download_denied',N'view_list_denied')
           ) a
           LEFT JOIN NhanVien n ON n.MaNV=a.MaNV
           ORDER BY a.TaoLuc DESC,a.Nguon DESC,a.MaNhatKy DESC"""
    )
    return render_template("reports/sensitive_access_audit.html", rows=rows)


@bp.route("/export/<key>")
@login_required
def export(key):
    file_format = request.args.get("format", "csv").lower()
    if key in MODULES:
        if key == "hopdong" and session.get("user", {}).get("role") not in {
            "NhanSuKeToan", "HR_ACCOUNTANT", "HR"
        }:
            return "Chỉ tài khoản nhân sự/kế toán được xuất danh sách hợp đồng.", 403
        permission = module_permission(key, "export")
        if not permission or not has_permission(permission):
            return "Bạn không có quyền xuất danh sách này.", 403
        search = request.args.get("q", "").strip()
        if len(search) > 4000:
            return "Từ khóa tìm kiếm quá dài.", 400
        cols, rows = list_module_rows(key, search)
        if key == "nhanvien":
            sensitive_audit.record_many(
                [r[0] for r in rows if r and r[0] is not None],
                ("LienHe", "CCCD", "Luong"),
                "export",
                session["user"]["user"],
            )
        elif key == "hopdong" and rows:
            contract_ids = [r[0] for r in rows if r and r[0] is not None]
            sensitive_audit.record_many(audit_contract_ids(contract_ids), "HopDong", "export", session["user"]["user"])
        if key == "nhanvien":
            cols = cols[1:]
            rows = [r[1:] for r in rows]
        filename = key
    elif key == "contract_templates":
        if session.get("user", {}).get("role") not in {
            "NhanSuKeToan", "HR_ACCOUNTANT", "HR"
        }:
            return "Chỉ tài khoản nhân sự/kế toán được xuất danh sách mẫu hợp đồng.", 403
        if not has_permission("contracts.export"):
            return "Bạn không có quyền xuất danh sách hợp đồng mẫu.", 403
        cols, rows = db.query(
            "SELECT TenMau AS [Tên mẫu],FileName AS [Tệp],NgayTai AS [Ngày tải],NoiDung AS [Văn bản trích xuất] FROM MauHopDong ORDER BY MaMau DESC"
        )
        filename = "hop_dong_mau"
    elif key == "attendance":
        can_export_all_attendance = has_permission("attendance.export_all")
        if not can_export_all_attendance and not has_permission("self.attendance_export"):
            return "Bạn không có quyền xuất dữ liệu chấm công.", 403
        try:
            selected_day = date.fromisoformat(request.args.get("date", today_vietnam().isoformat()))
        except ValueError:
            return "Ngày xuất chấm công không hợp lệ.", 400
        if can_export_all_attendance:
            cols, rows = db.query(
                "SELECT n.HoTen AS [Nhân viên],c.Ngay AS [Ngày],c.GioVao AS [Giờ vào],c.GioRa AS [Giờ ra],c.TrangThai AS [Trạng thái] FROM ChamCong c JOIN NhanVien n ON n.MaNV=c.MaNV WHERE c.Ngay=? ORDER BY n.HoTen",
                (selected_day,),
            )
        else:
            cols, rows = db.query(
                "SELECT c.Ngay AS [Ngày],c.GioVao AS [Giờ vào],c.GioRa AS [Giờ ra],c.TrangThai AS [Trạng thái] FROM ChamCong c WHERE c.Ngay=? AND c.MaNV=? ORDER BY c.Ngay DESC",
                (selected_day, session["user"].get("manv") or -1),
            )
        filename = f"cham_cong_{selected_day:%Y_%m_%d}"
    elif key == "leave":
        sql = "SELECT n.HoTen AS [Nhân viên],p.TuNgay AS [Từ ngày],p.DenNgay AS [Đến ngày],p.SoNgay AS [Số ngày],p.LoaiNghi AS [Loại nghỉ],p.LyDo AS [Lý do],p.TrangThai AS [Trạng thái] FROM NghiPhep p JOIN NhanVien n ON n.MaNV=p.MaNV"
        if has_permission("leave.view_all"):
            cols, rows = db.query(sql + " ORDER BY p.MaNP DESC")
        elif has_permission("leave.export_team") and session["user"].get("manv"):
            cols, rows = db.query(
                sql
                + " JOIN QuanLyTrucTiep q ON q.MaNV=p.MaNV WHERE q.MaQuanLy=? ORDER BY p.MaNP DESC",
                (session["user"]["manv"],),
            )
        else:
            cols, rows = db.query(
                sql + " WHERE p.MaNV=? ORDER BY p.MaNP DESC",
                (session["user"].get("manv") or -1,),
            )
        filename = "nghi_phep"
    elif key == "salary":
        if not has_permission("payroll.export"):
            return "Bạn không có quyền xuất bảng lương.", 403
        try:
            month = int(request.args.get("month", today_vietnam().month))
            year = int(request.args.get("year", today_vietnam().year))
        except (TypeError, ValueError):
            return "Tháng hoặc năm không hợp lệ.", 400
        if month not in range(1, 13) or year not in range(2000, 2101):
            return "Tháng hoặc năm không hợp lệ.", 400
        with db.transaction() as tx:
            payroll_state = tx.query(
                "SELECT TrangThai FROM LuongKy WITH (HOLDLOCK) WHERE Nam=? AND Thang=?", (year, month)
            )[1]
            if not payroll_state or payroll_state[0][0] != "Đã khóa":
                return "Chỉ có thể xuất bảng lương sau khi kỳ lương đã được khóa.", 409
            cols, rows = tx.query(
                """SELECT n.HoTen AS [Nhân viên],l.NgayCong AS [Ngày đi làm],l.GioGhiNhan AS [Giờ ghi nhận],l.LuongCB AS [Lương cơ bản],
       l.ThuongCC AS [Thưởng chuyên cần],l.TienTangCa AS [Tiền tăng ca],l.TruMuon AS [Trừ đi muộn],
       l.TruNghiKP AS [Trừ nghỉ không phép],l.ThuongThem AS [Thưởng thêm],l.TongLuong AS [Tổng trước thuế/BHXH],
       CASE WHEN s.MaLuong IS NOT NULL THEN l.ThueTNCN END AS [Thuế TNCN],
       CASE WHEN s.MaLuong IS NOT NULL THEN l.BHXH_NLD END AS [BHXH NLĐ],CASE WHEN s.MaLuong IS NOT NULL THEN l.BHYT_NLD END AS [BHYT NLĐ],
       CASE WHEN s.MaLuong IS NOT NULL THEN l.BHTN_NLD END AS [BHTN NLĐ],CASE WHEN s.MaLuong IS NOT NULL THEN l.BHXHDN END AS [BHXH DN],
       CASE WHEN s.MaLuong IS NOT NULL THEN l.BHYTDN END AS [BHYT DN],CASE WHEN s.MaLuong IS NOT NULL THEN l.BHTNDN END AS [BHTN DN],
       CASE WHEN s.MaLuong IS NOT NULL THEN l.BH_TNLDBNN_DN END AS [TNLĐ-BNN DN],CASE WHEN s.MaLuong IS NOT NULL THEN l.LuongThucLinh END AS [Thực lĩnh],
       CASE WHEN s.MaLuong IS NOT NULL THEN N'Có' ELSE N'Chưa' END AS [Snapshot chính sách]
       FROM Luong l JOIN NhanVien n ON n.MaNV=l.MaNV LEFT JOIN PayrollResultSnapshot s ON s.MaLuong=l.MaLuong WHERE l.Thang=? AND l.Nam=? ORDER BY n.HoTen""",
                (month, year),
            )
            payroll_employee_ids = [
                row[0]
                for row in tx.query("SELECT MaNV FROM Luong WHERE Thang=? AND Nam=?", (month, year))[1]
            ]
        sensitive_audit.record_many(
            payroll_employee_ids, "Luong", "export", session["user"]["user"]
        )
        filename = f"luong_{year}_{month:02d}"
    elif key == "transfer":
        if not has_permission("organization.manage"):
            return "Bạn không có quyền xuất lịch sử điều chuyển.", 403
        cols, rows = (
            db.query("""SELECT n.HoTen AS [Nhân viên],ISNULL(cu.TenPB,N'(Chưa phân phòng)') AS [Phòng ban cũ],moi.TenPB AS [Phòng ban mới],
   ls.ThoiDiemChuyen AS [Ngày giờ chuyển],ls.LyDo AS [Lý do],ls.NguoiThucHien AS [Người thực hiện]
   FROM LichSuDieuChuyen ls JOIN NhanVien n ON n.MaNV=ls.MaNV LEFT JOIN PhongBan cu ON cu.MaPB=ls.MaPB_Cu
   JOIN PhongBan moi ON moi.MaPB=ls.MaPB_Moi ORDER BY ls.ThoiDiemChuyen DESC""")
        )
        filename = "lich_su_dieu_chuyen"
    elif key == "accounts":
        if not has_permission("accounts.export"):
            return "Bạn không có quyền xuất danh sách tài khoản.", 403
        cols, rows = db.query(
            "SELECT t.TenDangNhap AS [Tên đăng nhập],v.TenVaiTro AS [Vai trò],ISNULL(n.HoTen,N'—') AS [Nhân viên],ISNULL(n.MaNVHT,N'—') AS [Mã NV] FROM TaiKhoan t JOIN VaiTro v ON v.MaVaiTro=t.MaVaiTro LEFT JOIN NhanVien n ON n.MaNV=t.MaNV ORDER BY v.MaVaiTro,t.TenDangNhap"
        )
        cols[1] = "Quyền"
        rows = [[row[0], ROLE_LABELS.get(row[1], row[1]), *row[2:]] for row in rows]
        filename = "tai_khoan"
    elif key == "report":
        can_view_hr = has_permission("reports.hr")
        if not can_view_hr and not any(has_permission(p) for p in ("self.attendance_export", "self.leave", "self.payroll")):
            return "Bạn không có quyền xuất báo cáo nhân sự.", 403
        name = request.args.get("name", "")
        if name != REPORT_OVERVIEW and name not in REPORTS and name not in EXTENDED_REPORTS and name not in PERSONAL_REPORTS:
            return "Báo cáo không hợp lệ.", 400
        if not can_view_hr and name not in PERSONAL_REPORTS:
            return "Bạn chỉ có thể xuất báo cáo cá nhân.", 403
        overview_payroll = name == REPORT_OVERVIEW and has_permission("payroll.view")
        if (name in PAYROLL_REPORTS or overview_payroll) and not has_permission("payroll.export"):
            return "Bạn không có quyền xuất báo cáo quỹ lương.", 403
        if name in PERSONAL_REPORTS:
            if not session["user"].get("manv"):
                return "Tài khoản chưa được liên kết với hồ sơ nhân viên.", 403
            permission = dict(zip(PERSONAL_REPORTS, ("self.attendance_export", "self.leave", "self.payroll")))[name]
            if not has_permission(permission):
                return "Bạn không có quyền xuất báo cáo này.", 403
        try:
            result = load_report(name, request.args, session["user"].get("manv"), include_payroll=overview_payroll)
            _audit_report(result, "export")
            export_rows = [
                [UNDEFINED_REPORT_VALUES.get(column) if value is None else value
                 for column, value in zip(result.columns, row)]
                for row in result.rows
            ]
            if name == "Ngày công theo nhân viên":
                filename = f"bao_cao_ngay_cong_{result.year}_{result.month:02d}"
            elif name in EXTENDED_REPORTS or name == REPORT_OVERVIEW:
                filename = f"bao_cao_nhan_su_{result.year}_{result.month:02d}"
            elif name in PERSONAL_REPORTS:
                filename = f"bao_cao_ca_nhan_{result.year}_{result.month:02d}"
            else:
                filename = "bao_cao"
            return _export_response(
                filename, result.columns, export_rows,
                file_format, title=result.title,
                subtitle=f"Kỳ {result.month:02d}/{result.year} · {result.department_label}",
                message=result.message, totals=result.totals,
            )
        except ValueError as error:
            return str(error), 400
    else:
        return redirect(url_for("dashboard.dashboard"))
    try:
        return _export_response(filename, cols, rows, file_format)
    except ValueError as error:
        return str(error), 400
