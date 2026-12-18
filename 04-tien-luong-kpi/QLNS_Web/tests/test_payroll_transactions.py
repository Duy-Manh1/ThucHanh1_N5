import json
import unittest
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock, patch

from app import app
from database import db
from routes.kpi_routes import _save_evaluation
from services.payroll.payroll_engine import calculate_overtime_pay, calculate_statutory_payroll
from services.payroll.payroll_service import approve_period, lock_period, reopen_period, save_payroll_calculation, summarize_attendance


class PayrollTransactionTests(unittest.TestCase):
    def test_period_with_missing_employee_cannot_finalize(self):
        database = Mock()
        context = database.transaction.return_value
        context.__enter__ = Mock()
        context.__exit__ = Mock(return_value=False)
        tx = context.__enter__.return_value
        tx.query.return_value = ([], [('Đã duyệt', datetime(2026, 11, 30))])
        tx.scalar.side_effect = [1, 1]
        with self.assertRaisesRegex(ValueError, 'thiếu phiếu lương'):
            lock_period(database, 2026, 11, 'admin', 'Check')
        tx.execute.assert_not_called()

    def test_period_with_missing_confirmed_kpi_bonus_cannot_finalize(self):
        for finalize, status in ((approve_period, 'Nháp'), (lock_period, 'Đã duyệt')):
            with self.subTest(status=status):
                database = Mock()
                context = database.transaction.return_value
                context.__enter__ = Mock()
                context.__exit__ = Mock(return_value=False)
                tx = context.__enter__.return_value
                tx.query.return_value = ([], [(status, datetime(2026, 11, 30))])
                tx.scalar.side_effect = [1, 0, 1]
                with self.assertRaisesRegex(ValueError, 'thưởng KPI chưa khớp'):
                    finalize(database, 2026, 11, 'admin', 'Check')
                tx.execute.assert_not_called()

    def test_approved_payroll_with_stale_sources_requires_reopening_before_lock(self):
        database = Mock()
        context = database.transaction.return_value
        context.__enter__ = Mock()
        context.__exit__ = Mock(return_value=False)
        tx = context.__enter__.return_value
        tx.query.return_value = ([], [("Đã duyệt", None)])

        with self.assertRaisesRegex(ValueError, "nguồn đã thay đổi"):
            lock_period(database, 2026, 11, "admin", "Check")

        tx.execute.assert_not_called()

    def test_unsuccessful_source_post_does_not_clear_other_payroll_periods(self):
        with (
            patch("app._schema_ok", True),
            patch.object(db, "query", return_value=([], [(1, "ADMIN", None, None, True)])),
            patch("routes.attendance_routes._purge_expired_face_templates"),
            patch.object(db, "execute") as execute,
            app.test_client() as client,
        ):
            with client.session_transaction() as session:
                session["csrf_token"] = "test-token"
                session["user"] = {"user": "admin", "role": "QuanTri", "manv": None, "security_version": 1}
            response = client.post('/chamcong', data={"action": "resolve_complaint", "MaKN": "1", "csrf_token": "test-token"})
            self.assertEqual(response.status_code, 302)
        execute.assert_not_called()

    def test_approval_and_lock_reject_rows_without_current_policy_snapshot(self):
        for finalize, state in ((approve_period, "Nháp"), (lock_period, "Đã duyệt")):
            with self.subTest(state=state):
                database = Mock()
                context = database.transaction.return_value
                context.__enter__ = Mock()
                context.__exit__ = Mock(return_value=False)
                transaction = context.__enter__.return_value
                transaction.query.return_value = ([], [(state, datetime(2026, 8, 31))])
                transaction.scalar.return_value = 0
                with self.assertRaisesRegex(ValueError, "chính sách lương đã duyệt"):
                    finalize(database, 2026, 8, "admin", "Check")
                transaction.execute.assert_not_called()

    def test_reopening_clears_calculation_and_approval(self):
        database = Mock()
        reopen_period(database, 2026, 8, "admin", "Reconcile")
        sql = database.execute.call_args.args[0]
        for field in ("TinhLuc=NULL", "DuyetLuc=NULL", "PhienBan=PhienBan+1"):
            self.assertIn(field, sql)

    def setUp(self):
        self.connection = Mock()
        self.cursor = self.connection.cursor.return_value
        self.cursor.description = [("column",)]
        self.cursor.rowcount = 1
        self.connect = self.enterContext(patch.object(db.pyodbc, "connect", return_value=self.connection))
        self.policy = (1, "Demo", date(2026, 8, 1), "{}")

    def test_payroll_snapshot_failure_rolls_back_payroll_lines(self):
        self.cursor.fetchall.side_effect = [[("Nháp", 2)], [(7, 70)]]
        self.cursor.executemany.side_effect = [None, RuntimeError("Cannot save snapshot")]

        with self.assertRaisesRegex(RuntimeError, "Cannot save snapshot"):
            save_payroll_calculation(db, 2026, 8, "admin", 2, [], [(1,)], self.policy, [(7, "{}", "{}")])

        self.assertIn("INSERT INTO Luong(", self.cursor.executemany.call_args_list[0].args[0])
        self.assertIn("PayrollResultSnapshot", self.cursor.executemany.call_args_list[1].args[0])
        self.connection.commit.assert_not_called()
        self.connection.rollback.assert_called_once()
        self.connection.close.assert_called_once()

    def test_payroll_marks_period_calculated_after_writing_snapshot(self):
        self.cursor.fetchall.side_effect = [[("Nháp", 2)], [(7, 70)]]

        save_payroll_calculation(db, 2026, 8, "admin", 2, [], [(1,)], self.policy, [(7, "{}", "{}")])

        self.assertEqual([call[0] for call in self.cursor.method_calls], [
            "execute", "fetchall", "executemany", "execute", "fetchall", "executemany", "execute",
        ])
        self.assertIn("UPDATE LuongKy SET TinhLuc", self.cursor.execute.call_args.args[0])
        self.connection.commit.assert_called_once()
        self.connect.assert_called_once()

    def test_payroll_rejects_calculation_started_before_latest_bonus(self):
        self.cursor.fetchall.return_value = [("Nháp", 3)]

        with self.assertRaisesRegex(ValueError, "Kỳ lương vừa thay đổi"):
            save_payroll_calculation(db, 2026, 8, "admin", 2, [], [(1,)], None, [])

        self.assertEqual(self.cursor.execute.call_count, 1)
        self.cursor.executemany.assert_not_called()
        self.connection.rollback.assert_called_once()

    def test_failed_bonus_audit_rolls_back_confirmation(self):
        self.cursor.fetchall.side_effect = [
            [(7, date(2026, 8, 31), 35000000, "Đã chấm")],
            [(10, 100, 100, 100, "higher")],
            [("Nháp", 2)],
            [("Xuất sắc", 10)],
            [],
        ]

        def execute(sql, *params):
            if "INSERT INTO NhatKyLuong" in sql:
                raise RuntimeError("Cannot write audit")

        self.cursor.execute.side_effect = execute
        with self.assertRaisesRegex(RuntimeError, "Cannot write audit"), db.transaction() as tx:
            _save_evaluation(tx, 9, "admin", confirm=True)

        statements = [call.args[0] for call in self.cursor.execute.call_args_list]
        self.assertTrue(any("INSERT INTO PayrollItem" in sql for sql in statements))
        self.assertFalse(any("XacNhanLuc=" in sql for sql in statements))
        self.connection.commit.assert_not_called()
        self.connection.rollback.assert_called_once()

    def test_legacy_bonus_is_reused_on_retry(self):
        self.cursor.fetchall.side_effect = [
            [(7, date(2026, 8, 31), 35000000, "Đã chấm")],
            [(10, 100, 100, 100, "higher")],
            [("Nháp", 2)],
            [("Xuất sắc", 10)],
            [(Decimal("1000000"),)],
        ]
        with db.transaction() as tx:
            total, bonus, period = _save_evaluation(tx, 9, "admin", confirm=True)

        self.assertEqual((total, bonus, period), (Decimal("100.00"), Decimal("1000000"), (2026, 8)))
        self.assertFalse(any("INSERT INTO PayrollItem" in call.args[0] for call in self.cursor.execute.call_args_list))
        self.connection.commit.assert_called_once()

    def test_confirmed_kpi_cannot_add_a_second_bonus(self):
        self.cursor.fetchall.return_value = [(7, date(2026, 8, 31), 35000000, "Đã xác nhận")]
        with self.assertRaisesRegex(ValueError, "đã được xác nhận"), db.transaction() as tx:
            _save_evaluation(tx, 9, "admin", confirm=True)
        self.assertEqual(self.cursor.execute.call_count, 1)
        self.cursor.executemany.assert_not_called()

    def test_approved_payroll_rejects_bonus(self):
        self.cursor.fetchall.side_effect = [
            [(7, date(2026, 8, 31), 35000000, "Đã chấm")],
            [(10, 100, 100, 100, "higher")],
            [("Đã duyệt", 2)],
        ]
        with self.assertRaisesRegex(ValueError, "đã được duyệt"), db.transaction() as tx:
            _save_evaluation(tx, 9, "admin", confirm=True)
        self.connection.commit.assert_not_called()
        self.connection.rollback.assert_called_once()

    def test_kpi_assignment_rolls_back_all_employees_when_one_weight_is_invalid(self):
        self.cursor.fetchall.side_effect = [
            [(7, 1, 35000000), (8, 1, 12000000)],
            [],
            [(1, "Chỉ tiêu A", 100, 100, "higher")],
            [(9,)],
            [],
            [(2, "Chỉ tiêu B", 100, 40, "higher")],
        ]
        with (
            patch("app._schema_ok", True),
            patch.object(db, "query", return_value=([], [(1, "ADMIN", None, None, True)])),
            app.test_client() as client,
        ):
            with client.session_transaction() as session:
                session["csrf_token"] = "test-token"
                session["user"] = {"user": "admin", "role": "QuanTri", "manv": None, "security_version": 1}
            response = client.post("/kpi", data={
                "action": "assign", "Ky": "2026-08", "TuNgay": "2026-08-01",
                "DenNgay": "2026-08-31", "MaPB": 1, "csrf_token": "test-token",
            })
            self.assertEqual(response.status_code, 302)
            with client.session_transaction() as session:
                self.assertIn("cần đúng 100%", session["_flashes"][0][1])
        self.assertIn("INSERT INTO KPI_Chitiet", self.cursor.executemany.call_args.args[0])
        self.connection.commit.assert_not_called()
        self.connection.rollback.assert_called_once()


class DemoPayrollTests(unittest.TestCase):
    def test_payroll_counts_only_work_dates_in_employment_periods(self):
        first = date(2026, 6, 1)
        end = date(2026, 6, 3)
        after_rehire = date(2026, 6, 10)
        result = summarize_attendance(
            first, [(end, "08:00", "17:00", "Đi làm")], [], 2026, 6, today=date(2026, 7, 1),
            work_weekdays=set(range(7)), employment_periods=[(first, end), (after_rehire, date(2026, 6, 11))],
        )
        self.assertEqual((result["ngay_di_lam"], result["so_ngay_nghi_kp"]), (0, 3))

    def test_reference_amounts_match_the_demo_policy(self):
        policy = json.loads((Path(__file__).parents[1] / "docs/demo-payroll-policy.json").read_text())
        work_date = date(2026, 8, 3)
        leave_date = date(2026, 8, 4)
        attendance = summarize_attendance(
            date(2020, 1, 1), [(work_date, "08:00", "19:12", "Đi làm")],
            [(leave_date, leave_date)], 2026, 8, today=date(2026, 9, 1),
            scheduled_shifts={work_date: [("08:00", 0)], leave_date: [("08:00", 0)]},
        )
        self.assertEqual((attendance["ngay_di_lam"], attendance["so_ngay_nghi_kp"]), (1, 0))
        overtime = calculate_overtime_pay(
            35000000, [(datetime(2026, 8, 3, 17), datetime(2026, 8, 3, 19, 12))],
            standard_workdays=22, rates=policy["overtime_rates"],
        )
        self.assertEqual(overtime, 656250)
        result = calculate_statutory_payroll(
            base_salary=35000000,
            items=[{"amount": amount, "taxable": True} for amount in (overtime, 3500000, 400000)],
            policy=policy, tax_resident=True, dependents=0, insurance_subject=True,
            insurance_base=35000000,
        )
        self.assertEqual(result["gross"], 39556250)
        self.assertEqual(result["employee_contributions_total"], 3675000)
        self.assertEqual(result["personal_income_tax"], 2588125)
        self.assertEqual(result["net"], 33293125)
