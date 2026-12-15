import hashlib
import json
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from io import BytesIO
from zipfile import BadZipFile, ZipFile

from openpyxl import Workbook, load_workbook

from database.schema_setup import assign_codes
from services.attendance.attendance_service import _validate_employee_shift_assignment
from services.attendance.leave_service import _leave_quota, _save_leave_quota
from services.employee_service import create_employee


IMPORTS = {
    'employees': ('Nhân viên mới', 'employees.create', ('HoTen', 'Email', 'NgayVaoLam', 'MaPB')),
    'shifts': ('Phân ca', 'attendance.manage', ('MaNV', 'MaCa', 'Ngay')),
    'quota': ('Quỹ phép', 'leave.manage_quota', ('MaNV', 'Nam', 'SoNgayCap', 'SoNgayChuyen')),
}
MAX_UPLOAD = 1024 * 1024


@dataclass
class ImportRow:
    number: int
    values: tuple
    error: str = ''
    old: tuple = ()
    new: tuple = ()


def template_workbook(kind):
    book = Workbook()
    book.active.title = 'Du lieu'
    book.active.append(IMPORTS[kind][2])
    help_sheet = book.create_sheet('Huong dan')
    help_sheet.append(['Giữ nguyên tên cột. Ngày nhập theo YYYY-MM-DD. Mã dùng ID số trong hệ thống.'])
    help_sheet.append(['Nhân viên nhập mới theo email. Phân ca thêm mới. Quỹ phép thay thế số ngày của năm.'])
    output = BytesIO()
    book.save(output)
    output.seek(0)
    return output


def read_rows(payload, kind):
    if not payload or len(payload) > MAX_UPLOAD:
        raise ValueError('Chọn tệp .xlsx tối đa 1 MB.')
    try:
        with ZipFile(BytesIO(payload)) as archive:
            if len(archive.infolist()) > 128 or sum(f.file_size for f in archive.infolist()) > 12 * MAX_UPLOAD:
                raise ValueError('Tệp Excel vượt giới hạn dung lượng sau giải nén.')
        book = load_workbook(BytesIO(payload), read_only=True, keep_links=False)
    except (BadZipFile, OSError, KeyError, TypeError, ValueError) as error:
        raise ValueError('Không đọc được tệp Excel .xlsx.') from error
    try:
        sheet = book.worksheets[0]
        headers = IMPORTS[kind][2]
        size_error = 'Tệp chứa tối đa 300 dòng dữ liệu và đúng số cột trong mẫu.'
        if (sheet.max_row or 0) > 301 or (sheet.max_column or 0) > len(headers):
            raise ValueError(size_error)
        # Some XLSX writers omit or understate the dimensions in the worksheet metadata.
        sheet.reset_dimensions()
        cells = sheet.iter_rows(min_row=1)
        if tuple(c.value for c in next(cells, ())) != headers:
            raise ValueError('Tên cột của bảng đầu tiên phải khớp tệp mẫu.')
        rows = []
        for number, cells_in_row in enumerate(cells, start=2):
            if number > 301 or len(cells_in_row) > len(headers):
                raise ValueError(size_error)
            values = tuple(c.value for c in cells_in_row)
            if all(value is None for value in values):
                continue
            values += (None,) * (len(headers) - len(values))
            error = 'Không dùng công thức hoặc ô lỗi trong dữ liệu nhập.' if any(
                c.data_type in ('f', 'e') for c in cells_in_row) else ''
            rows.append(ImportRow(number, values, error))
        if not rows:
            raise ValueError('Tệp không có dòng dữ liệu.')
        return rows
    finally:
        book.close()


def _id(value):
    if not re.fullmatch(r'[0-9]{1,10}', str(value or '')) or not 0 < int(value) <= 2147483647:
        raise ValueError('Mã phải là số nguyên dương.')
    return int(value)


def _date(value):
    day = value.date() if isinstance(value, datetime) else date.fromisoformat(str(value))
    if day.year not in range(2000, 2101):
        raise ValueError('Ngày phải thuộc giai đoạn 2000–2100.')
    return day


def _quota(value):
    try:
        number = Decimal(str(value))
        if not number.is_finite() or not 0 <= number <= 366 or number != number.quantize(Decimal('.01')):
            raise InvalidOperation
        return number.quantize(Decimal('.01'))
    except InvalidOperation as error:
        raise ValueError('Số ngày phép từ 0 đến 366, tối đa hai chữ số thập phân.') from error


def prepare_import(database, kind, payload):
    rows = read_rows(payload, kind)
    seen = set()
    planned_shifts = {}
    for row in rows:
        if row.error:
            continue
        try:
            if kind == 'employees':
                name, email, start, department = row.values
                name, email = str(name or '').strip(), str(email or '').strip().lower()
                if not name or len(name) > 100 or len(email) > 100 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', email) or not email.isascii():
                    raise ValueError('Họ tên và email hợp lệ là bắt buộc.')
                start, department = _date(start), _id(department)
                if not database.scalar("SELECT COUNT(*) FROM PhongBan WHERE MaPB=? AND TrangThai=N'Hoạt động'", (department,)):
                    raise ValueError('Phòng ban không tồn tại hoặc đã ngừng hoạt động.')
                if database.scalar('SELECT COUNT(*) FROM NhanVien WHERE LOWER(Email)=?', (email,)):
                    raise ValueError('Email đã có trong hồ sơ nhân viên.')
                key, row.new = email, (name, email, start, department)
            else:
                employee = _id(row.values[0])
                if not database.scalar("SELECT COUNT(*) FROM NhanVien WHERE MaNV=? AND TrangThai=N'Đang làm'", (employee,)):
                    raise ValueError('Không tìm thấy nhân viên đang làm theo mã này.')
                if kind == 'quota':
                    year, cap, carry = _id(row.values[1]), _quota(row.values[2]), _quota(row.values[3])
                    if not 2000 <= year <= 2100:
                        raise ValueError('Năm phải từ 2000 đến 2100.')
                    old_cap, old_carry, used, pending = _leave_quota(employee, year, database=database)
                    if cap + carry < Decimal(str(used)) + Decimal(str(pending)):
                        raise ValueError('Quỹ mới thấp hơn tổng số ngày đã dùng và đang chờ.')
                    key, row.old, row.new = (employee, year), (old_cap, old_carry, used, pending), (employee, year, cap, carry)
                else:
                    shift, day = _id(row.values[1]), _date(row.values[2])
                    available = database.query('SELECT GioBatDau,GioKetThuc FROM CaLamViec WHERE MaCa=? AND TrangThai=1', (shift,))[1]
                    if not available:
                        raise ValueError('Không tìm thấy ca đang hoạt động.')
                    start, end = available[0]
                    _validate_employee_shift_assignment(employee, day, start, end, end < start, database=database)
                    start_at = datetime.combine(day, start)
                    end_at = datetime.combine(day + timedelta(days=end < start), end)
                    intervals = planned_shifts.setdefault(employee, [])
                    if any(start_at < prev_end and end_at > prev_start for prev_start, prev_end in intervals):
                        raise ValueError('Trùng giờ với một ca khác trong tệp.')
                    intervals.append((start_at, end_at))
                    key, row.new = (employee, day, shift), (employee, shift, day, start, end)
            if key in seen:
                raise ValueError('Trùng dữ liệu với dòng trước trong tệp.')
            seen.add(key)
        except ValueError as error:
            row.error = str(error) if not str(error).startswith('Invalid isoformat') else 'Ngày không hợp lệ. Dùng YYYY-MM-DD.'
    return rows


def preview_digest(rows):
    content = [(r.number, r.old, r.new, r.error) for r in rows]
    return hashlib.sha256(json.dumps(content, default=str, ensure_ascii=False).encode()).hexdigest()


def apply_import(tx, kind, rows, token, actor):
    for row in rows:
        if kind == 'employees':
            name, email, start, department = row.new
            create_employee('excel', f'{token}:{row.number}', dict(HoTen=name, Email=email, NgayVaoLam=start,
                            MaPB=department), actor, database=tx)
        elif kind == 'quota':
            _save_leave_quota(*row.new, database=tx)
        else:
            employee, shift, day, start, end = row.new
            tx.execute('INSERT INTO PhanCaNhanVien(MaNV,MaCa,Ngay,NguoiPhan,GioBatDauOverride,GioKetThucOverride) VALUES(?,?,?,?,?,?)',
                       (employee, shift, day, actor, start, end))
    if kind == 'employees':
        assign_codes(tx)
