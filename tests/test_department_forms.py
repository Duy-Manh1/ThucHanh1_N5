import re
import unittest
from unittest.mock import patch

import app as app_module
from database import db


class UnitFormTests(unittest.TestCase):
    def test_unit_fields_are_available_and_can_be_submitted(self):
        def query(sql, params=()):
            if "SecurityVersion" in sql:
                return [], [(1, "ADMIN", None, None, True)]
            if sql.startswith("SELECT TenDonVi,MaDonViCha,TrangThai FROM DonVi"):
                return [], [("Đơn vị thử nghiệm", 2, "Hoạt động")]
            if sql.startswith("SELECT MaDonVi,TenDonVi FROM DonVi"):
                return [], [(2, "Đơn vị cấp trên")]
            return [], []

        with (
            patch.object(app_module, "_schema_ok", True),
            patch.object(db, "query", side_effect=query),
            patch.object(db, "execute", return_value=([], [])) as execute,
        ):
            client = app_module.app.test_client()
            with client.session_transaction() as session:
                session["user"] = {"user": "admin-test", "role": "QuanTri", "security_version": 1}

            response = client.get("/donvi")
            self.assertEqual(response.status_code, 200)
            form = response.get_data(as_text=True).split('class="data-form"', 1)[1].split("</form>", 1)[0]
            self.assertIn('name="TenDonVi"', form)
            self.assertIn('name="MaDonViCha"', form)
            self.assertIn('name="TrangThai"', form)
            token = re.search(r'name="csrf_token"\s+value="([^"]+)"', form).group(1)

            response = client.post("/donvi", data={
                "csrf_token": token, "action": "add", "TenDonVi": "Đơn vị mới", "TrangThai": "Hoạt động",
            })
            self.assertEqual(response.location, "/donvi")
            execute.assert_called_once_with(
                "INSERT INTO DonVi (TenDonVi,MaDonViCha,TrangThai) VALUES (?,?,?)",
                ["Đơn vị mới", None, "Hoạt động"],
            )

            response = client.get("/donvi?edit=3")
            self.assertEqual(response.status_code, 200)
            self.assertIn('value="Đơn vị thử nghiệm"', response.get_data(as_text=True))
            self.assertRegex(response.get_data(as_text=True), r'<option value="2"\s+selected')

            execute.reset_mock()
            response = client.post("/donvi?edit=3", data={
                "csrf_token": token, "action": "update", "id": "3",
                "TenDonVi": "Đơn vị đã sửa", "TrangThai": "Ngừng hoạt động",
            })
            self.assertEqual(response.location, "/donvi")
            execute.assert_called_once_with(
                "UPDATE DonVi SET TenDonVi=?,MaDonViCha=?,TrangThai=? WHERE MaDonVi=?",
                ["Đơn vị đã sửa", None, "Ngừng hoạt động", "3"],
            )
