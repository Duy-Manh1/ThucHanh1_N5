# Báo cáo rà soát QLNS Web

Ngày rà soát: 30/11/2026

## Đã xác minh

- Chạy `python -m unittest discover -s tests -v`: toàn bộ kiểm thử trong thư mục `tests/` đạt.
- `python -m compileall -q .` thành công.
- Ứng dụng import được, đăng ký 43 route; 36 endpoint được tham chiếu từ template đều tồn tại.
- Cả 29 template đều biên dịch được.
- `python -m pip check` không phát hiện dependency bị xung đột.
- Đã tái hiện và sửa lỗi HTTP 500 ở trang `/nhanvien/<id>/tai-lieu`: template truy cập `profile.MaNVHT` nhưng route không truyền `profile`. Trang này cũng chứa form cập nhật hồ sơ không được route xử lý; đã bỏ form sai, còn chỉnh hồ sơ tại trang hồ sơ cá nhân. Có test render trang với SQL giả để ngăn lỗi quay lại.
- Hai test cũ đã được sửa để đọc mã nguồn UTF-8 có BOM và đối chiếu đúng ánh xạ vai trò hiện hành.

## Chưa thể xác minh trong môi trường này

- SQL Server thực tế: không kết nối được instance cấu hình `localhost\\SQLEXPRESS03` từ môi trường rà soát (ODBC báo lỗi thiết lập TLS/kết nối). Vì vậy chưa chạy migration, truy vấn nghiệp vụ, cài schema mới, phân quyền SQL hay kiểm thử đồng thời trên database thật.
- Các tích hợp cần dịch vụ/thiết bị thật như SMTP/OTP, AI, OCR, camera/khuôn mặt và xuất tài liệu cần được kiểm thử riêng với cấu hình tương ứng.
- Bộ test hiện có chủ yếu là unit/static-contract và một HTTP smoke test có mock; chưa bao phủ end-to-end tất cả nghiệp vụ, vai trò và luồng dữ liệu.

## Lưu ý cấu trúc

Các module gốc như `db.py`, `payroll.py`, `routes/attendance.py` và `services/attendance_service.py` là lớp tương thích import tới module mới. Giữ chúng cho tới khi xác minh không còn script hoặc môi trường cũ sử dụng; xóa ngay có thể làm hỏng lệnh/consumer cũ.

## Lệnh kiểm tra

```powershell
& .\.venv\Scripts\python.exe -m unittest discover -s tests -v
& .\.venv\Scripts\python.exe -m compileall -q .
& .\.venv\Scripts\python.exe -m pip check
```

## Lệnh khởi chạy trên Windows

Tại thư mục dự án, cài dependency và tạo `.env` từ `.env.example` nếu máy chưa có:

```powershell
Set-Location 'C:\Users\MANH\Downloads\QLNS_Web'
python -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Cấu hình `.env` cho đúng SQL Server. Database mới dùng `& .\.venv\Scripts\python.exe -m database.setup_db`; database đang có dữ liệu phải backup, dừng web workers và dùng migration account chạy `& .\.venv\Scripts\python.exe -m database.migrate_db`. Chỉ mở web sau khi lệnh khởi tạo/nâng cấp báo thành công:

```powershell
& .\.venv\Scripts\python.exe app.py
```

Mở `http://127.0.0.1:5000`. Không chạy `setup_db` trên database đang sử dụng như cách nâng cấp.