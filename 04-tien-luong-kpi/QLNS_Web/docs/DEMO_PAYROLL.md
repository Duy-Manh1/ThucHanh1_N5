# Kiểm thử một kỳ lương trên SQL Server

Dùng database `NHANSU_DEMO` và ba tài khoản theo [README](../README.md#6-cài-đặt-sạch-và-chạy-demo). Chính sách trong [demo-payroll-policy.json](demo-payroll-policy.json) là số liệu giả lập dành cho đối soát đồ án.

## Chuẩn bị

1. Chọn một tháng đã kết thúc và có hai ngày làm việc bình thường, chẳng hạn 03 và 04/08/2026. Dùng hồ sơ mẫu **Nguyễn Văn Hùng**, lương cơ bản **35.000.000 đ**. Đảm bảo hồ sơ đã có hiệu lực trước hoặc từ đầu tháng.
2. Bằng tài khoản quản trị, phân ca 08:00–17:00 cho Hùng vào đúng hai ngày đó trong tháng. Với ngày đã qua, gửi khiếu nại chấm công bằng tài khoản nhân viên, rồi xử lý trên tài khoản quản trị với giờ vào 08:00, giờ ra 19:12 và trạng thái Đi làm. Ngày thứ hai có đơn **Việc riêng có lương** đã được duyệt. Xác nhận 2,2 giờ tăng ca thực tế cho ngày thứ nhất, từ 17:00 đến 19:12.
3. Tạo một chỉ tiêu KPI cá nhân theo tháng, mục tiêu 100, trọng số 100%, chọn chiều đánh giá cao hơn tốt hơn. Giao phiếu, nhập kết quả 100 và xác nhận. Kiểm tra chỉ có một khoản thưởng KPI 3.500.000 đ trong tháng, theo mức thưởng 10% của bậc từ 100 điểm. Gửi xác nhận lần nữa và kiểm tra số khoản thưởng vẫn là một.
4. Tạo và duyệt chính sách lương bằng JSON mẫu, ngày hiệu lực từ đầu tháng. Nhập hồ sơ thuế/bảo hiểm có hiệu lực từ đầu tháng cho mọi nhân viên đang làm mà kỳ lương xử lý. Với Hùng, chọn cư trú, 0 người phụ thuộc, tham gia bảo hiểm và căn cứ đóng 35.000.000 đ.
5. Thêm phụ cấp 400.000 đ cho Hùng. Đánh dấu chịu thuế và bỏ chọn tính vào căn cứ bảo hiểm.

## Chạy và đối chiếu

Trong **Quản lý tiền lương**, chọn tháng và bấm **Tính lương**. Đối chiếu dòng của Nguyễn Văn Hùng.

| Khoản | Phép tính hoặc số kỳ vọng |
|---|---:|
| Ngày đi làm | 1 |
| Ngày nghỉ có phép | 1 |
| Ngày nghỉ không phép | 0 |
| Tăng ca | 2,2 giờ × 1,5 × (35.000.000 ÷ 22 ÷ 8) = 656.250 đ |
| Thưởng KPI | 35.000.000 × 10% = 3.500.000 đ |
| Phụ cấp ngoài lương | 400.000 đ |
| Tổng trước thuế và bảo hiểm | 35.000.000 + 656.250 + 3.500.000 + 400.000 = 39.556.250 đ |
| Bảo hiểm người lao động | 35.000.000 × (8% + 1,5% + 1%) = 3.675.000 đ |
| Thu nhập tính thuế | 39.556.250 − 3.675.000 − 10.000.000 = 25.881.250 đ |
| Thuế TNCN | 25.881.250 × 10% = 2.588.125 đ |
| **Thực lĩnh** | **39.556.250 − 3.675.000 − 2.588.125 = 33.293.125 đ** |

1. Kiểm tra cột **Đã lưu snapshot** của dòng lương. Duyệt rồi khóa kỳ với lý do “Kiểm thử đồ án”.
2. Đăng nhập `demo_employee`, vào **Phiếu lương của tôi**, mở đúng kỳ và so số thực lĩnh với bảng trên. In phiếu từ trình duyệt. Nhân viên chỉ được xem phiếu của mình.
3. Dùng `demo_hr` để kiểm tra các màn nghiệp vụ được cấp quyền. Dùng tài khoản quản trị để xuất báo cáo quỹ lương ra Excel/PDF và so lại số liệu của kỳ.
4. Ghi tháng, ngày chạy, từng số kỳ vọng, số thực tế và ảnh kết quả. Đánh dấu mục nào đã xác minh trên SQL Server.

## Kiểm tra khi thao tác bị gián đoạn

- Giao cùng kỳ cho hai nhân viên, trong đó nhân viên thứ hai có tổng trọng số sai. Kiểm tra yêu cầu báo lỗi và cả hai phiếu chưa được tạo từ lượt đó. Sửa trọng số, gửi lại rồi xác nhận mỗi người có đúng một phiếu đủ chỉ tiêu.
- Mở hai phiên quản trị trên cùng database thử nghiệm. Đồng thời gửi xác nhận một KPI có thưởng và duyệt kỳ đã tính. Kết quả hợp lệ là kỳ được duyệt trước và thao tác KPI bị từ chối, hoặc KPI được xác nhận trước và kỳ phải tính lại mới được duyệt.
- Chạy `python -m unittest discover -s tests -v` sau khi cài thư viện. Bộ kiểm thử tự động mô phỏng lỗi khi ghi chi tiết lương và khi ghi nhật ký thưởng. Kịch bản trên kiểm tra hành vi ứng dụng và dữ liệu trên SQL Server thật.
