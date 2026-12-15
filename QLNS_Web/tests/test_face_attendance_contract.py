import ast
from datetime import datetime
from pathlib import Path
import unittest
from unittest.mock import patch

from flask import session

from app import app
from routes import attendance_routes as routes


ROOT = Path(__file__).resolve().parents[1]


class FaceAttendanceContractTests(unittest.TestCase):
    def test_camera_mode_issues_challenge_without_enrollment(self):
        with (
            app.test_request_context(method="POST", headers={"X-Face-CSRF": "page-token"}),
            patch.object(routes.config, "FACE_ATTENDANCE_MODE", "camera", create=True),
            patch.object(routes.db, "scalar") as scalar,
        ):
            session.update(user={"user": "employee", "role": "NhanVien", "manv": 7}, face_csrf="page-token")
            response, status = routes.face_challenge()
        self.assertEqual(status, 200)
        self.assertTrue(response.json["nonce"])
        scalar.assert_not_called()

    def test_camera_mode_records_for_signed_in_employee_without_embedding(self):
        data = {"action": "in", "nonce": "test", "sequence": ["left", "right"],
                "blinked": True, "real_score": 0.9, "live_score": 0.9, "MaNV": 99}
        now = datetime(2026, 12, 10, 8)
        with (
            app.test_request_context(method="POST", json=data, headers={"X-Face-CSRF": "page-token"}),
            patch.object(routes.config, "FACE_ATTENDANCE_MODE", "camera", create=True),
            patch.object(routes, "now_vietnam", return_value=now),
            patch.object(routes, "_attendance_work_date", return_value=now.date()),
            patch.object(routes.db, "query", return_value=([], [["Test Employee", "NV07"]])) as query,
            patch.object(routes, "_record_attendance_cycle") as record,
        ):
            session.update(user={"user": "employee", "role": "NhanVien", "manv": 7}, face_csrf="page-token")
            session["face_live_challenge"] = {"nonce": "test", "sequence": data["sequence"], "expires": routes.unix_time() + 90}
            response, status = routes.face_scan()
            self.assertNotIn("face_live_challenge", session)
        self.assertEqual(status, 200)
        self.assertIsNone(response.json["similarity"])
        self.assertEqual(query.call_args.args[1], (7,))
        self.assertEqual(record.call_args.args, (7, now.date(), "in", "camera", "success", "employee"))
        self.assertIsNone(record.call_args.kwargs["similarity"])

    def test_frontend_uses_scan_response_as_final_attendance_result(self):
        source = (ROOT / "static" / "js" / "attendance.js").read_text(encoding="utf-8")
        self.assertIn("post('/api/chamcong/face/scan'", source)
        self.assertNotIn("/api/chamcong/face/confirm", source)
        self.assertIn("showAttendanceSuccess(match.message", source)

    def test_backend_scan_route_records_attendance_directly(self):
        source = (ROOT / "routes" / "attendance_routes.py").read_text(encoding="utf-8-sig")
        tree = ast.parse(source)
        scan = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "face_scan"
        )
        calls = {
            node.func.id for node in ast.walk(scan)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        }
        self.assertIn("_record_attendance_cycle", calls)

    def test_face_apis_are_employee_self_service_only(self):
        source = (ROOT / "routes" / "attendance_routes.py").read_text(encoding="utf-8-sig")
        tree = ast.parse(source)
        for function_name in ("face_delete", "face_enroll", "face_challenge", "face_scan"):
            with self.subTest(function=function_name):
                function = next(
                    node for node in tree.body
                    if isinstance(node, ast.FunctionDef) and node.name == function_name
                )
                self.assertTrue(any(
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name)
                    and node.func.id == "admin"
                    for node in ast.walk(function)
                ))
        service = (ROOT / "services" / "attendance" / "attendance_service.py").read_text(encoding="utf-8")
        self.assertIn('session["user"].get("manv")', service)

    def test_only_employee_self_service_template_has_face_panel(self):
        template = (ROOT / "templates" / "attendance/attendance.html").read_text(encoding="utf-8")
        self.assertEqual(template.count('id="face-attendance"'), 1)
        self.assertIn('data-consent-version="{{ face_consent_version }}"', template)


if __name__ == "__main__":
    unittest.main()
