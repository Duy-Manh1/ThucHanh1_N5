import unittest
from unittest.mock import patch

from app import app
from database import db
from utils.permissions import ROLE_SESSION_BY_CODE


class UserGuideTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        self.enterContext(patch('app._schema_ok', True))

    def sign_in(self, role, employee):
        with self.client.session_transaction() as session:
            session['user'] = {'user': 'test', 'role': ROLE_SESSION_BY_CODE.get(role, role),
                               'manv': employee, 'security_version': 1}

    def guide(self, role, employee=12):
        self.sign_in(role, employee)
        with patch.object(db, 'query', return_value=([], [(1, role, employee, 'Đang làm', True)])):
            response = self.client.get('/huong-dan')
        self.assertEqual(response.status_code, 200)
        return response.get_data(as_text=True)

    def test_sign_in_is_required(self):
        response = self.client.get('/huong-dan')
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, '/login')

    def test_employee_sees_personal_instructions_and_link_in_sidebar(self):
        page = self.guide('EMPLOYEE')
        for section in ('cham-cong-ca-nhan', 'nghi-phep-ca-nhan', 'luong-ca-nhan', 'bao-cao-ca-nhan'):
            self.assertIn(f'id="{section}"', page)
        for section in ('tai-khoan-quyen', 'khoa-luong', 'quan-ly-nhan-vien', 'nhap-excel'):
            self.assertNotIn(f'id="{section}"', page)
        self.assertIn('aria-current="page" href="/huong-dan"', page)
        self.assertIn('data-nav-group="work"', page)
        self.assertIn('href="/luong/phieu-cua-toi"', page)
        self.assertIn('href="/nhanvien/12/tai-lieu"', page)
        self.assertNotIn('data-nav-group="admin"', page)
        self.assertNotIn('href="/chamcong/bat-thuong"', page)

    def test_hr_sees_workflows_without_account_admin(self):
        page = self.guide('HR_ACCOUNTANT')
        for section in ('khoa-luong', 'quan-ly-nhan-vien', 'nhap-excel', 'luong-ca-nhan'):
            self.assertIn(f'id="{section}"', page)
        self.assertNotIn('id="tai-khoan-quyen"', page)
        self.assertNotIn('id="cham-cong-ca-nhan"', page)
        self.assertNotIn('id="nghi-phep-ca-nhan"', page)
        self.assertIn('data-nav-group="organization"', page)
        self.assertIn('href="/nhap-excel"', page)
        self.assertNotIn('href="/taikhoan"', page)

    def test_account_admin_can_read_account_instructions_without_employee_record(self):
        page = self.guide('ADMIN', None)
        self.assertIn('id="tai-khoan-quyen"', page)
        self.assertIn('id="khoa-luong"', page)
        self.assertNotIn('id="cham-cong-ca-nhan"', page)

    def test_legacy_admin_only_sees_permitted_workflows(self):
        page = self.guide('QuanTriHeThong', None)
        self.assertIn('id="tai-khoan-quyen"', page)
        self.assertIn('id="tai-khoan-ca-nhan"', page)
        self.assertNotIn('id="khoa-luong"', page)
