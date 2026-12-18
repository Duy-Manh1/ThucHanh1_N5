from database import db
from services.attendance.attendance_service import today_vietnam


def sync_contract_statuses(database=db, *, today=None):
    with database.transaction() as tx:
        tx.execute("""DECLARE @today DATE=?;
            DECLARE @renewals TABLE (MaHD INT, TrangThaiCu NVARCHAR(30), TrangThaiMoi NVARCHAR(30), MaHDMoi INT);

            UPDATE h SET TrangThai=state.TrangThai
            OUTPUT inserted.MaHD,deleted.TrangThai,inserted.TrangThai,replacement.MaHD INTO @renewals
            FROM dbo.HopDong h
            CROSS APPLY (
                SELECT TOP (1) child.MaHD,child.NgayBatDau FROM dbo.HopDong child
                WHERE child.HopDongGoc=h.MaHD AND child.MaNV=h.MaNV AND child.NgayKy IS NOT NULL
                  AND child.TrangThai IN (N'Đã ký',N'Còn hiệu lực',N'Hết hạn',N'Đã gia hạn',N'Đã chấm dứt')
                ORDER BY child.NgayBatDau,child.MaHD
            ) replacement
            CROSS APPLY (VALUES(CASE
                WHEN replacement.NgayBatDau<=@today THEN N'Đã gia hạn'
                WHEN h.NgayKetThuc<@today THEN N'Hết hạn'
                WHEN h.NgayBatDau>@today THEN N'Đã ký'
                ELSE N'Còn hiệu lực' END)) state(TrangThai)
            WHERE (replacement.NgayBatDau<=@today AND h.TrangThai IN (N'Đã ký',N'Còn hiệu lực',N'Hết hạn'))
               OR (replacement.NgayBatDau>@today AND h.TrangThai=N'Đã gia hạn');

            INSERT INTO dbo.LichSuHopDong(MaHD,HanhDong,TrangThaiCu,TrangThaiMoi,ChiTiet,NguoiThucHien)
            SELECT MaHD,CASE WHEN TrangThaiMoi=N'Đã gia hạn' THEN N'gia_han_hoan_tat' ELSE N'khoi_phuc_hieu_luc' END,
                TrangThaiCu,TrangThaiMoi,CONCAT(N'Đồng bộ theo ngày hiệu lực hợp đồng #',MaHDMoi),N'system'
            FROM @renewals;

            UPDATE dbo.HopDong SET TrangThai=N'Hết hạn'
            WHERE TrangThai IN (N'Còn hiệu lực',N'Đã ký') AND NgayKetThuc<@today;
            UPDATE dbo.HopDong SET TrangThai=N'Còn hiệu lực'
            WHERE TrangThai=N'Đã ký' AND NgayBatDau<=@today AND (NgayKetThuc IS NULL OR NgayKetThuc>=@today);
        """, (today or today_vietnam(),))
