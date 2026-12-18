import unittest
from datetime import date, datetime
from unittest.mock import Mock, patch

from flask import session

from app import app
from database import db
from routes import contract_routes


class ContractTransactionTests(unittest.TestCase):
    def test_signing_rolls_back_file_and_state_when_history_write_fails(self):
        connection = Mock()
        cursor = connection.cursor.return_value
        cursor.description = [("column",)]
        cursor.fetchall.side_effect = [
            [(7, "Không thời hạn", date(2026, 11, 1), None, 10000000, "Đã duyệt", 1, None)],
            [],
            [(1,)],
            [("reviewer",)],
            [(datetime(2026, 11, 2),)],
            [(12,)],
        ]

        def execute(sql, *args):
            if "INSERT INTO LichSuHopDong" in sql:
                raise RuntimeError("Cannot save contract history")

        cursor.execute.side_effect = execute
        with (
            app.test_request_context("/hopdong/vong-doi/3", method="POST", data={
                "action": "sign", "NgayKy": "2026-11-10",
                "contract_version": "1", "contract_status": "Đã duyệt",
            }),
            patch.object(db.pyodbc, "connect", return_value=connection),
            patch.object(contract_routes, "_contract_file", return_value=("test.pdf", "pdf", b"%PDF")),
        ):
            session["user"] = {"user": "test"}
            with self.assertRaisesRegex(RuntimeError, "Cannot save contract history"), db.transaction() as tx:
                contract_routes._update_contract_lifecycle(tx, 3)

        statements = [call.args[0] for call in cursor.execute.call_args_list]
        self.assertTrue(any("INSERT INTO TepHopDong" in sql for sql in statements))
        self.assertTrue(any("UPDATE HopDong SET TrangThai=" in sql for sql in statements))
        connection.commit.assert_not_called()
        connection.rollback.assert_called_once()
