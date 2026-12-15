import unittest
from datetime import date, datetime, time
from io import BytesIO
from zipfile import ZipFile

from openpyxl import Workbook

from services.excel_import import read_rows
from services.operations_service import due_status
from services.attendance.shift_events import choose_assignment, shift_deviations
from services.attendance.attendance_correction import plan_correction


class OperationsTests(unittest.TestCase):
    def test_late_shift_correction_replaces_only_its_checkout(self):
        day = date(2026, 12, 3)
        groups = {1: [(1, datetime.combine(day, time(8)), 'in', 1), (2, datetime.combine(day, time(12)), 'out', 1)],
                  2: [(3, datetime.combine(day, time(13)), 'in', 2), (4, datetime.combine(day, time(16, 30)), 'out', 2)]}
        self.assertEqual(plan_correction((2, time(13), time(17), 0, day), groups, None, time(17)),
                         ([4], [(datetime.combine(day, time(17)), 'out')], []))

    def test_excel_preserves_row_numbers_and_rejects_formulas(self):
        book = Workbook()
        book.active.append(['MaNV', 'Nam', 'SoNgayCap', 'SoNgayChuyen'])
        book.active.append([42, 2026, 12, 0])
        book.active.append([])
        book.active.append([43, 2026, '=1+1', 0])
        file = BytesIO()
        book.save(file)
        rows = read_rows(file.getvalue(), 'quota')
        self.assertEqual([row.number for row in rows], [2, 4])
        self.assertEqual(rows[0].values, (42, 2026, 12, 0))
        self.assertTrue(rows[1].error)

    def test_due_dates_use_calendar_days(self):
        today = date(2026, 12, 3)
        self.assertEqual(due_status(today, today), 'Đến hạn hôm nay')
        self.assertEqual(due_status(date(2026, 12, 2), today), 'Quá hạn')

    def test_excel_checks_actual_rows_when_dimensions_are_missing_or_too_small(self):
        book = Workbook()
        book.active.append(['MaNV', 'Nam', 'SoNgayCap', 'SoNgayChuyen'])
        for employee in range(1, 301):
            book.active.append([employee, 2026, 12, 0])

        def save_with_dimensions(dimensions):
            original, result = BytesIO(), BytesIO()
            book.save(original)
            with ZipFile(original) as source, ZipFile(result, 'w') as target:
                for name in source.namelist():
                    data = source.read(name)
                    if name == 'xl/worksheets/sheet1.xml':
                        start = data.index(b'<dimension ')
                        end = data.index(b'/>', start) + 2
                        data = data[:start] + dimensions + data[end:]
                    target.writestr(name, data)
            return result.getvalue()

        self.assertEqual(len(read_rows(save_with_dimensions(b''), 'quota')), 300)
        book.active.cell(303, 1, 301)
        for dimensions in (b'', b'<dimension ref="A1:D301"/>'):
            with self.subTest(dimensions=dimensions), self.assertRaisesRegex(ValueError, '300 dòng'):
                read_rows(save_with_dimensions(dimensions), 'quota')

    def test_adjacent_shifts_and_overnight_events(self):
        day = date(2026, 12, 3)
        shifts = [(1, day, time(8), time(12)), (2, day, time(12), time(17)),
                  (3, day, time(22), time(6))]
        self.assertEqual(choose_assignment(shifts, datetime(2026, 12, 3, 12), 'out'), 1)
        self.assertEqual(choose_assignment(shifts, datetime(2026, 12, 3, 12), 'in'), 2)
        self.assertEqual(choose_assignment(shifts, datetime(2026, 12, 4, 6), 'out'), 3)

    def test_overnight_timing_uses_the_next_day_and_shift_grace(self):
        result = shift_deviations(date(2026, 12, 3), time(22), time(6),
                                  datetime(2026, 12, 3, 22, 12), datetime(2026, 12, 4, 5, 45), 5)
        self.assertEqual(result, (7, 15))
