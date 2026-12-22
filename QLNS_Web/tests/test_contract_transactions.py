"""Transaction checks for two-party signing, using a simulated SQL connection."""
import base64
import io
import unittest
from datetime import date
from unittest.mock import Mock, patch

from flask import session
from PIL import Image

from app import app
from database import db
from routes import contract_routes


class ContractTransactionTests(unittest.TestCase):
    def setUp(self):
        fixture = io.BytesIO()
        Image.new("RGBA", (8, 8), (0, 0, 0, 255)).save(fixture, format="PNG")
        self.png = fixture.getvalue()
        self.signature = "data:image/png;base64," + base64.b64encode(self.png).decode()
        self.connection = Mock()
        self.cursor = self.connection.cursor.return_value
        self.cursor.description = [("MaHD",)]
        self.cursor.fetchall.side_effect = [
            [(7, "Đã duyệt", date(2026, 11, 1), None)],
            [(11, "draft.pdf", "pdf", "Nội dung mẫu", 1, "HD-03")],
            [(0,)], [(self.png,)], [(3,)], [(2,)], [(12,)],
        ]
        self.enterContext(app.test_request_context("/hopdong/vong-doi/3", method="POST"))
        session["user"] = {"user": "staff", "role": "EMPLOYEE", "manv": 7}
        self.enterContext(patch.object(db.pyodbc, "connect", return_value=self.connection))
        self.enterContext(patch.object(contract_routes, "build_pdf", return_value=io.BytesIO(b"%PDF")))

    def check_rollback(self, failing_statement):
        def execute(sql, *args):
            if failing_statement in sql:
                raise RuntimeError("Simulated SQL error")

        self.cursor.execute.side_effect = execute
        with self.assertRaisesRegex(RuntimeError, "Simulated SQL error"), db.transaction() as tx:
            contract_routes._save_online_signature(tx, 3, self.signature)
        statements = [call.args[0] for call in self.cursor.execute.call_args_list]
        self.assertTrue(any("INSERT INTO ChuKyHopDong" in s for s in statements))
        self.connection.commit.assert_not_called()
        self.connection.rollback.assert_called_once()
        return statements

    def test_history_failure_rolls_back_signature_before_file_issue(self):
        statements = self.check_rollback("INSERT INTO LichSuHopDong")
        self.assertFalse(any("INSERT INTO TepHopDong" in s for s in statements))

    def test_status_failure_rolls_back_signature_and_official_file(self):
        statements = self.check_rollback("UPDATE HopDong SET TrangThai=")
        self.assertTrue(any("INSERT INTO TepHopDong" in s for s in statements))

    def test_second_signature_issues_official_file_and_commits(self):
        with db.transaction() as tx:
            contract_routes._save_online_signature(tx, 3, self.signature)
        statements = [call.args[0] for call in self.cursor.execute.call_args_list]
        for sql in ("INSERT INTO ChuKyHopDong", "INSERT INTO LichSuHopDong",
                    "INSERT INTO TepHopDong", "UPDATE HopDong SET TrangThai="):
            self.assertEqual(sum(sql in s for s in statements), 1)
        self.connection.commit.assert_called_once()
        self.connection.rollback.assert_not_called()
