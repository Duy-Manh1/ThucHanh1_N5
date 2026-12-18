import unittest
from unittest.mock import call, patch

import app as app_module
import db as legacy_db
from database import db


class EmployeeRecordsPageTests(unittest.TestCase):
    def test_denied_document_view_and_download_are_audited(self):
        def query(sql, params=()):
            if "QlnsSchemaVersion" in sql:
                return [], [(1,)]
            if "SecurityVersion" in sql:
                return [], [(1, "EMPLOYEE", 8, "Đang làm", True)]
            if sql == "SELECT MaNV FROM HoSoTepNhanVien WHERE MaTep=?" and params == (12,):
                return [], [(4,)]
            self.fail(f"Unexpected query for denied document access: {sql}")

        with (
            patch.object(app_module, "_schema_ok", False),
            patch.object(db, "query", side_effect=query),
            patch.object(db, "execute") as execute,
        ):
            client = app_module.app.test_client()
            with client.session_transaction() as session:
                session["user"] = {
                    "user": "employee-test",
                    "role": "NhanVien",
                    "manv": 8,
                    "security_version": 1,
                }

            self.assertEqual(client.get("/nhanvien/4/tai-lieu").status_code, 403)
            self.assertEqual(client.get("/nhanvien/tai-lieu/12/tai-xuong").status_code, 403)

        sql = execute.call_args_list[0].args[0]
        self.assertIn("INSERT INTO NhatKyHoSoTep", sql)
        self.assertEqual(
            execute.call_args_list,
            [
                call(sql, (None, "view_list_denied", "employee-test", 4)),
                call(sql, (12, "download_denied", "employee-test", 4)),
            ],
        )

    def test_employee_document_page_renders_without_profile_edit_form(self):
        def query(sql, params=()):
            if "QlnsSchemaVersion" in sql:
                return [], [(1,)]
            if "SecurityVersion" in sql:
                return [], [(1, "ADMIN", None, "Đang làm", True)]
            if "SELECT MaNV,HoTen,ISNULL(MaNVHT" in sql:
                return [], [(4, "Nhân viên thử nghiệm", "NV004")]
            if "FROM HoSoTepNhanVien" in sql:
                return [], []
            raise AssertionError(f"Unexpected query in document page: {sql}")

        with (
            patch.object(app_module, "_schema_ok", False),
            patch.object(db, "query", side_effect=query),
            patch.object(db, "execute", return_value=([], [])),
            patch.object(legacy_db, "execute", return_value=([], [])),
        ):
            client = app_module.app.test_client()
            with client.session_transaction() as session:
                session["user"] = {
                    "user": "admin-test",
                    "role": "QuanTri",
                    "manv": None,
                    "security_version": 1,
                }

            response = client.get("/nhanvien/4/tai-lieu")

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"NV004", response.data)
        self.assertNotIn(b'profile_update', response.data)
        self.assertIn("Thêm tài liệu".encode(), response.data)


if __name__ == "__main__":
    unittest.main()
