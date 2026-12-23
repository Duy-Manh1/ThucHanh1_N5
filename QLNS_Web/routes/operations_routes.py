from datetime import date
from uuid import uuid4

from flask import Blueprint, abort, flash, redirect, render_template, request, send_file, session, url_for
from werkzeug.exceptions import HTTPException

from database import db
from services.attendance.attendance_service import now_vietnam, today_vietnam
from services.attendance.shift_events import shift_deviations, shift_summary
from services.attendance.work_schedule import next_month
from services.common_service import _safe_error, has_permission
from services.excel_import import IMPORTS, MAX_UPLOAD, apply_import, prepare_import, preview_digest, template_workbook
from services.operations_service import CHECKLISTS, assigned_contracts, confirm_payroll_item, due_status, payroll_issues, start_checklist
from utils.decorators import login_required


bp = Blueprint('operations', __name__)


def _month(today):
    try:
        period = date.fromisoformat(request.values.get('period', today.strftime('%Y-%m')) + '-01')
        if not 2000 <= period.year <= 2100:
            raise ValueError
        return period
    except ValueError:
        abort(400, 'Kỳ phải có định dạng YYYY-MM.')


@bp.route('/luong/doi-soat', methods=['GET', 'POST'])
@login_required
def payroll_review():
    if not has_permission('payroll.reconcile'):
        abort(403)
    today = today_vietnam()
    first = _month(today)
    if request.method == 'POST':
        if not has_permission('payroll.reconcile'):
            abort(403)
        try:
            confirm_payroll_item(db, int(request.form['item']), first, session['user']['user'])
            flash('Đã xác nhận khoản điều chỉnh.', 'success')
        except ValueError as error:
            flash(str(error), 'error')
        return redirect(url_for('.payroll_review', period=first.strftime('%Y-%m')))
    punches, leave, exits, items, policy = payroll_issues(first, today, now=now_vietnam())
    status = db.scalar('SELECT TrangThai FROM LuongKy WHERE Nam=? AND Thang=?', (first.year, first.month))
    return render_template('operations/payroll_review.html', first=first, punches=punches, leave=leave,
                           exits=exits, items=items, policy=policy, status=status)


@bp.get('/nhac-viec')
@login_required
def inbox():
    today = today_vietnam()
    actor = session['user']['user']
    groups = []
    own_employee_id = session['user'].get('manv') or -1
    if has_permission('leave.approve_hr'):
        leave_rows = db.query(
            """SELECT p.MaNP,n.HoTen,p.TuNgay,p.TrangThai FROM NghiPhep p
               JOIN NhanVien n ON n.MaNV=p.MaNV
               WHERE p.MaNV<>? AND p.TrangThai LIKE N'Chờ %'
                 AND NOT EXISTS(
                     SELECT 1 FROM TaiKhoan t
                     WHERE t.MaNV=p.MaNV AND t.MaVaiTro=2 AND t.TrangThai=1
                 )""",
            (own_employee_id,),
        )[1]
        groups.append(('Nghỉ phép chờ Nhân sự/Kế toán', [
            (name, due, state, url_for('leave.nghiphep', _anchor=f'leave-{key}'))
            for key, name, due, state in leave_rows
        ]))
    if has_permission('leave.approve_admin'):
        leave_rows = db.query(
            """SELECT p.MaNP,n.HoTen,p.TuNgay,p.TrangThai FROM NghiPhep p
               JOIN NhanVien n ON n.MaNV=p.MaNV
               WHERE p.TrangThai LIKE N'Chờ %' AND p.MaNV<>?
                 AND EXISTS(SELECT 1 FROM TaiKhoan t
                            WHERE t.MaNV=p.MaNV AND t.MaVaiTro=2 AND t.TrangThai=1)""",
            (own_employee_id,),
        )[1]
        groups.append(('Nghỉ phép chờ Quản trị viên', [
            (name, due, state, url_for('leave.nghiphep', _anchor=f'leave-{key}'))
            for key, name, due, state in leave_rows
        ]))
    sources = (
        ('Tăng ca', 'overtime.approve', "SELECT p.MaYeuCau,n.HoTen,CONVERT(date,p.BatDau),p.TrangThai FROM TangCaYeuCau p JOIN NhanVien n ON n.MaNV=p.MaNV WHERE p.TrangThai=N'Chờ duyệt' OR (p.TrangThai=N'Đã duyệt' AND p.KetThuc<=DATEADD(hour,7,SYSUTCDATETIME()))",
         lambda key, due: url_for('attendance.overtime_requests', _anchor=f'overtime-{key}')),
        ('KPI', 'kpi.confirm', "SELECT p.MaDanhGia,n.HoTen,p.DenNgay,p.TrangThai FROM KPI_Danhgia p JOIN NhanVien n ON n.MaNV=p.MaNV WHERE p.TrangThai=N'Đã chấm'",
         lambda key, due: url_for('kpi.dashboard', _anchor=f'kpi-{key}')),
        ('Hợp đồng chờ duyệt', 'contracts.approve', "SELECT h.MaHD,n.HoTen,h.NgayBatDau,h.TrangThai FROM HopDong h JOIN NhanVien n ON n.MaNV=h.MaNV WHERE h.TrangThai=N'Chờ duyệt' OR EXISTS(SELECT 1 FROM TepHopDong t WHERE t.MaHD=h.MaHD AND t.TrangThai=N'Chờ duyệt')",
         lambda key, due: url_for('contracts.vong_doi', mahd=key)),
    )
    for label, permission, sql, link in sources:
        if has_permission(permission):
            rows = db.query(sql + ' ORDER BY 3,1')[1]
            groups.append((label, [(name, due, state, link(key, due)) for key, name, due, state in rows]))
    if has_permission('contracts.view'):
        contracts = assigned_contracts(db, actor, today, has_permission('contracts.approve'))
        groups.append(('Hợp đồng đến hạn', [(name, due, state, url_for('contracts.vong_doi', mahd=key))
                       for key, name, due, state in contracts]))
    tasks = db.query("""SELECT v.MaViec,v.MaNV,n.HoTen,v.Ten,v.Han FROM ViecNhanSu v
        JOIN NhanVien n ON n.MaNV=v.MaNV JOIN TaiKhoan t ON t.MaTK=v.PhuTrachMaTK
        WHERE t.TenDangNhap=? AND v.HoanTatLuc IS NULL ORDER BY v.Han,v.MaViec""", (actor,))[1]
    return render_template('operations/inbox.html', groups=groups, tasks=tasks, today=today, due_status=due_status)


@bp.route('/nhanvien/<int:employee>/checklist', methods=['GET', 'POST'])
@login_required
def checklist(employee):
    actor = session['user']['user']
    account_id = db.scalar('SELECT MaTK FROM TaiKhoan WHERE TenDangNhap=?', (actor,))
    manage = has_permission('records.manage')
    if not manage and not db.scalar('SELECT COUNT(*) FROM ViecNhanSu WHERE MaNV=? AND PhuTrachMaTK=?', (employee, account_id)):
        abort(403)
    name = db.scalar('SELECT HoTen FROM NhanVien WHERE MaNV=?', (employee,))
    if name is None:
        abort(404)
    if request.method == 'POST':
        action = request.form.get('action')
        if action in ('start', 'assign') and not manage:
            abort(403)
        try:
            if action in ('start', 'assign'):
                due = date.fromisoformat(request.form['due'])
                owner = request.form.get('owner', type=int)
                if owner is None or not 0 < owner <= 2147483647:
                    raise ValueError('Chọn tài khoản phụ trách.')
            if action == 'start':
                group = request.form.get('group')
                if group not in CHECKLISTS:
                    abort(400)
                start_checklist(db, employee, group, owner, due, actor)
            elif action == 'assign':
                if db.execute('''UPDATE v SET PhuTrach=t.TenDangNhap,PhuTrachMaTK=t.MaTK,Han=?
                        FROM ViecNhanSu v JOIN TaiKhoan t ON t.MaTK=? AND t.TrangThai=1
                        WHERE v.MaViec=? AND v.MaNV=? AND v.HoanTatLuc IS NULL''',
                        (due, owner, int(request.form['task']), employee)) != 1:
                    raise ValueError('Việc đã hoàn tất hoặc tài khoản không còn hoạt động.')
            elif action == 'done':
                if not db.execute('''UPDATE ViecNhanSu SET HoanTatLuc=SYSUTCDATETIME(),HoanTatBoi=?
                        WHERE MaViec=? AND MaNV=? AND HoanTatLuc IS NULL AND (PhuTrachMaTK=? OR ?=1)''',
                        (actor, int(request.form['task']), employee, account_id, int(manage))):
                    abort(404)
            else:
                abort(400)
            flash('Đã cập nhật checklist.', 'success')
        except ValueError as error:
            flash(str(error), 'error')
        return redirect(url_for('.checklist', employee=employee))
    tasks = db.query('''SELECT v.MaViec,v.Nhom,v.Ten,COALESCE(t.TenDangNhap,v.PhuTrach),v.Han,v.HoanTatLuc,
        v.HoanTatBoi,v.PhuTrachMaTK FROM ViecNhanSu v LEFT JOIN TaiKhoan t ON t.MaTK=v.PhuTrachMaTK
        WHERE v.MaNV=? AND (?=1 OR v.PhuTrachMaTK=?) ORDER BY v.MaViec DESC''', (employee, int(manage), account_id))[1]
    owners = db.query('''SELECT t.MaTK,t.TenDangNhap,COALESCE(n.HoTen,t.TenDangNhap) FROM TaiKhoan t
        LEFT JOIN NhanVien n ON n.MaNV=t.MaNV WHERE t.TrangThai=1 ORDER BY 3,2''')[1] if manage else []
    return render_template('operations/checklist.html', name=name, employee=employee, manage=manage,
                           tasks=tasks, owners=owners, today=today_vietnam(), due_status=due_status)


@bp.route('/nhap-excel', methods=['GET', 'POST'])
@login_required
def excel():
    allowed = {key: spec for key, spec in IMPORTS.items() if has_permission(spec[1])}
    if not allowed:
        abort(403)
    kind = request.values.get('kind', next(iter(allowed)))
    if kind not in allowed:
        abort(403)
    if request.args.get('template') == '1' and request.method == 'GET':
        return send_file(template_workbook(kind), as_attachment=True, download_name=f'mau-{kind}.xlsx')
    rows, token = [], None
    actor = session['user']['user']
    if request.method == 'POST':
        try:
            if request.form.get('action') == 'confirm':
                key = request.form.get('token', '')
                if len(key) != 32:
                    abort(400)
                with db.transaction() as tx:
                    tx.execute('SET TRANSACTION ISOLATION LEVEL SERIALIZABLE')
                    stored = tx.query('''SELECT Tep,MaXemTruoc FROM NhapExcelCho WITH (UPDLOCK,HOLDLOCK)
                        WHERE MaNhap=? AND NguoiTao=? AND Loai=? AND HetHan>SYSUTCDATETIME()''', (key, actor, kind))[1]
                    if not stored:
                        raise ValueError('Bản xem trước đã hết hạn hoặc đã ghi. Hãy tải tệp lại.')
                    rows = prepare_import(tx, kind, bytes(stored[0][0]))
                    if any(row.error for row in rows) or preview_digest(rows) != stored[0][1]:
                        raise ValueError('Dữ liệu đã thay đổi từ lúc xem trước. Hãy tải tệp lại để kiểm tra.')
                    apply_import(tx, kind, rows, key, actor)
                    tx.execute('DELETE FROM NhapExcelCho WHERE MaNhap=?', (key,))
                flash(f'Đã ghi {len(rows)} dòng dữ liệu.', 'success')
                return redirect(url_for('.excel', kind=kind))
            upload = request.files.get('file')
            payload = upload.stream.read(MAX_UPLOAD + 1) if upload else b''
            rows = prepare_import(db, kind, payload)
            if not any(row.error for row in rows):
                token = uuid4().hex
                db.execute('''DELETE TOP (500) FROM NhapExcelCho WHERE HetHan<=SYSUTCDATETIME();
                    INSERT INTO NhapExcelCho(MaNhap,NguoiTao,Loai,Tep,MaXemTruoc,HetHan)
                    VALUES(?,?,?,?,?,DATEADD(minute,20,SYSUTCDATETIME()))''',
                    (token, actor, kind, payload, preview_digest(rows)))
        except HTTPException:
            raise
        except Exception as error:
            token = None
            flash(_safe_error(error, 'Không thể xử lý tệp Excel.'), 'error')
    return render_template('operations/excel.html', allowed=allowed, kind=kind, rows=rows, token=token)


@bp.get('/chamcong/theo-ca')
@login_required
def attendance_shifts():
    manage = has_permission('attendance.manage')
    employee = session['user'].get('manv')
    if not manage and (not employee or not has_permission('self.attendance')):
        abort(403)
    first = _month(today_vietnam())
    rows = [tuple(row[:10]) + shift_deviations(row[2], *row[4:8], row[10])
            for row in shift_summary(db, None if manage else employee, first, next_month(first))]
    return render_template('operations/attendance_shifts.html', first=first, rows=rows)
