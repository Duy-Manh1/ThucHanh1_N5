from flask import url_for


def guide_sections(can, employee_id):
    """Select guide topics using the same permissions as their destination screens."""
    sections = []

    def add(topic, title, endpoint, link, *steps, **url_args):
        sections.append((topic, title, url_for(endpoint, **url_args), link, steps))

    add('tai-khoan-ca-nhan', 'Mật khẩu và đăng xuất', 'accounts.change_password', 'Đổi mật khẩu',
        'Sau khi đăng nhập, xem tên tài khoản và vai trò ở cuối thanh bên.',
        'Mở Đổi mật khẩu, nhập mật khẩu hiện tại và xác nhận mật khẩu mới. Đăng nhập lại sau khi đổi thành công.',
        'Chọn Đăng xuất khi dùng xong trên thiết bị dùng chung. Nếu quên mật khẩu, liên hệ quản trị viên.')
    add('nhac-viec', 'Nhắc việc', 'operations.inbox', 'Mở Nhắc việc',
        'Xem công việc được giao, hạn xử lý và các mục quá hạn. Bấm tên việc để mở đúng hồ sơ.',
        'Mở checklist từ công việc được giao và chọn Hoàn tất khi xử lý xong. Nếu có quyền duyệt, các hồ sơ chờ xử lý cũng xuất hiện tại đây.')

    if employee_id and can('self.profile'):
        add('ho-so-ca-nhan', 'Hồ sơ cá nhân', 'employees.employee_self_profile', 'Mở Hồ sơ cá nhân',
            'Kiểm tra thông tin liên hệ, cập nhật các trường có thể sửa và lưu thay đổi.',
            'Nếu thông tin công tác hoặc thông tin do công ty quản lý bị sai, liên hệ Nhân sự.')
    if employee_id and can('self.attendance') and not can('attendance.manage'):
        add('cham-cong-ca-nhan', 'Chấm công cá nhân', 'attendance.chamcong', 'Mở Chấm công',
            'Kiểm tra tên và ngày trên màn hình. Chấm vào khi bắt đầu và chấm ra khi kết thúc mỗi ca.',
            'Nếu dùng khuôn mặt, hoàn tất đăng ký mẫu, cho phép camera và kiểm tra kết quả sau khi chấm. Nếu không quét được, dùng chấm công dự phòng và ghi lý do.',
            'Nếu thiếu hoặc sai lượt, gửi khiếu nại với ngày, loại vấn đề và mô tả. Ghi rõ ca cần sửa nếu ngày đó có nhiều ca.')
        add('lich-ca-ca-nhan', 'Lịch ca và tăng ca', 'attendance.workforce_shifts', 'Mở Ca làm việc',
            'Xem ngày và giờ ca đã phân. Nếu cần đổi ca, chọn ca của mình và ca muốn đổi rồi gửi yêu cầu.',
            'Vào Đăng ký tăng ca, nhập thời gian và lý do. Theo dõi trạng thái duyệt và số giờ được xác nhận sau khi làm.')
    if employee_id and can('self.leave') and not can('leave.view_all'):
        add('nghi-phep-ca-nhan', 'Gửi đơn nghỉ phép', 'leave.nghiphep', 'Mở Đơn nghỉ và quỹ phép',
            'Kiểm tra số ngày phép còn lại. Chọn loại nghỉ, ngày bắt đầu, ngày kết thúc và nhập lý do nếu cần.',
            'Gửi đơn và theo dõi trạng thái trong Đơn nghỉ của tôi. Dùng thao tác thay đổi hoặc hủy khi đơn cho phép.')
    if employee_id and not can('contracts.view'):
        add('hop-dong-ca-nhan', 'Hợp đồng của tôi', 'contracts.cua_toi', 'Mở Hợp đồng của tôi',
            'Xem thông tin hợp đồng và tải bản đã ký nếu tệp đã được phát hành cho tài khoản của bạn.')
    if employee_id and can('kpi.view_own'):
        add('kpi-ca-nhan', 'KPI cá nhân', 'kpi.dashboard', 'Mở KPI & thưởng',
            'Mở kỳ đánh giá để xem chỉ tiêu, mục tiêu và trọng số.',
            'Nhập kết quả thực tế ở những mục còn cho phép cập nhật. Xem điểm và tiền thưởng khi đánh giá được xác nhận.')
    if employee_id and can('self.payroll'):
        add('luong-ca-nhan', 'Phiếu lương của tôi', 'payroll.my_salary_slip', 'Mở Phiếu lương của tôi',
            'Chọn tháng đã khóa để xem và tải phiếu lương.',
            'Đối chiếu ngày công, các khoản thu nhập, khấu trừ và thực lĩnh. Liên hệ Nhân sự/Kế toán nếu cần kiểm tra lại.')
    if employee_id and not can('reports.hr') and any(can(p) for p in ('self.attendance', 'self.leave', 'self.payroll')):
        add('bao-cao-ca-nhan', 'Báo cáo cá nhân', 'reports.baocao', 'Mở Báo cáo',
            'Chọn loại báo cáo được cấp quyền và tháng cần xem, rồi chọn Áp dụng.',
            'Dùng nút xuất nếu xuất hiện bên cạnh bộ lọc.')

    if can('employees.view'):
        add('quan-ly-nhan-vien', 'Quản lý nhân viên', 'departments.module', 'Mở Nhân viên',
            'Tìm bằng mã nhân viên và mở hồ sơ cần xem. Kiểm tra lịch sử công tác khi đối chiếu thay đổi.',
            'Nếu có quyền chỉnh sửa, dùng Thêm nhân viên hoặc Chỉnh sửa. Kiểm tra phòng ban, vị trí và ngày hiệu lực trước khi lưu.', key='nhanvien')
    if can('organization.manage'):
        add('to-chuc', 'Đơn vị, phòng ban và điều chuyển', 'departments.to_chuc', 'Mở Sơ đồ tổ chức',
            'Thiết lập đơn vị, phòng ban, chức vụ và vị trí công việc từ thanh bên. Kiểm tra quan hệ cấp trên trên sơ đồ.',
            'Để chuyển nhân viên, mở Điều chuyển và chọn hồ sơ, nơi đến và thời điểm hiệu lực.')
    if can('records.manage'):
        add('checklist-nhan-vien', 'Hồ sơ điện tử và checklist', 'departments.module', 'Mở danh sách nhân viên',
            'Từ dòng nhân viên, mở hồ sơ điện tử để xem hoặc bổ sung tài liệu theo quyền.',
            'Mở Checklist tiếp nhận / nghỉ việc, chọn mẫu, người phụ trách và hạn. Có thể đổi người hoặc hạn ở từng việc.',
            'Mở Rà hạn lưu trong hồ sơ điện tử để xem tài liệu đến hạn xử lý.', key='nhanvien')
    if can('attendance.manage'):
        add('quan-ly-cham-cong', 'Đối soát chấm công và phân ca', 'attendance.chamcong', 'Mở Chấm công',
            'Chọn ngày để kiểm tra lượt vào/ra. Dùng Chấm công theo ca để xem thiếu lượt, phút đi muộn và về sớm của từng ca.',
            'Khi xử lý khiếu nại, chọn ca cần sửa và chỉ nhập giờ đã xác minh. Ô trống giữ giờ hiện có.',
            'Mở Ca làm việc để lập và phân ca. Mở Đăng ký tăng ca để duyệt yêu cầu, sau đó xác nhận giờ làm thực tế.')
    if can('leave.approve_hr'):
        add('duyet-nghi-phep', 'Duyệt đơn và quản lý quỹ phép', 'leave.nghiphep', 'Mở Đơn nghỉ và quỹ phép',
            'Để gửi đơn thay nhân viên, mở Gửi đơn nghỉ và chọn đúng hồ sơ trước khi nhập ngày nghỉ.',
            'Tại Tất cả đơn nghỉ, kiểm tra đơn chờ Nhân sự, ngày nghỉ và số dư trước khi duyệt hoặc từ chối.',
            'Tại Thiết lập nhân viên, kiểm tra quỹ phép và lịch tuần. Lịch tuần sửa hôm nay có hiệu lực từ ngày lưu.')
    if can('contracts.view'):
        add('quan-ly-hop-dong', 'Vòng đời hợp đồng', 'departments.module', 'Mở Quản lý hợp đồng',
            'Mở hồ sơ hợp đồng để xem tệp và lịch sử. Có thể soạn nháp từ mẫu khi có quyền.',
            'Luồng xử lý gồm gửi duyệt, phê duyệt và tải bản ký chính thức. Nếu máy chủ đã cấu hình xác minh chữ ký số, tải kèm tệp chữ ký rời .p7s.',
            'Xem hợp đồng đến hạn trong Nhắc việc nếu hồ sơ được giao cho bạn.', key='hopdong')
    if any(can(p) for p in ('employees.create', 'attendance.manage', 'leave.manage_quota')):
        add('nhap-excel', 'Nhập dữ liệu bằng Excel', 'operations.excel', 'Mở Nhập Excel',
            'Chọn loại dữ liệu được cấp quyền và tải mẫu. Điền tối đa 300 dòng rồi tải tệp .xlsx lên để xem trước.',
            'Sửa các dòng báo lỗi và tải lại. Đối chiếu dữ liệu hiện tại với dữ liệu sẽ ghi rồi chọn Xác nhận ghi trong vòng 20 phút.')
    if can('kpi.manage'):
        add('quan-ly-kpi', 'Lập kỳ, chấm và xác nhận KPI', 'kpi.dashboard', 'Mở KPI & thưởng',
            'Thiết lập chỉ tiêu và gán theo kỳ. Tổng trọng số của mỗi nhân viên trong kỳ phải bằng 100%.',
            'Rà kết quả thực tế, chấm điểm và xác nhận theo quyền. Kiểm tra trạng thái chuyển thưởng vào kỳ lương.')
    if can('payroll.view'):
        add('khoa-luong', 'Tính, đối soát và khóa kỳ lương', 'payroll.luong', 'Mở Bảng lương',
            'Chọn tháng và năm. Kiểm tra chính sách đã duyệt có hiệu lực, hồ sơ thuế và bảo hiểm trước khi tính.',
            'Mở Đối soát trước khóa lương để kiểm tra lượt chấm, phép chờ, nhân viên nghỉ trong kỳ và xác nhận khoản điều chỉnh.',
            'Sau khi tính, duyệt rồi khóa kỳ theo quyền. Nếu nguồn thay đổi sau duyệt, mở lại, tính lại và phê duyệt trước khi khóa.')
    if can('reports.hr'):
        add('bao-cao-nhan-su', 'Báo cáo nhân sự và xuất tệp', 'reports.baocao', 'Mở Báo cáo',
            'Chọn loại báo cáo, tháng và phòng ban nếu có, rồi chọn Áp dụng. Kiểm tra bộ lọc và trạng thái kỳ trước khi đọc kết quả.',
            'Chọn định dạng xuất đang được cấp quyền. Báo cáo và tệp có số liệu lương yêu cầu quyền tương ứng.')
    if can('accounts.manage'):
        add('tai-khoan-quyen', 'Tài khoản và vai trò', 'accounts.taikhoan', 'Mở Tài khoản và vai trò',
            'Chọn hồ sơ nhân viên khi tạo tài khoản. Hoàn tất OTP theo kênh đã cấu hình và chọn đúng vai trò công việc.',
            'Dùng Nhân viên cho nghiệp vụ cá nhân, Nhân sự/Kế toán cho nghiệp vụ quản lý nhân sự và lương, Quản trị viên cho quản trị hệ thống.',
            'Khi thay đổi quyền hoặc khóa tài khoản, phiên đăng nhập cũ của tài khoản sẽ bị thu hồi.')
    if can('audit.view'):
        add('nhat-ky', 'Nhật ký truy cập dữ liệu', 'reports.sensitive_access_audit', 'Mở Nhật ký truy cập',
            'Dùng bộ lọc để xem ai đã truy cập, tải hoặc xuất dữ liệu nhạy cảm và thời điểm thực hiện.')
    return sections
