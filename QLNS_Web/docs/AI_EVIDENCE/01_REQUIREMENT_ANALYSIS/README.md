# 01. Khảo sát và phân tích yêu cầu báo cáo

**Khảo sát ngày 30/11/2026** theo [nhật ký ban đầu](https://github.com/Duy-Manh1/ThucHanh1_N5/blob/1ee0d05/QLNS_Web/docs/docs/AI_EVIDENCE/README.md). Câu hỏi dưới đây được gửi ngày 01/12/2026 theo lịch sử hội thoại.

> Báo cáo, thống kê Quỹ lương, tỷ lệ nghỉ việc, chuyên cần; xuất Excel/PDF

Nhóm yêu cầu phân tích để xây dựng hệ thống. AI hỗ trợ phác thảo cách hiển thị báo cáo. Bảng dưới đây đối chiếu yêu cầu với phiên bản [cf556b5 ngày 18/12/2026](https://github.com/Duy-Manh1/ThucHanh1_N5/commit/cf556b5).

| Yêu cầu | Dấu vết trong mã | Cách nhóm có thể kiểm tra khi demo |
|---|---|---|
| Quỹ lương | [Chỉ số tổng trước khấu trừ](https://github.com/Duy-Manh1/ThucHanh1_N5/blob/cf556b5923673331de8e9cf5c81943ac75d67305/QLNS_Web/routes/report_routes.py#L100-L102) | Chọn một phòng ban và kỳ lương mẫu, cộng các khoản trước khấu trừ rồi so với báo cáo. |
| Tỷ lệ nghỉ việc | [Cột tỷ lệ nghỉ việc](https://github.com/Duy-Manh1/ThucHanh1_N5/blob/cf556b5923673331de8e9cf5c81943ac75d67305/QLNS_Web/routes/report_routes.py#L103) | Chọn kỳ có nhân viên nghỉ việc, đối chiếu số người nghỉ và mẫu số theo quy tắc trong dịch vụ báo cáo. |
| Chuyên cần | [Chuyên cần theo phòng ban](https://github.com/Duy-Manh1/ThucHanh1_N5/blob/cf556b5923673331de8e9cf5c81943ac75d67305/QLNS_Web/routes/report_routes.py#L104) | Dùng ca mẫu đã kết thúc và ca qua đêm chưa kết thúc để kiểm tra việc ghi nhận thiếu giờ ra. |
| Excel và PDF | [Xử lý xuất báo cáo](https://github.com/Duy-Manh1/ThucHanh1_N5/blob/cf556b5923673331de8e9cf5c81943ac75d67305/QLNS_Web/routes/report_routes.py#L365-L405) | Xuất cùng bộ lọc ở hai định dạng, so số dòng và tổng với màn hình. |

Các bước demo trên là đề xuất kiểm tra. Nhật ký kiểm thử tự động nằm ở phần 03.


