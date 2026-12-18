# 03. Tích hợp mã và kiểm thử

**Trao đổi ngày 18/12/2026**

> tôi đã đẩy lại đánh giá dự án cho tôi

Trong lần rà soát trước, AI phát hiện thiếu mô-đun khi nhập mã và chuẩn bị gói bổ sung 27 tệp. Nhóm đã đẩy lại mã. Có thể xem [thay đổi trên GitHub](https://github.com/Duy-Manh1/ThucHanh1_N5/compare/25242ac...2225f3e) và [PR 17](https://github.com/Duy-Manh1/ThucHanh1_N5/pull/17). Hai tệp có thể dùng để minh họa là [payroll_sources.py](https://github.com/Duy-Manh1/ThucHanh1_N5/blob/cf556b5923673331de8e9cf5c81943ac75d67305/QLNS_Web/database/payroll_sources.py) và [module_listing.py](https://github.com/Duy-Manh1/ThucHanh1_N5/blob/cf556b5923673331de8e9cf5c81943ac75d67305/QLNS_Web/services/module_listing.py).

## Kết quả chạy lại

Codex chạy bộ kiểm thử tại [cf556b5](https://github.com/Duy-Manh1/ThucHanh1_N5/commit/cf556b5923673331de8e9cf5c81943ac75d67305) trong bản sao riêng. Từ thư mục QLNS_Web với môi trường Python đã cài thư viện, có thể chạy lại bằng lệnh sau.

    python -B -m unittest discover -s tests -v

[Kết quả gốc](unittest.txt) ghi nhận **59/59 bài đạt**. Có thể tìm ba tên sau trong nhật ký và đối chiếu với [mã kiểm thử](https://github.com/Duy-Manh1/ThucHanh1_N5/blob/cf556b5923673331de8e9cf5c81943ac75d67305/QLNS_Web/tests/test_hr_reports.py).

| Bài kiểm thử | Ý nghĩa |
|---|---|
| test_payroll_export_requires_payroll_export_permission | Kiểm tra quyền xuất báo cáo lương. |
| test_excel_keeps_report_rates_numeric_and_carries_department | Kiểm tra tỷ lệ trong Excel có kiểu số và có thông tin phòng ban. |
| test_overnight_shift_waits_for_its_end_and_missing_checkout_counts | Kiểm tra ca qua đêm và trường hợp thiếu giờ ra. |

Kết quả này chưa xác nhận chạy toàn bộ hệ thống với SQL Server, camera nhận diện khuôn mặt hay API bên ngoài trên máy nhóm.

**Ảnh cần bổ sung** · Chụp câu hỏi đánh giá lại GitHub và câu trả lời nêu lỗi hoặc kết quả. Lưu 01-prompt.png và 02-ket-qua.png. Nếu chạy lại trên máy nhóm, lưu riêng ảnh terminal có lệnh và kết quả với tên 03-test-nhom.png.
