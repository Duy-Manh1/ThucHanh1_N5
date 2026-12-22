# 02. Thiết kế hệ thống và phân công

**Trao đổi ngày 15/12/2026** · “chia phần như mọi lần” tiếp nối yêu cầu “Phân file để 5 người đẩy dự án lên github”.

AI chia mã theo nghiệp vụ. Nhóm yêu cầu giữ tính năng nhận diện khuôn mặt ở phần chấm công. [Danh mục tệp](phan-cong.md) ghi lại 177 đường dẫn riêng biệt trong 5 gói. Gói số 4 xuất hiện hai lần với cùng mã CRC trong ZIP nguồn và được tính một lần.

| Phần | Phạm vi | Số tệp |
|---|---|---:|
| 1 | Nền tảng, tài khoản, cơ sở dữ liệu và giao diện chung | 78 |
| 2 | Nhân viên, phòng ban và hợp đồng | 32 |
| 3 | Chấm công, khuôn mặt, ca làm, tăng ca và nghỉ phép | 23 |
| 4 | Lương và KPI | 22 |
| 5 | Dashboard, báo cáo và xuất tệp | 22 |

## Ví dụ về cách các phần phối hợp

Khi người dùng xuất báo cáo quỹ lương, [route báo cáo](https://github.com/Duy-Manh1/ThucHanh1_N5/blob/cf556b5923673331de8e9cf5c81943ac75d67305/QLNS_Web/routes/report_routes.py#L365-L405) kiểm tra quyền xuất, gọi [dịch vụ báo cáo](https://github.com/Duy-Manh1/ThucHanh1_N5/blob/cf556b5923673331de8e9cf5c81943ac75d67305/QLNS_Web/services/reports/report_service.py) để lấy dữ liệu và chuyển kết quả cho [hàm xuất tệp](https://github.com/Duy-Manh1/ThucHanh1_N5/blob/cf556b5923673331de8e9cf5c81943ac75d67305/QLNS_Web/utils/export_utils.py). Nếu thiếu quyền xuất quỹ lương, hệ thống trả về HTTP 403. Bài kiểm thử ở phần 03 kiểm tra trường hợp này.

**Ảnh cần bổ sung** · Chụp yêu cầu chia dự án và câu trả lời có danh sách 5 phần ngày 15/12/2026. Lưu 01-prompt.png và 02-phan-cong.png. Nếu nhóm có sơ đồ thiết kế đã chỉnh sửa, đính kèm và ghi rõ thay đổi so với gợi ý của AI.
