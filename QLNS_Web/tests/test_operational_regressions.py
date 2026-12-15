import unittest
from datetime import date, datetime, time
from unittest.mock import patch

from services.attendance import attendance_service
from services.payroll.payroll_service import summarize_attendance


class OperationalRegressionTests(unittest.TestCase):
    def test_working_row_without_punches_does_not_count_as_present(self):
        day = date(2026, 11, 9)
        result = summarize_attendance(day, [(day, None, None, 'Đi làm')], [], 2026, 11,
                                      today=date(2026, 11, 10))
        self.assertEqual((result['ngay_di_lam'], result['so_ngay_nghi_kp']), (0, 1))

    def test_check_in_after_closed_night_shift_uses_current_business_date(self):
        current = date(2026, 12, 1)
        previous = date(2026, 11, 30)
        with patch.object(attendance_service.db, 'query', side_effect=[([], [(time(6),)]), ([], [(previous, 'out')])]):
            self.assertEqual(attendance_service._attendance_work_date(1, datetime(2026, 12, 1, 6), 'in'), current)
