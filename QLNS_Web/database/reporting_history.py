def department_at(employee, day):
    """SQL APPLY for the effective department, including transfers recorded before synchronization."""
    return f"""OUTER APPLY (
        SELECT TOP (1) Source.MaPB
        FROM (
            SELECT h.MaPB,h.TuNgay AS EffectiveDate,h.TaoLuc AS RecordedAt,1 AS Priority,h.MaLichSu AS RecordId
            FROM LichSuCongTac h
            WHERE h.MaNV={employee} AND h.TuNgay<={day}
              AND (h.DenNgay IS NULL OR h.DenNgay>={day})
            UNION ALL
            SELECT t.MaPB_Moi,CONVERT(date,t.ThoiDiemChuyen),DATEADD(hour,-7,t.ThoiDiemChuyen),0,t.MaDieuChuyen
            FROM LichSuDieuChuyen t
            WHERE t.MaNV={employee} AND t.DaDongBoCongTac=0 AND t.ThoiDiemChuyen<DATEADD(day,1,{day})
        ) Source
        ORDER BY Source.EffectiveDate DESC,Source.RecordedAt DESC,Source.Priority DESC,Source.RecordId DESC
    ) historical_department"""


PAYROLL_DEPARTMENT_SOURCE = """
    CROSS APPLY (VALUES(DATEFROMPARTS(l.Nam,l.Thang,1),EOMONTH(DATEFROMPARTS(l.Nam,l.Thang,1))))
        period_dates(FirstDay,LastDay)
    OUTER APPLY (
        SELECT TOP (1) e.TuNgay,e.DenNgay FROM DotLamViec e
        WHERE e.MaNV=l.MaNV AND e.TuNgay<=period_dates.LastDay
          AND (e.DenNgay IS NULL OR e.DenNgay>=period_dates.FirstDay)
        ORDER BY e.TuNgay DESC
    ) employment
    CROSS APPLY (VALUES(CASE WHEN employment.TuNgay IS NULL THEN NULL
          WHEN employment.DenNgay<=period_dates.LastDay THEN DATEADD(day,-1,employment.DenNgay)
          ELSE period_dates.LastDay END)) reference_date(WorkDate)
    """ + department_at("l.MaNV", "reference_date.WorkDate")

WRITE_JOB_HISTORY = """
    DECLARE @current_start date;
    SELECT @current_start=MAX(TuNgay) FROM LichSuCongTac WHERE MaNV=@employee AND DenNgay IS NULL;
    IF @effective<@current_start OR EXISTS(
        SELECT 1 FROM LichSuDieuChuyen WHERE MaNV=@employee
          AND ThoiDiemChuyen>=DATEADD(day,1,@effective)
    ) THROW 51056,N'Ngày hiệu lực không được trước mốc công tác hiện tại.',1;
    IF @effective=@current_start
        UPDATE h SET MaPB=n.MaPB,MaCV=n.MaCV,MaViTri=n.MaViTri,MaQuanLy=q.MaQuanLy,
            LuongCoBan=n.LuongCoBan,NguoiCapNhat=@actor,LyDo=@reason,TaoLuc=SYSUTCDATETIME()
        FROM LichSuCongTac h JOIN NhanVien n ON n.MaNV=h.MaNV
        LEFT JOIN QuanLyTrucTiep q ON q.MaNV=n.MaNV WHERE h.MaNV=@employee AND h.DenNgay IS NULL;
    ELSE BEGIN
        UPDATE LichSuCongTac SET DenNgay=DATEADD(day,-1,@effective) WHERE MaNV=@employee AND DenNgay IS NULL;
        INSERT INTO LichSuCongTac(MaNV,TuNgay,MaPB,MaCV,MaViTri,MaQuanLy,LuongCoBan,NguoiCapNhat,LyDo)
        SELECT n.MaNV,@effective,n.MaPB,n.MaCV,n.MaViTri,q.MaQuanLy,n.LuongCoBan,@actor,@reason
        FROM NhanVien n LEFT JOIN QuanLyTrucTiep q ON q.MaNV=n.MaNV WHERE n.MaNV=@employee;
    END;
"""


def ensure_reporting_history(db):
    db.execute("""
        IF OBJECT_ID('LichSuDieuChuyen','U') IS NULL
        CREATE TABLE LichSuDieuChuyen(
            MaDieuChuyen INT IDENTITY PRIMARY KEY,MaNV INT NOT NULL REFERENCES NhanVien(MaNV),
            MaPB_Cu INT NULL REFERENCES PhongBan(MaPB),MaPB_Moi INT NOT NULL REFERENCES PhongBan(MaPB),
            ThoiDiemChuyen DATETIME2(0) NOT NULL,LyDo NVARCHAR(500) NULL,NguoiThucHien NVARCHAR(100) NULL)
    """)
    db.execute("""
        IF COL_LENGTH('LichSuDieuChuyen','DaDongBoCongTac') IS NULL ALTER TABLE LichSuDieuChuyen
            ADD DaDongBoCongTac BIT NOT NULL CONSTRAINT DF_DieuChuyen_DaDongBoCongTac DEFAULT 0
    """)
    db.execute("""
        IF OBJECT_ID('DotLamViec','U') IS NULL
        CREATE TABLE DotLamViec(
            MaNV INT NOT NULL REFERENCES NhanVien(MaNV) ON DELETE CASCADE,
            TuNgay DATE NOT NULL,DenNgay DATE NULL,
            CONSTRAINT PK_DotLamViec PRIMARY KEY(MaNV,TuNgay),
            CONSTRAINT CK_DotLamViec_Ngay CHECK(DenNgay IS NULL OR DenNgay>TuNgay))
    """)
    db.execute("""
        IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE object_id=OBJECT_ID('DotLamViec')
                       AND name='UX_DotLamViec_DangMo')
        CREATE UNIQUE INDEX UX_DotLamViec_DangMo ON DotLamViec(MaNV) WHERE DenNgay IS NULL
    """)
    db.execute("""
        INSERT INTO DotLamViec(MaNV,TuNgay,DenNgay)
        SELECT n.MaNV,n.NgayVaoLam,n.NgayNghiViec FROM NhanVien n
        WHERE n.NgayVaoLam IS NOT NULL
          AND (n.NgayNghiViec>n.NgayVaoLam OR (n.NgayNghiViec IS NULL AND n.TrangThai=N'Đang làm'))
          AND NOT EXISTS(SELECT 1 FROM DotLamViec e WHERE e.MaNV=n.MaNV)
    """)
    db.execute("""
        IF COL_LENGTH('Luong','MaPBKyLuong') IS NULL ALTER TABLE Luong ADD MaPBKyLuong INT NULL;
        IF COL_LENGTH('Luong','DaChotPhongBan') IS NULL ALTER TABLE Luong
            ADD DaChotPhongBan BIT NOT NULL CONSTRAINT DF_Luong_DaChotPhongBan DEFAULT 0;
    """)
    db.execute(f"""
        UPDATE l SET MaPBKyLuong=historical_department.MaPB,DaChotPhongBan=1
        FROM Luong l JOIN LuongKy k ON k.Nam=l.Nam AND k.Thang=l.Thang
        {PAYROLL_DEPARTMENT_SOURCE}
        WHERE k.TrangThai=N'Đã khóa' AND l.DaChotPhongBan=0 AND historical_department.MaPB IS NOT NULL
    """)
