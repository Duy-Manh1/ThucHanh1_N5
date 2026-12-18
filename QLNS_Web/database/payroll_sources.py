"""Keep payroll revisions in step with their committed SQL Server inputs."""

EFFECTIVE_LEAVE_SQL = """
    SELECT MaNV,TuNgay,DenNgay,SoNgay,LoaiNghi FROM NghiPhep
    WHERE TrangThai IN (N'Đã duyệt',N'Chờ quản lý hủy',N'Chờ nhân sự hủy')
    UNION ALL
    SELECT MaNV,NgayCuTu,NgayCuDen,SoNgayCu,LoaiCu FROM NghiPhep
    WHERE TrangThai IN (N'Chờ quản lý thay đổi',N'Chờ nhân sự thay đổi')
      AND NgayCuTu IS NOT NULL AND NgayCuDen IS NOT NULL AND SoNgayCu IS NOT NULL
"""


def _difference(new, old):
    return f"SELECT * FROM ({new} EXCEPT {old}) added UNION ALL SELECT * FROM ({old} EXCEPT {new}) removed"


def _trigger(tx, table, condition, *, changed=None):
    cte = f";WITH Changed AS ({changed})" if changed else ""
    tx.execute(f"""CREATE OR ALTER TRIGGER dbo.TR_{table}_PayrollSource ON dbo.{table}
        AFTER INSERT, UPDATE, DELETE AS
        BEGIN
            IF ROWCOUNT_BIG()=0 RETURN;
            SET NOCOUNT ON;
            {cte}
            UPDATE k SET TinhLuc=NULL,PhienBan=PhienBan+1
            FROM dbo.LuongKy k
            CROSS APPLY (VALUES(DATEFROMPARTS(k.Nam,k.Thang,1))) first_day(Ngay)
            CROSS APPLY (VALUES(DATEADD(month,1,first_day.Ngay))) next_month(Ngay)
            WHERE k.TrangThai IN (N'Nháp',N'Đã duyệt') AND ({condition});
        END""")


def _dated_trigger(tx, table, columns, day='Ngay', *, where='1=1', overtime_boundary=False):
    new = f"SELECT {columns} FROM inserted WHERE {where}"
    old = f"SELECT {columns} FROM deleted WHERE {where}"
    condition = f"c.{day}>=first_day.Ngay AND c.{day}<next_month.Ngay"
    if overtime_boundary:
        condition += f""" OR (c.{day}>=next_month.Ngay AND c.{day}<DATEADD(month,1,next_month.Ngay)
                AND EXISTS(SELECT 1 FROM TangCaYeuCau t WHERE t.MaNV=c.MaNV
                    AND t.TrangThai=N'Đã xác nhận' AND t.XacNhanLuc IS NOT NULL
                    AND t.BatDau>=first_day.Ngay AND t.BatDau<next_month.Ngay AND t.KetThuc>next_month.Ngay))"""
    _trigger(tx, table, f"EXISTS(SELECT 1 FROM Changed c WHERE {condition})", changed=_difference(new, old))


def _range_trigger(tx, table, inputs, *, inclusive_end=False, source_sql=None):
    # Clip old and new ranges to each period. Ending an employment spell does not change prior months.
    end_expr = "CASE WHEN DenNgay<'99991231' THEN DATEADD(day,1,DenNgay) END" if inclusive_end else "DenNgay"
    source_sql = source_sql or "SELECT * FROM {rows}"
    rows = f"""SELECT {inputs},
        CASE WHEN TuNgay>first_day.Ngay THEN TuNgay ELSE first_day.Ngay END AS TuNgayTrongKy,
        CASE WHEN bounds.DenNgay<next_month.Ngay THEN bounds.DenNgay ELSE next_month.Ngay END AS DenNgayTrongKy
        FROM ({source_sql}) as source_data CROSS APPLY (VALUES({end_expr})) bounds(DenNgay)
        WHERE TuNgay<next_month.Ngay AND (bounds.DenNgay IS NULL OR bounds.DenNgay>first_day.Ngay)"""
    changes = _difference(rows.format(rows='inserted'), rows.format(rows='deleted'))
    _trigger(tx, table, f"EXISTS({changes})")


def ensure_payroll_sources(database):
    with database.transaction() as tx:
        installed = tx.scalar("SELECT OBJECT_ID(N'dbo.TR_DotLamViec_PayrollSource',N'TR')")
        tax_installed = tx.scalar("SELECT OBJECT_ID(N'dbo.TR_PayrollEmployeeTaxProfile_PayrollSource',N'TR')")
        _dated_trigger(tx, 'ChamCong', 'MaNV,Ngay,GioVao,GioRa,TrangThai')
        _dated_trigger(tx, 'ChamCongSuKien', 'MaSuKien,MaNV,NgayCong,ThoiDiem,LoaiSuKien,MaPhanCa,MaKNThayThe', 'NgayCong',
                       where="LoaiSuKien IN (N'in',N'out',N'delete')")
        _dated_trigger(tx, 'TangCaYeuCau', 'MaNV,BatDau,KetThuc,SoGioThucTe', 'BatDau',
                       where="TrangThai=N'Đã xác nhận' AND XacNhanLuc IS NOT NULL")
        _dated_trigger(tx, 'PhanCaNhanVien', 'MaNV,Ngay,MaCa,GioBatDauOverride,GioKetThucOverride', overtime_boundary=True)
        _trigger(tx, 'LichNgayLe', """EXISTS(SELECT 1 FROM Changed c WHERE
            (c.Ngay>=first_day.Ngay AND c.Ngay<next_month.Ngay)
            OR (c.Ngay=next_month.Ngay AND EXISTS(SELECT 1 FROM TangCaYeuCau t
                WHERE t.TrangThai=N'Đã xác nhận' AND t.XacNhanLuc IS NOT NULL
                  AND t.BatDau>=first_day.Ngay AND t.BatDau<next_month.Ngay AND t.KetThuc>next_month.Ngay)))""",
            changed=_difference('SELECT Ngay FROM inserted', 'SELECT Ngay FROM deleted'))
        _range_trigger(tx, 'DotLamViec', 'MaNV')
        _range_trigger(tx, 'LichSuCongTac', 'MaNV,LuongCoBan', inclusive_end=True)
        profile_fields = 'MaNV,TuNgay,LaCuTru,NguoiPhuThuoc,ThamGiaBaoHiem,LuongTinhBaoHiem'
        _trigger(tx, 'PayrollEmployeeTaxProfile', """EXISTS(SELECT 1 FROM Changed c
            WHERE c.TuNgay<=first_day.Ngay
              AND NOT EXISTS(SELECT 1 FROM PayrollEmployeeTaxProfile p WHERE p.MaNV=c.MaNV
                  AND p.TuNgay>c.TuNgay AND p.TuNgay<=first_day.Ngay)
              AND EXISTS(SELECT 1 FROM DotLamViec e WHERE e.MaNV=c.MaNV
                  AND e.TuNgay<next_month.Ngay AND (e.DenNgay IS NULL OR e.DenNgay>first_day.Ngay)))""",
            changed=_difference(f'SELECT {profile_fields} FROM inserted', f'SELECT {profile_fields} FROM deleted'))
        _range_trigger(tx, 'NghiPhep', 'MaNV,SoNgay,LoaiNghi,TuNgay,source_data.DenNgay', inclusive_end=True,
                       source_sql=EFFECTIVE_LEAVE_SQL.replace('FROM NghiPhep', 'FROM {rows}'))
        _trigger(tx, 'LichTuanHieuLuc', """EXISTS(SELECT 1 FROM Changed c WHERE (c.TuNgay<next_month.Ngay
            AND NOT EXISTS(SELECT 1 FROM LichTuanHieuLuc h WHERE h.MaNV=c.MaNV
                AND h.TuNgay>c.TuNgay AND h.TuNgay<=first_day.Ngay))
            OR (c.TuNgay<=next_month.Ngay
                AND NOT EXISTS(SELECT 1 FROM LichTuanHieuLuc h WHERE h.MaNV=c.MaNV
                    AND h.TuNgay>c.TuNgay AND h.TuNgay<=next_month.Ngay)
                AND EXISTS(SELECT 1 FROM TangCaYeuCau t WHERE t.MaNV=c.MaNV
                    AND t.TrangThai=N'Đã xác nhận' AND t.XacNhanLuc IS NOT NULL
                    AND t.BatDau>=first_day.Ngay AND t.BatDau<next_month.Ngay AND t.KetThuc>next_month.Ngay)))""",
            changed=_difference('SELECT MaNV,TuNgay,WeekMask FROM inserted', 'SELECT MaNV,TuNgay,WeekMask FROM deleted'))
        if not installed:
            tx.execute("""UPDATE LuongKy SET TinhLuc=NULL,PhienBan=PhienBan+1
                WHERE TrangThai IN (N'Nháp',N'Đã duyệt') AND TinhLuc IS NOT NULL""")
        elif not tax_installed:
            tx.execute("""UPDATE k SET TinhLuc=NULL,PhienBan=PhienBan+1 FROM LuongKy k
                WHERE k.TrangThai IN (N'Nháp',N'Đã duyệt') AND k.TinhLuc IS NOT NULL
                  AND EXISTS(SELECT 1 FROM Luong l JOIN PayrollResultSnapshot s ON s.MaLuong=l.MaLuong
                    WHERE l.Nam=k.Nam AND l.Thang=k.Thang)""")
