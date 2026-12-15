def ensure_operations(db):
    db.execute("""IF OBJECT_ID('ViecNhanSu','U') IS NULL CREATE TABLE ViecNhanSu(
        MaViec BIGINT IDENTITY PRIMARY KEY,MaNV INT NOT NULL REFERENCES NhanVien(MaNV),
        Nhom VARCHAR(8) NOT NULL CHECK(Nhom IN ('entry','exit')),Ten NVARCHAR(150) NOT NULL,
        PhuTrach NVARCHAR(50) NOT NULL,Han DATE NOT NULL,NguoiGiao NVARCHAR(50) NOT NULL,
        HoanTatLuc DATETIME2 NULL,HoanTatBoi NVARCHAR(50) NULL,
        TaoLuc DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME())""")
    db.execute("""IF NOT EXISTS(SELECT 1 FROM sys.indexes WHERE object_id=OBJECT_ID('ViecNhanSu')
        AND name='IX_ViecNhanSu_Han') CREATE INDEX IX_ViecNhanSu_Han ON ViecNhanSu(PhuTrach,Han)
        WHERE HoanTatLuc IS NULL""")
    db.execute("""IF OBJECT_ID('NhapExcelCho','U') IS NULL CREATE TABLE NhapExcelCho(
        MaNhap CHAR(32) PRIMARY KEY,NguoiTao NVARCHAR(50) NOT NULL,Loai VARCHAR(12) NOT NULL,
        Tep VARBINARY(MAX) NOT NULL,MaXemTruoc CHAR(64) NOT NULL,HetHan DATETIME2 NOT NULL)""")
    db.execute("""IF OBJECT_ID('XacNhanKhoanLuong','U') IS NULL CREATE TABLE XacNhanKhoanLuong(
        MaKhoan BIGINT PRIMARY KEY REFERENCES PayrollItem(MaKhoan) ON DELETE CASCADE,
        NguoiXacNhan NVARCHAR(50) NOT NULL,XacNhanLuc DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME())""")
    db.execute("""IF OBJECT_ID('XacMinhTepHopDong','U') IS NULL CREATE TABLE XacMinhTepHopDong(
        MaTep INT PRIMARY KEY REFERENCES TepHopDong(MaTep) ON DELETE CASCADE,
        ChuKy VARBINARY(MAX) NOT NULL,MaBam CHAR(64) NOT NULL,ChungThu NVARCHAR(MAX) NOT NULL,
        NguoiXacMinh NVARCHAR(50) NOT NULL,XacMinhLuc DATETIME2 NOT NULL DEFAULT SYSUTCDATETIME())""")
    db.execute("""IF COL_LENGTH('ChamCongSuKien','MaPhanCa') IS NULL
        ALTER TABLE ChamCongSuKien ADD MaPhanCa BIGINT NULL REFERENCES PhanCaNhanVien(MaPhanCa)""")
    db.execute("""IF COL_LENGTH('ChamCongSuKien','MaKNThayThe') IS NULL
        ALTER TABLE ChamCongSuKien ADD MaKNThayThe INT NULL REFERENCES KhieuNaiChamCong(MaKN)""")
    db.execute("""CREATE OR ALTER VIEW dbo.ChamCongSuKienHieuLuc AS
        SELECT e.MaSuKien,e.MaNV,e.NgayCong,e.MaPhanCa,e.ThoiDiem,e.LoaiSuKien
        FROM dbo.ChamCongSuKien e
        WHERE e.MaKNThayThe IS NULL AND e.LoaiSuKien IN (N'in',N'out')
          AND (e.Nguon<>N'legacy' OR NOT EXISTS(SELECT 1 FROM dbo.ChamCongSuKien earlier
            WHERE earlier.MaNV=e.MaNV AND earlier.NgayCong=e.NgayCong AND earlier.MaSuKien<e.MaSuKien
              AND earlier.Nguon<>N'legacy' AND earlier.LoaiSuKien IN(N'in',N'out')))
          AND e.MaSuKien>ISNULL((SELECT MAX(x.MaSuKien) FROM dbo.ChamCongSuKien x
            WHERE x.MaNV=e.MaNV AND x.NgayCong=e.NgayCong AND x.LoaiSuKien=N'delete'),0)""")
    db.execute("""IF NOT EXISTS(SELECT 1 FROM sys.indexes WHERE object_id=OBJECT_ID('ChamCongSuKien')
        AND name='IX_ChamCongSuKien_PhanCa') CREATE INDEX IX_ChamCongSuKien_PhanCa
        ON ChamCongSuKien(MaPhanCa,MaSuKien) INCLUDE(LoaiSuKien,ThoiDiem) WHERE MaPhanCa IS NOT NULL""")


def ensure_checklist_owner_ids(database):
    with database.transaction() as tx:
        tx.execute("""IF COL_LENGTH('dbo.TaiKhoan','MaTK') IS NULL
            ALTER TABLE dbo.TaiKhoan ADD MaTK INT IDENTITY(1,1) NOT NULL
            CONSTRAINT UQ_TaiKhoan_MaTK UNIQUE""")
        # Leave unknown creation dates unset so old tasks cannot be linked to a reused login.
        tx.execute("""IF COL_LENGTH('dbo.TaiKhoan','NgayTao') IS NULL
            ALTER TABLE dbo.TaiKhoan ADD NgayTao DATETIME2 NULL
            CONSTRAINT DF_TaiKhoan_NgayTao DEFAULT SYSUTCDATETIME()""")
        if tx.scalar("SELECT COL_LENGTH('ViecNhanSu','PhuTrachMaTK')") is None:
            tx.execute("ALTER TABLE ViecNhanSu ADD PhuTrachMaTK INT NULL REFERENCES TaiKhoan(MaTK) ON DELETE SET NULL")
            tx.execute("""UPDATE v SET PhuTrachMaTK=t.MaTK FROM ViecNhanSu v JOIN TaiKhoan t
                ON t.TenDangNhap=v.PhuTrach AND t.NgayTao<=v.TaoLuc""")
        tx.execute("""IF NOT EXISTS(SELECT 1 FROM sys.indexes WHERE object_id=OBJECT_ID('ViecNhanSu')
            AND name='IX_ViecNhanSu_PhuTrachMaTK') CREATE INDEX IX_ViecNhanSu_PhuTrachMaTK
            ON ViecNhanSu(PhuTrachMaTK,Han) WHERE HoanTatLuc IS NULL""")


def reconcile_existing_shift_deviations(db):
    """Repair daily counters only when every scheduled shift has a recorded pair."""
    db.execute("""WITH Planned AS (
        SELECT p.MaPhanCa,p.MaNV,p.Ngay,c.PhutAnHan,COUNT(*) OVER(PARTITION BY p.MaNV,p.Ngay) AS ShiftCount,
            COALESCE(p.GioBatDauOverride,c.GioBatDau) AS FirstTime,COALESCE(p.GioKetThucOverride,c.GioKetThuc) AS LastTime
        FROM PhanCaNhanVien p JOIN CaLamViec c ON c.MaCa=p.MaCa
    ), Metrics AS (
        SELECT p.MaNV,p.Ngay,p.ShiftCount,
            DATEDIFF(second,bounds.Starts,punches.FirstIn)/60-p.PhutAnHan AS Late,
            DATEDIFF(second,punches.LastOut,bounds.Ends)/60 AS Early
        FROM Planned p
        CROSS APPLY (VALUES(
            DATEADD(second,DATEDIFF(second,CAST('00:00' AS time),p.FirstTime),CAST(p.Ngay AS datetime2)),
            DATEADD(second,DATEDIFF(second,CAST('00:00' AS time),p.LastTime),
                CAST(DATEADD(day,IIF(p.LastTime<p.FirstTime,1,0),p.Ngay) AS datetime2)))) bounds(Starts,Ends)
        CROSS APPLY (SELECT MIN(CASE WHEN e.LoaiSuKien=N'in' THEN e.ThoiDiem END) AS FirstIn,
                            MAX(CASE WHEN e.LoaiSuKien=N'in' THEN e.ThoiDiem END) AS LastIn,
                            MAX(CASE WHEN e.LoaiSuKien=N'out' THEN e.ThoiDiem END) AS LastOut,
                            SUM(CASE WHEN e.LoaiSuKien=N'in' THEN 1 ELSE -1 END) AS Balance
                     FROM ChamCongSuKienHieuLuc e WHERE e.MaPhanCa=p.MaPhanCa) punches
        WHERE p.ShiftCount>1 AND punches.LastOut>=punches.LastIn AND punches.Balance=0
    ), Totals AS (
        SELECT MaNV,Ngay,SUM(IIF(Late>0,Late,0)) AS Late,SUM(IIF(Early>0,Early,0)) AS Early
        FROM Metrics GROUP BY MaNV,Ngay HAVING COUNT(*)=MAX(ShiftCount)
    ) UPDATE c SET SoPhutMuon=t.Late,SoPhutVeSom=t.Early,
          TrangThai=CASE WHEN t.Late>0 AND NOT EXISTS(SELECT 1 FROM NhatKyChamCong j
              WHERE j.MaCC=c.MaCC AND j.ThaoTac=N'edit_status') THEN N'Đi muộn' ELSE c.TrangThai END
        FROM ChamCong c JOIN Totals t ON t.MaNV=c.MaNV AND t.Ngay=c.Ngay
        WHERE c.TrangThai IN (N'Đi làm',N'Đi muộn') AND (c.SoPhutMuon<>t.Late OR c.SoPhutVeSom<>t.Early)""")
