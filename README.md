# Hệ thống quản lý nhân sự · Nhóm 5

**Thực hành 1 · Python 3.12 · Flask · Microsoft SQL Server**

QLNS Web giúp nhân viên tự chấm công, gửi đơn nghỉ phép và xem phiếu lương. Nhân sự và kế toán có thể đối chiếu công, xác nhận thưởng KPI, lập bảng lương và xuất báo cáo theo phòng ban. Các nghiệp vụ dùng chung mã nhân viên để nhóm có thể lần theo dữ liệu từ hồ sơ đến phiếu lương.

[Chạy trên Windows](#chay) · [Kịch bản demo](#demo) · [Kiểm thử](#kiem-thu) · [Minh chứng sử dụng AI](QLNS_Web/docs/AI_EVIDENCE/README.md) · [Tài liệu kỹ thuật](QLNS_Web/README.md)

## 9 chức năng chính

| STT | Chức năng | Thao tác tiêu biểu |
|---:|---|---|
| 1 | Tài khoản và phân quyền | Đăng nhập, đổi mật khẩu, gán vai trò, khóa và mở khóa tài khoản |
| 2 | Phòng ban | Quản lý đơn vị, chức vụ, vị trí và điều chuyển nhân viên |
| 3 | Nhân viên | Tra cứu hồ sơ, quản lý ảnh, tài liệu và lịch sử công tác |
| 4 | Hợp đồng | Soạn dự thảo, lưu phiên bản và theo dõi thời hạn |
| 5 | Chấm công | Ghi nhận giờ vào/ra, nhận diện khuôn mặt qua camera, quản lý ca và tăng ca |
| 6 | Nghỉ phép | Gửi đơn, kiểm tra trùng lịch, duyệt đơn và theo dõi quỹ phép |
| 7 | Tiền lương | Lập bảng lương, đối chiếu, phê duyệt, khóa kỳ và xem phiếu lương |
| 8 | KPI và thưởng hiệu suất | Giao chỉ tiêu, chấm điểm, xác nhận và chuyển thưởng vào kỳ lương |
| 9 | Thống kê và báo cáo | Tổng hợp quỹ lương, tỷ lệ nghỉ việc và chuyên cần, xuất CSV, Excel hoặc PDF |

Dashboard là trang tổng quan dùng chung. Hệ thống phân quyền theo ba vai trò **Quản trị viên** (`ADMIN`), **Nhân sự/Kế toán** (`HR_ACCOUNTANT`) và **Nhân viên** (`EMPLOYEE`).

<a id="chay"></a>

## Chạy trên Windows

Chuẩn bị Git, Python 3.12, SQL Server Express hoặc Developer và Microsoft ODBC Driver 17 hoặc 18 for SQL Server. Có thể dùng SSMS để kiểm tra tên máy chủ và cơ sở dữ liệu.

### 1. Tải mã nguồn và cài thư viện

Mở PowerShell và chạy các lệnh sau. Nếu đã tải mã nguồn, mở PowerShell trong thư mục `QLNS_Web` và bắt đầu từ lệnh tạo môi trường ảo.

```powershell
git clone https://github.com/Duy-Manh1/ThucHanh1_N5.git
cd ThucHanh1_N5\QLNS_Web
py -3.12 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
```

### 2. Cấu hình kết nối

Ví dụ dùng Windows Authentication trên máy đã có cơ sở dữ liệu của nhóm. Sửa tên máy chủ và driver theo máy chạy ứng dụng.

```dotenv
APP_ENV=development
DB_SERVER=localhost\SQLEXPRESS03
DB_NAME=NHANSU_PY
DB_DRIVER=ODBC Driver 17 for SQL Server
DB_WINDOWS_AUTH=true
FACE_ATTENDANCE_MODE=match
```

Tạo hai khóa riêng trong PowerShell rồi chép lần lượt từng kết quả vào `FLASK_SECRET_KEY` và `FACE_ENCRYPTION_KEY` trong tệp `.env` trên máy.

```powershell
& .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_hex(32))"
& .\.venv\Scripts\python.exe -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

> **Nếu đã có khóa, hãy giữ nguyên.** Khi dùng lại cơ sở dữ liệu có mẫu khuôn mặt đã mã hóa, cần đúng khóa cũ để đọc được mẫu. Chỉ đưa [mẫu cấu hình](QLNS_Web/.env.example) lên GitHub. Giữ kín tệp `.env`, khóa API và dữ liệu nhân viên.

### 3. Chọn cách chuẩn bị cơ sở dữ liệu

**Đã có `NHANSU_PY` và schema đã cập nhật** — giữ cấu hình hiện tại và chuyển đến bước 4. Nếu cần nâng cấp schema, dừng ứng dụng, [sao lưu và kiểm tra khả năng khôi phục](QLNS_Web/docs/BACKUP_RESTORE.md) trước khi chạy migration bằng tài khoản có đủ quyền.

```powershell
$env:DB_MIGRATION_WINDOWS_AUTH = 'true'
& .\.venv\Scripts\python.exe -m database.migrate_db
```

**Cài mới để chạy thử** — đặt `DB_NAME=NHANSU_DEMO` trong `.env`, xác nhận đây là tên cơ sở dữ liệu mới và chạy lệnh dưới đây. Tài khoản kết nối cần quyền tạo cơ sở dữ liệu nếu chưa có.

```powershell
& .\.venv\Scripts\python.exe -m database.setup_db
```

Khi khởi tạo mới, lưu mật khẩu tài khoản `admin` được in một lần nếu chưa cấu hình `ADMIN_PASSWORD`. Không dùng lệnh khởi tạo mới để nâng cấp dữ liệu đang sử dụng. Xem [hướng dẫn SQL Server và SSMS](QLNS_Web/docs/SQL_SERVER_SSMS_GUIDE.md) nếu gặp lỗi kết nối.

### 4. Khởi động ứng dụng

```powershell
& .\.venv\Scripts\python.exe app.py
```

Mở [http://127.0.0.1:5000](http://127.0.0.1:5000) và đăng nhập bằng tài khoản ứng dụng. Giữ cửa sổ PowerShell mở trong lúc sử dụng. Nhấn `Ctrl+C` để dừng.

<a id="demo"></a>

## Kịch bản demo từ chấm công đến phiếu lương

1. **Quản trị viên** tạo phòng ban, hồ sơ mẫu và tài khoản nhân viên liên kết với hồ sơ đó.
2. **Nhân viên** đăng ký mẫu khuôn mặt sau khi đồng ý, chấm công vào/ra và gửi một đơn nghỉ phép.
3. **Nhân sự/Kế toán** duyệt đơn, đối chiếu số ngày công và số giờ tăng ca trong kỳ.
4. **Người có quyền duyệt KPI** xác nhận kết quả và kiểm tra khoản thưởng chuyển sang bảng lương.
5. **Kế toán** đối chiếu bảng lương trước khi phê duyệt và khóa kỳ. Nhân viên mở phiếu lương cá nhân để kiểm tra.
6. **Người có quyền xuất báo cáo** chọn cùng kỳ và phòng ban, xuất Excel hoặc PDF rồi đối chiếu với số liệu trên màn hình.

<details>
<summary>Ví dụ đối chiếu lương tháng 11/2026 tại Xuân Hòa</summary>

| Dữ liệu giả lập | Giá trị |
|---|---:|
| Lương cơ bản | 20.000.000 đồng |
| Ngày công thực tế / ngày công chuẩn | 26 / 26 |
| Giờ làm việc chuẩn mỗi ngày | 8 giờ |
| Tăng ca ban ngày vào ngày thường | 10 giờ |
| Tăng ca ban đêm vào ngày thường | 4 giờ |
| Phụ cấp ăn trưa và xăng xe | 1.500.000 đồng |
| Thưởng hiệu suất | 2.000.000 đồng |
| Người phụ thuộc | 1 |

Với 26 ngày công chuẩn, lương giờ tham chiếu là `20.000.000 / (26 × 8) ≈ 96.154 đồng`. Nếu kỳ tính lương dùng hệ số 1,5 cho tăng ca ban ngày vào ngày thường thì 10 giờ tương ứng khoảng **1.442.308 đồng** khi làm tròn ở kết quả cuối.

Kiểm tra số ngày công chuẩn của kỳ trước khi so sánh. Ứng dụng mặc định dùng 22 ngày nếu chưa cấu hình `PAYROLL_STANDARD_WORKDAYS`. Tách riêng 4 giờ tăng ca ban đêm và đối chiếu chính sách của kỳ trước khi tính thực nhận.

[Xem kịch bản lương](QLNS_Web/docs/DEMO_PAYROLL.md) · [Cấu hình chính sách lương](QLNS_Web/docs/PAYROLL_POLICY_GUIDE.md)

</details>

## Nhận diện khuôn mặt và AI

- **Chấm công** — chế độ `match` đối chiếu khuôn mặt với mẫu đã đăng ký. Chế độ `camera` chỉ ghi nhận qua camera. Khi demo, cấp quyền camera cho trình duyệt và bảo đảm máy có thể tải mô hình Human từ jsDelivr.
- **Trợ lý AI** — hỗ trợ soạn dự thảo hợp đồng và diễn giải quy tắc lương. Người phụ trách cần kiểm tra kết quả trước khi sử dụng. Chỉ gửi dữ liệu giả lập cho dịch vụ bên ngoài.
- **Cấu hình nhà cung cấp** — với Anthropic, đặt `AI_PROVIDER=anthropic` và khai báo `ANTHROPIC_API_KEY`. Khi dùng OpenAI, đặt `AI_PROVIDER=openai`, khai báo `OPENAI_API_KEY`, `OPENAI_BASE_URL` và `OPENAI_MODEL` đúng nhà cung cấp. Cấu hình mặc định của nhánh tương thích OpenAI trong [config.py](QLNS_Web/config.py) trỏ đến Gemini.
- **Nhật ký của nhóm** — xem [Phụ lục C](QLNS_Web/docs/AI_EVIDENCE/README.md) để đối chiếu việc sử dụng AI trong phân tích, thiết kế, lập trình và kiểm thử.

<a id="kiem-thu"></a>

## Kiểm thử

Từ thư mục `QLNS_Web`, chạy bộ kiểm thử tự động trên môi trường đã cài thư viện.

```powershell
& .\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

**Kết quả tại [commit 4ebdbb9](https://github.com/Duy-Manh1/ThucHanh1_N5/commit/4ebdbb9)** — 59/59 bài kiểm thử đạt. Các trường hợp kiểm tra gồm phân quyền xuất báo cáo lương, xử lý ca qua đêm và định dạng tỷ lệ trong Excel. Kết nối SQL Server, camera và API bên ngoài cần được kiểm tra riêng trên máy demo.

[Bộ kiểm thử](QLNS_Web/tests/) · [Kế hoạch kiểm thử tích hợp](QLNS_Web/docs/INTEGRATION_TEST_PLAN.md) · [Rà soát bảo mật](QLNS_Web/docs/SECURITY_REVIEW.md)

## Cấu trúc mã nguồn

| Thư mục | Nội dung |
|---|---|
| [routes](QLNS_Web/routes/) | Tiếp nhận yêu cầu từ trình duyệt và trả kết quả |
| [services](QLNS_Web/services/) | Xử lý nghiệp vụ nhân sự, chấm công, lương, KPI, báo cáo và AI |
| [database](QLNS_Web/database/) | Kết nối, khởi tạo và nâng cấp cấu trúc SQL Server |
| [templates](QLNS_Web/templates/) và [static](QLNS_Web/static/) | Giao diện HTML/Jinja, CSS và JavaScript |
| [utils](QLNS_Web/utils/) | Tiện ích dùng chung, phân quyền và xuất tệp |
| [docs](QLNS_Web/docs/) | [Kiến trúc hệ thống](QLNS_Web/docs/SYSTEM_ARCHITECTURE.md), [phạm vi 9 chức năng](QLNS_Web/docs/CAPABILITY_MAP.md) và hướng dẫn vận hành |

## Nhóm thực hiện

Hà Quốc Huy · Nguyễn Tiến Đạt · Nguyễn Duy Mạnh · Triệu Hoàng Mạnh · Lâm Quang Vinh

Nhóm chia mã nguồn thành năm phần để tích hợp trên GitHub.

| Phần | Phạm vi phụ trách |
|---|---|
| 1 | Nền tảng, tài khoản, phân quyền, cơ sở dữ liệu và giao diện chung |
| 2 | Nhân viên, phòng ban và hợp đồng |
| 3 | Chấm công, nhận diện khuôn mặt, ca làm, tăng ca và nghỉ phép |
| 4 | Tiền lương, KPI và thưởng hiệu suất |
| 5 | Dashboard, thống kê, báo cáo và xuất tệp |

[Xem danh sách tệp theo từng phần](QLNS_Web/docs/AI_EVIDENCE/02_SYSTEM_DESIGN/phan-cong.md)
