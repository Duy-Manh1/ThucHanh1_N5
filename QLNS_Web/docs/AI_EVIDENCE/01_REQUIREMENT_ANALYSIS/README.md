# 01. Khảo sát và phân tích yêu cầu hệ thống quản lý nhân sự

**Mốc khảo sát theo tài liệu nhóm** · 17/09/2026  
**Rà soát phạm vi cùng ChatGPT** · 22/12/2026

## Mục tiêu và đối tượng sử dụng

Nhóm cần quản lý hồ sơ, công, phép, KPI và lương theo cùng một mã nhân viên. Khi đối chiếu phiếu lương, người có quyền cần xác định được số ngày công, khoản thưởng và các điều chỉnh đã dùng để tính lương.

| Người dùng | Nhu cầu chính |
|---|---|
| Quản trị viên | Cấp và thu hồi quyền, khóa tài khoản, kiểm tra phạm vi truy cập. |
| Nhân sự/Kế toán | Cập nhật hồ sơ, hợp đồng, lịch làm việc và xử lý công, phép, KPI, lương, báo cáo theo quyền được cấp. |
| Nhân viên | Xem thông tin cá nhân, chấm công, gửi và theo dõi đơn nghỉ, kiểm tra kết quả KPI và phiếu lương của mình. |

## Yêu cầu và tiêu chí kiểm tra cho 9 chức năng

Phạm vi dựa trên [bản đồ chức năng](../../CAPABILITY_MAP.md). Dashboard là trang tổng quan chung. Các tình huống dưới đây dùng dữ liệu giả lập và là tiêu chí để nhóm kiểm tra khi demo.

| Chức năng và mã xử lý | Yêu cầu nghiệp vụ | Tình huống và kết quả mong đợi |
|---|---|---|
| 1. [Tài khoản và phân quyền](../../../routes/auth_routes.py) | Đăng nhập, đổi mật khẩu, gán vai trò, khóa và mở khóa tài khoản. | Quản trị viên khóa một tài khoản đang hoạt động. Tài khoản đó không thể đăng nhập lại khi còn bị khóa. |
| 2. [Phòng ban](../../../routes/department_routes.py) | Quản lý phòng ban, chức vụ, vị trí và điều chuyển nhân viên. | Chuyển nhân viên từ phòng A sang B. Khi lọc theo phòng hiện tại, nhân viên xuất hiện ở B và giữ nguyên mã. |
| 3. [Nhân viên](../../../routes/employee_routes.py) | Tạo, tra cứu, cập nhật hồ sơ, lưu tài liệu và lịch sử công tác. | Sửa thông tin liên hệ rồi tìm lại theo mã. Hệ thống hiển thị thông tin mới trên cùng hồ sơ. |
| 4. [Hợp đồng](../../../routes/contract_routes.py) | Quản lý mẫu, phiên bản, thời hạn và bản nháp do AI hỗ trợ soạn. | Tạo dự thảo từ hồ sơ mẫu, kiểm tra tên và thời hạn trước khi lưu. Khi thay đổi nội dung, người dùng tra cứu được phiên bản trước. |
| 5. [Chấm công](../../../routes/attendance_routes.py) | Quản lý ca, ghi giờ vào/ra, đối chiếu khuôn mặt qua camera, xử lý tăng ca và đối soát. | Trong chế độ đối chiếu, thử mẫu hợp lệ và mẫu không khớp. Chỉ lượt hợp lệ được ghi công. Kiểm tra ca qua đêm theo ngày bắt đầu ca. |
| 6. [Nghỉ phép](../../../routes/leave_routes.py) | Gửi, duyệt, từ chối đơn và theo dõi quỹ phép theo lịch làm việc. | Nhân viên còn một ngày phép năm gửi đơn hai ngày làm việc. Hệ thống từ chối và giữ nguyên số dư. Đơn hợp lệ được chuyển đến Nhân sự/Kế toán. |
| 7. [Tiền lương](../../../routes/payroll_routes.py) | Tổng hợp công, phụ cấp, thưởng và khấu trừ, đối chiếu, phê duyệt, khóa kỳ và phát hành phiếu lương. | So sánh phiếu lương với bảng lương đã duyệt. Khi kỳ đã khóa, người dùng không thể sửa trực tiếp số tiền. |
| 8. [KPI và thưởng hiệu suất](../../../routes/kpi_routes.py) | Giao chỉ tiêu theo phòng ban hoặc cá nhân, nhập kết quả, chấm điểm và chuyển thưởng đã xác nhận sang lương. | Xác nhận thưởng một lần rồi thử lại với cùng kết quả KPI. Bảng lương chỉ ghi nhận khoản thưởng một lần. |
| 9. [Thống kê và báo cáo](../../../routes/report_routes.py) | Lọc theo kỳ và phòng ban, thống kê quỹ lương, tỷ lệ nghỉ việc, chuyên cần và xuất CSV, Excel, PDF. | So sánh số liệu màn hình với tệp xuất cùng bộ lọc. Người chỉ có quyền xem quỹ lương không được xuất báo cáo lương. |

## Kiểm tra liên kết giữa các chức năng

1. Tạo hồ sơ mẫu, gán phòng ban và liên kết tài khoản với mã nhân viên.
2. Ghi nhận ngày công, duyệt một ngày nghỉ và xác nhận một khoản thưởng KPI trong cùng kỳ.
3. Đối chiếu ngày công với lịch làm việc, kiểm tra cách tính ngày nghỉ theo loại phép và bảo đảm khoản thưởng chỉ được cộng một lần.
4. Duyệt và khóa kỳ. So sánh phiếu lương cá nhân với dòng tương ứng trong bảng lương, sau đó đối chiếu tổng theo phòng ban với báo cáo.

## Yêu cầu dùng chung

- **Phân quyền** — kiểm tra riêng quyền xem, sửa, phê duyệt và xuất dữ liệu. Nhân viên chỉ được xem phiếu lương cá nhân.
- **Toàn vẹn dữ liệu** — duy trì cùng mã nhân viên khi điều chuyển, ngăn đơn nghỉ trùng và tránh cộng thưởng hai lần.
- **Dữ liệu cá nhân** — chỉ dùng dữ liệu giả lập khi gọi AI bên ngoài. Không đưa khóa API, ảnh khuôn mặt thật hoặc phiếu lương thật vào minh chứng.
- **Khả năng phục hồi** — kiểm tra việc sao lưu và khôi phục trên cơ sở dữ liệu thử nghiệm theo [hướng dẫn của nhóm](../../BACKUP_RESTORE.md).

## Minh chứng sử dụng AI

Trong lần rà soát ngày 22/12/2026, nhóm yêu cầu mở rộng phần khảo sát cho đủ 9 chức năng. ChatGPT đối chiếu tài liệu với mã nguồn và đề xuất tiêu chí kiểm tra cho từng chức năng. Nhóm có thể ghi kết quả thực tế vào [kế hoạch kiểm thử tích hợp](../../INTEGRATION_TEST_PLAN.md) sau khi chạy thử.

### Ví dụ trao đổi về chức năng 9

> Báo cáo, thống kê Quỹ lương, tỷ lệ nghỉ việc, chuyên cần; xuất Excel/PDF


| Yêu cầu | Dấu vết trong mã | Cách nhóm có thể kiểm tra khi demo |
|---|---|---|
| Quỹ lương | [Chỉ số tổng trước khấu trừ](https://github.com/Duy-Manh1/ThucHanh1_N5/blob/cf556b5923673331de8e9cf5c81943ac75d67305/QLNS_Web/routes/report_routes.py#L100-L102) | Chọn một phòng ban và kỳ lương mẫu, cộng các khoản trước khấu trừ rồi so với báo cáo. |
| Tỷ lệ nghỉ việc | [Cột tỷ lệ nghỉ việc](https://github.com/Duy-Manh1/ThucHanh1_N5/blob/cf556b5923673331de8e9cf5c81943ac75d67305/QLNS_Web/routes/report_routes.py#L103) | Chọn kỳ có nhân viên nghỉ việc, đối chiếu số người nghỉ và mẫu số theo quy tắc trong dịch vụ báo cáo. |
| Chuyên cần | [Chuyên cần theo phòng ban](https://github.com/Duy-Manh1/ThucHanh1_N5/blob/cf556b5923673331de8e9cf5c81943ac75d67305/QLNS_Web/routes/report_routes.py#L104) | Dùng ca mẫu đã kết thúc và ca qua đêm chưa kết thúc để kiểm tra việc ghi nhận thiếu giờ ra. |
| Excel và PDF | [Xử lý xuất báo cáo](https://github.com/Duy-Manh1/ThucHanh1_N5/blob/cf556b5923673331de8e9cf5c81943ac75d67305/QLNS_Web/routes/report_routes.py#L365-L405) | Xuất cùng bộ lọc ở hai định dạng, so số dòng và tổng với màn hình. |
