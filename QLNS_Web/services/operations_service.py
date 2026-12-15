from datetime import datetime, time, timedelta

from database import db
from services.attendance.leave_service import EFFECTIVE_LEAVE_SQL
from services.attendance.work_schedule import expected_days_cte, next_month
from services.contract_status_service import sync_contract_statuses


CHECKLISTS = {
    'entry': ('Kiểm tra hồ sơ tiếp nhận', 'Chuẩn bị thiết bị và bàn giao', 'Cấp tài khoản và quyền'),
    'exit': ('Hoàn tất hồ sơ nghỉ việc', 'Bàn giao công việc và tài sản',
             'Thu hồi tài khoản và quyền', 'Đối soát lương kỳ cuối'),
}


def due_status(due, today):
    if due < today:
        return 'Quá hạn'
    return 'Đến hạn hôm nay' if due == today else 'Sắp đến hạn'


def assigned_contracts(database, actor, today, include_unassigned):
    sync_contract_statuses(database, today=today)
    return database.query("""SELECT h.MaHD,n.HoTen,h.NgayKetThuc,h.TrangThai
        FROM HopDong h JOIN NhanVien n ON n.MaNV=h.MaNV
        LEFT JOIN TaiKhoan approver ON approver.TenDangNhap=h.NguoiDuyet AND approver.TrangThai=1
        LEFT JOIN TaiKhoan drafter ON drafter.TenDangNhap=h.NguoiLap AND drafter.TrangThai=1
        WHERE h.TrangThai IN (N'Đã ký',N'Còn hiệu lực',N'Hết hạn') AND h.NgayKetThuc BETWEEN ? AND ?
        AND (COALESCE(approver.TenDangNhap,drafter.TenDangNhap)=? OR
             (approver.TenDangNhap IS NULL AND drafter.TenDangNhap IS NULL AND ?=1))
        ORDER BY h.NgayKetThuc,h.MaHD""",
        (today - timedelta(days=30), today + timedelta(days=30), actor, int(include_unassigned)))[1]


def due_checklist_count(database, actor, today):
    return database.scalar('''SELECT COUNT(*) FROM ViecNhanSu v JOIN TaiKhoan t ON t.MaTK=v.PhuTrachMaTK
        WHERE t.TenDangNhap=? AND v.Han<=? AND v.HoanTatLuc IS NULL''', (actor, today))


def payroll_issues(first, today, database=db, *, now=None):
    end = next_month(first)
    calendar, days_off = expected_days_cte()
    _, punches = database.query(f"""{calendar}, ReviewDays AS (
        SELECT d.MaNV,n.HoTen,d.WorkDate,c.MaCC,c.GioVao,c.GioRa FROM ExpectedDays d
        JOIN NhanVien n ON n.MaNV=d.MaNV LEFT JOIN ChamCong c ON c.MaNV=d.MaNV AND c.Ngay=d.WorkDate
        WHERE (c.MaCC IS NULL OR c.TrangThai IN (N'Đi làm',N'Đi muộn'))
          AND NOT EXISTS(SELECT 1 FROM ({EFFECTIVE_LEAVE_SQL}) p WHERE p.MaNV=d.MaNV
                         AND d.WorkDate BETWEEN p.TuNgay AND p.DenNgay)
    )
        SELECT d.MaNV,d.HoTen,d.WorkDate,CASE WHEN d.MaCC IS NULL THEN N'Chưa có lượt chấm'
            ELSE N'Thiếu giờ vào hoặc giờ ra' END AS Detail,CAST(NULL AS bigint) AS Assignment
        FROM ReviewDays d WHERE (d.GioVao IS NULL OR d.GioRa IS NULL)
            AND NOT EXISTS(SELECT 1 FROM PhanCaNhanVien p WHERE p.MaNV=d.MaNV AND p.Ngay=d.WorkDate)
        UNION ALL
        SELECT d.MaNV,d.HoTen,d.WorkDate,CONCAT(c.TenCa,N' · ',CASE WHEN counts.Total=0
            THEN N'Chưa có lượt chấm gắn ca' ELSE N'Thiếu giờ vào hoặc giờ ra' END),p.MaPhanCa
        FROM ReviewDays d JOIN PhanCaNhanVien p ON p.MaNV=d.MaNV AND p.Ngay=d.WorkDate
        JOIN CaLamViec c ON c.MaCa=p.MaCa
        CROSS APPLY(VALUES(COALESCE(p.GioBatDauOverride,c.GioBatDau),COALESCE(p.GioKetThucOverride,c.GioKetThuc))) s(BatDau,KetThuc)
        CROSS APPLY(SELECT COUNT(*) AS Total,
          COUNT(CASE WHEN e.LoaiSuKien=N'in' THEN 1 END) AS CheckIns,
          MAX(CASE WHEN e.LoaiSuKien=N'in' THEN e.ThoiDiem END) AS LastIn,
          MAX(CASE WHEN e.LoaiSuKien=N'out' THEN e.ThoiDiem END) AS LastOut
          FROM ChamCongSuKienHieuLuc e WHERE e.MaPhanCa=p.MaPhanCa) counts
        WHERE (counts.Total=0 OR counts.CheckIns*2<>counts.Total OR counts.LastOut<counts.LastIn)
          AND DATEADD(second,DATEDIFF(second,CAST('00:00' AS time),s.KetThuc),
            CAST(DATEADD(day,IIF(s.KetThuc<s.BatDau,1,0),d.WorkDate) AS datetime2))<=?
        ORDER BY WorkDate,HoTen,Assignment OPTION(MAXRECURSION 31)""",
        (first, end, first, end, today - timedelta(days=1), *days_off, now or datetime.combine(today,time.min)))
    _, leave = database.query("""SELECT p.MaNP,n.HoTen,p.TuNgay,p.TrangThai FROM NghiPhep p
        JOIN NhanVien n ON n.MaNV=p.MaNV WHERE p.TrangThai LIKE N'Chờ%'
        AND ((p.TuNgay<? AND p.DenNgay>=?) OR (p.NgayCuTu<? AND p.NgayCuDen>=?))
        ORDER BY p.TuNgay,p.MaNP""", (end, first, end, first))
    _, exits = database.query("""SELECT d.MaNV,n.HoTen,d.DenNgay,N'Đối soát lương kỳ cuối'
        FROM DotLamViec d JOIN NhanVien n ON n.MaNV=d.MaNV
        WHERE d.DenNgay>=? AND d.DenNgay<? ORDER BY d.DenNgay,n.HoTen""", (first, end))
    _, items = database.query("""SELECT p.MaKhoan,n.HoTen,p.Ten,p.SoTien,a.NguoiXacNhan
        FROM PayrollItem p JOIN NhanVien n ON n.MaNV=p.MaNV
        LEFT JOIN XacNhanKhoanLuong a ON a.MaKhoan=p.MaKhoan WHERE p.Nam=? AND p.Thang=?
        ORDER BY IIF(a.MaKhoan IS NULL,0,1),p.MaKhoan""", (first.year, first.month))
    policy = database.scalar("""SELECT TOP 1 Ten FROM PayrollPolicyVersion WHERE TrangThai=N'Đã duyệt'
        AND NgayHieuLuc<=? ORDER BY NgayHieuLuc DESC,MaChinhSach DESC""", (first,))
    return punches, leave, exits, items, policy


def confirm_payroll_item(database, item, first, actor):
    with database.transaction() as tx:
        status = tx.scalar('SELECT TrangThai FROM LuongKy WITH (UPDLOCK,HOLDLOCK) WHERE Nam=? AND Thang=?',
                           (first.year, first.month))
        if status == 'Đã khóa':
            raise ValueError('Kỳ lương đã khóa.')
        if not tx.scalar('SELECT MaKhoan FROM PayrollItem WITH (UPDLOCK,HOLDLOCK) WHERE MaKhoan=? AND Nam=? AND Thang=?',
                         (item, first.year, first.month)):
            raise ValueError('Khoản điều chỉnh không thuộc kỳ lương này.')
        tx.execute('''INSERT INTO XacNhanKhoanLuong(MaKhoan,NguoiXacNhan) SELECT ?,?
                      WHERE NOT EXISTS(SELECT 1 FROM XacNhanKhoanLuong WHERE MaKhoan=?)''', (item, actor, item))


def start_checklist(database, employee, group, owner, due, actor):
    with database.transaction() as tx:
        if not tx.scalar('SELECT MaNV FROM NhanVien WITH (UPDLOCK,HOLDLOCK) WHERE MaNV=?', (employee,)):
            raise ValueError('Không tìm thấy nhân viên.')
        owner_name = tx.scalar('SELECT TenDangNhap FROM TaiKhoan WITH (HOLDLOCK) WHERE MaTK=? AND TrangThai=1', (owner,))
        if not owner_name:
            raise ValueError('Tài khoản phụ trách không còn hoạt động.')
        if tx.scalar('SELECT COUNT(*) FROM ViecNhanSu WHERE MaNV=? AND Nhom=? AND HoanTatLuc IS NULL', (employee, group)):
            raise ValueError('Checklist này còn việc đang mở.')
        tx.execute_batches([('INSERT INTO ViecNhanSu(MaNV,Nhom,Ten,PhuTrach,PhuTrachMaTK,Han,NguoiGiao) VALUES(?,?,?,?,?,?,?)',
                             [(employee, group, task, owner_name, owner, due, actor) for task in CHECKLISTS[group]])])
