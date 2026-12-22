# Phụ lục C. Nhật ký sử dụng AI của nhóm 5

**Dự án Quản lý nhân sự · QLNS_Web · 2026**

Bảng tổng hợp lại trao đổi với ChatGPT và đối chiếu với [mã nguồn cf556b5](https://github.com/Duy-Manh1/ThucHanh1_N5/tree/cf556b5/QLNS_Web). Các mốc hoạt động dựa trên [nhật ký gốc](https://github.com/Duy-Manh1/ThucHanh1_N5/blob/1ee0d05/QLNS_Web/docs/docs/AI_EVIDENCE/README.md) và lịch sử hội thoại. Nhóm tích hợp mã ngày [15/12](https://github.com/Duy-Manh1/ThucHanh1_N5/commit/321ff62), sau đó đưa nhật ký lên GitHub ngày [18/12/2026](https://github.com/Duy-Manh1/ThucHanh1_N5/pull/18). Chưa xác định được phiên bản mô hình cụ thể. Phần kiểm thử ngày 18/12 do Codex chạy lại trong môi trường riêng.

| Ngày | Giai đoạn | Công cụ/phiên bản | Mục đích/prompt tóm tắt | Phần AI tạo | Phần nhóm sửa hoặc quyết định | Cách kiểm chứng |
|---|---|---|---|---|---|---|
| 30/11–01/12 | Khảo sát và phân tích | ChatGPT | Phân tích báo cáo quỹ lương, nghỉ việc và chuyên cần | Gợi ý cách trình bày chỉ số và xuất báo cáo | Nhóm xác định ba chỉ số và yêu cầu xuất Excel/PDF | [Đối chiếu từng yêu cầu với mã](01_REQUIREMENT_ANALYSIS/README.md) |
| 15/12 | Thiết kế và phân công | ChatGPT | Chia mã nguồn cho 5 người tích hợp trên GitHub | Phân nhóm 177 tệp theo chức năng | Nhóm chọn cách chia cho 5 người, giữ nhận diện khuôn mặt theo yêu cầu ngày 10/12 | [Kiểm tra danh sách tệp và quan hệ giữa các phần](02_SYSTEM_DESIGN/README.md) |
| 18/12 | Lập trình và kiểm thử | ChatGPT, Codex | Rà soát sau khi đẩy lại dự án | Đối chiếu tệp thiếu, chuẩn bị 27 tệp bổ sung và chạy lại kiểm thử | Nhóm cập nhật mã trên GitHub qua [PR 17](https://github.com/Duy-Manh1/ThucHanh1_N5/pull/17) | [Kết quả 59 bài kiểm thử](03_CODING_TESTING/unittest.txt) |

## Phạm vi minh chứng

Đây là bản tổng hợp do AI hỗ trợ soạn. Các liên kết mã và kết quả kiểm thử chứng minh trạng thái dự án. Để chứng minh quá trình trao đổi, bổ sung ảnh gốc vào từng thư mục theo hướng dẫn bên trong. Nếu nhóm chỉnh sửa thêm, ghi tên tệp, nội dung đã sửa và commit tương ứng. Không ghi nhận đề xuất chưa thực hiện thành kết quả đã làm.

Chỉ dùng dữ liệu giả lập. Khi chia sẻ ảnh, che khóa API, thông tin đăng nhập, hồ sơ, lương cá nhân và dữ liệu khuôn mặt. Không đưa tệp .env lên GitHub.
