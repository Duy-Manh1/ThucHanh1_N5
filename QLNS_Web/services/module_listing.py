from database import db
from utils.app_catalog import MODULES

PAGE_SIZE = 50

# Aliases from the fixed catalog queries. User input is always a bound value.
_LISTING = {
    "nhanvien": ("[_id] DESC", ("Mã NV",)),
    "phongban": ("[Mã PB] DESC", ("Mã PB", "Tên phòng ban", "Ký hiệu", "Đơn vị", "Cấp trên", "Người phụ trách", "Trạng thái")),
    "donvi": ("[Tên đơn vị],[Mã đơn vị]", ("Mã đơn vị", "Tên đơn vị", "Đơn vị cấp trên", "Trạng thái")),
    "vitri": ("[Vị trí],[Mã vị trí]", ("Mã vị trí", "Vị trí", "Phòng ban", "Mô tả", "Trạng thái")),
    "chucvu": ("[Mã CV] DESC", ("Mã CV", "Tên chức vụ", "Mô tả")),
    "hopdong": ("[Mã HĐ] DESC", ("Mã HĐ", "Nhân viên", "Loại", "Bắt đầu", "Kết thúc", "Lương HĐ", "Trạng thái")),
}


def list_module_rows(key, search="", *, page=None, team_id=None):
    order, search_columns = _LISTING[key]
    base, _ = MODULES[key]["sql"].rsplit(" ORDER BY ", 1)
    sql = f"SELECT listing.* FROM ({base}) listing WHERE 1=1"
    params = []
    if key == "nhanvien" and team_id is not None:
        sql += """ AND (listing.[_id]=? OR EXISTS(
            SELECT 1 FROM QuanLyTrucTiep q WHERE q.MaNV=listing.[_id] AND q.MaQuanLy=?))"""
        params.extend((team_id, team_id))
    if search:
        values = [f"CONVERT(nvarchar(max),listing.[{column}])" for column in search_columns]
        searchable = values[0] if len(values) == 1 else "CONCAT_WS(N' ', " + ", ".join(values) + ")"
        sql += f" AND CHARINDEX(LOWER(CAST(? AS nvarchar(4000))),LOWER({searchable}))>0"
        params.append(search)
    sql += f" ORDER BY {order}"
    if page is not None:
        sql += " OFFSET ? ROWS FETCH NEXT ? ROWS ONLY"
        params.extend(((page - 1) * PAGE_SIZE, PAGE_SIZE + 1))
    return db.query(sql, params)


def audit_contract_ids(contract_ids):
    # Bound the size of each SQL batch for large exports.
    for offset in range(0, len(contract_ids), 1000):
        ids = contract_ids[offset:offset + 1000]
        placeholders = ",".join("?" for _ in ids)
        yield from (row[0] for row in db.query(
            f"SELECT DISTINCT MaNV FROM HopDong WHERE MaHD IN ({placeholders})", ids,
        )[1])
