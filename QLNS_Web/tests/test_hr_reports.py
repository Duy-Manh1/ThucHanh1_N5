import unittest
from datetime import date, datetime, time
from decimal import Decimal
from io import BytesIO
from unittest.mock import Mock, patch

from flask import Flask
from openpyxl import load_workbook

from routes import report_routes
from services.reports import report_service
from services.attendance import attendance_service
from services.attendance import leave_service


class ReportRoutesTests(unittest.TestCase):
    def setUp(self):
        app = Flask(__name__)
        app.secret_key = "report-tests"
        app.register_blueprint(report_routes.bp)
        self.client = app.test_client()
        with self.client.session_transaction() as session:
            session["user"] = {"user": "test", "manv": 12}

    def test_view_and_export_reject_the_same_invalid_period(self):
        with patch.object(report_routes, "has_permission", return_value=True):
            for path in ("/baocao", "/export/report"):
                with self.subTest(path=path):
                    response = self.client.get(path, query_string={"name": "Tỷ lệ nghỉ việc", "month": 13})
                    self.assertEqual(response.status_code, 400)

    def test_payroll_export_requires_payroll_export_permission(self):
        permissions = {"reports.hr", "payroll.view"}
        with patch.object(report_routes, "has_permission", side_effect=permissions.__contains__):
            for name in ("Quỹ lương theo phòng ban", report_service.REPORT_OVERVIEW):
                with self.subTest(name=name):
                    response = self.client.get("/export/report", query_string={"name": name})
                    self.assertEqual(response.status_code, 403)

    def test_employee_cannot_request_hr_attendance_report(self):
        permissions = {"self.attendance", "self.attendance_export"}
        with patch.object(report_routes, "has_permission", side_effect=permissions.__contains__):
            for path in ("/baocao", "/export/report"):
                response = self.client.get(path, query_string={"name": "Chuyên cần theo phòng ban"})
                self.assertEqual(response.status_code, 403)

    def test_excel_keeps_report_rates_numeric_and_carries_department(self):
        title = "Tỷ lệ nghỉ việc"
        result = report_service.ReportResult(title, 2026, 9, 2, "Kế toán",
                                             ["Tỷ lệ nghỉ việc (%)"], [[Decimal("8.33")]])
        args = {"name": title, "year": 2026, "month": 9, "department": 2, "format": "xlsx"}
        with (patch.object(report_routes, "has_permission", return_value=True),
              patch.object(report_routes, "load_report", return_value=result) as load):
            response = self.client.get("/export/report", query_string=args)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(load.call_args.args[1]["department"], "2")
        workbook = load_workbook(BytesIO(response.data), read_only=True)
        self.assertAlmostEqual(workbook.active["A2"].value, 0.0833)
        self.assertEqual(workbook.active["A2"].number_format, "0.00%")
        self.assertIn("Kế toán", workbook["Thông tin báo cáo"]["A2"].value)


class ReportOverviewTests(unittest.TestCase):
    def test_department_filter_and_weighted_rates_without_payroll_permission(self):
        attendance = [
            ["Kỹ thuật", 2, 2, Decimal("100.00")],
            ["Kế toán", 8, 10, Decimal("80.00")],
        ]
        turnover = [
            ["Kỹ thuật", 10, 10, 0, 0, 10, 0],
            ["Kế toán", 40, 40, 1, 1, 40, Decimal("2.50")],
        ]
        with (
            patch.object(report_service, "_attendance_report", return_value=([], attendance)) as load_attendance,
            patch.object(report_service.db, "query", return_value=([], turnover)) as query,
            patch.object(report_service.db, "scalar", return_value="Đơn vị thử nghiệm"),
            patch.object(report_service, "today_vietnam", return_value=date(2026, 12, 1)),
        ):
            result = report_service.load_report(report_service.REPORT_OVERVIEW, {"period": "2026-11", "department": "2"})
        self.assertEqual((result.year, result.month, result.department), (2026, 11, 2))
        self.assertEqual(load_attendance.call_args.args[:3], (date(2026, 11, 1), date(2026, 12, 1), 2))
        self.assertEqual(query.call_args.args[1][-1], 2)
        self.assertEqual(query.call_count, 1)
        self.assertEqual(result.overview["turnover"], Decimal("2.00"))
        self.assertEqual(result.overview["attendance"], Decimal("83.33"))
        self.assertNotIn("Quỹ lương trước khấu trừ", result.columns)


class AttendanceReportTests(unittest.TestCase):
    def test_early_first_shift_does_not_offset_late_second_shift(self):
        day = date(2026, 11, 9)
        shifts = [(time(8), time(12), 0, False), (time(13), time(17), 0, False)]
        events = [{"stamp": datetime.combine(day, at).isoformat(), "action": action} for at, action in (
            (time(7, 30), "in"), (time(12), "out"), (time(13, 30), "in"), (time(16, 30), "out"),
        )]
        result = report_service._attendance_day(day, shifts, (time(7, 30), time(16, 30), "Đi làm", None),
                                                datetime.combine(day, time(18)), events)
        self.assertEqual(result, (0, 0, 30, 30))

    def test_one_assigned_shift_does_not_erase_an_explicit_weekly_schedule(self):
        monday = date(2026, 11, 9)
        friday = date(2026, 11, 13)
        with patch.object(leave_service.db, "query", side_effect=[
            ([], [(1, monday, 31)]), ([], []), ([], [(monday,)]),
        ]):
            self.assertEqual(leave_service._leave_days(1, monday, friday), 5)

    def test_daily_summary_groups_by_business_date_and_includes_overnight_checkout(self):
        day = date(2026, 11, 30)
        database = Mock()
        database.query.side_effect = [([], [(1, time(22), time(6), 0, day)]), ([], [
            (1, datetime(2026, 11, 30, 22), 'in', 1), (2, datetime(2026, 12, 1, 6), 'out', 1),
        ])]
        self.assertEqual(attendance_service._sync_attendance_day(database, 7, day), 480)
        self.assertEqual(database.query.call_args.args[1], (7, day))
        self.assertEqual(database.execute.call_args.args[1], (time(22), time(6), 480, 0, 0, 'Đi làm', 7, day))

    def test_overnight_shift_waits_for_its_end_and_missing_checkout_counts(self):
        day = date(2026, 11, 30)
        start, end = time(22), time(6)
        shift = [(start, end, 0, True)]
        absence = (start, None, "Đi làm", None)
        self.assertIsNone(report_service._attendance_day(day, shift, absence, datetime(2026, 12, 1, 5)))
        self.assertEqual(report_service._attendance_day(day, shift, absence, datetime(2026, 12, 1, 6)),
                         (0, 1, 0, 0))
        present = (start, end, "Đi làm", None)
        self.assertEqual(report_service._attendance_day(day, shift, present, datetime(2026, 12, 1, 6)),
                         (1, 0, 0, 0))

    def test_short_day_does_not_pass_despite_both_punches(self):
        day = date(2026, 11, 18)
        start, end = time(8), time(17)
        shift = [(start, end, 0, False)]
        partial = (start, end, "Đi làm", 419)
        self.assertEqual(report_service._attendance_day(day, shift, partial, datetime(2026, 11, 19)),
                         (0, 0, 0, 0))
