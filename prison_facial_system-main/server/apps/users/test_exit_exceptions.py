from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.users.models import EnforcementFollowUp, ExitEntryRecord, User


class ExitExceptionTests(TestCase):
    def setUp(self):
        self.url = reverse('exit_exceptions')
        self.client = APIClient()
        self.enforcement = User.objects.create_user(username='xfzxk')
        self.affairs = User.objects.create_user(username='yzk')
        self.admin = User.objects.create_user(username='other-admin', role='admin')
        self.now = timezone.now()

    def exit(self, number, reason, days_ago=2):
        return ExitEntryRecord.objects.create(
            prisoner_no=number, type='exit', reason=reason, status='completed',
            exit_date=self.now - timedelta(days=days_ago),
        )

    def returned(self, number, days_ago=1):
        return ExitEntryRecord.objects.create(
            prisoner_no=number, type='entry', status='abnormal',
            entry_date=self.now - timedelta(days=days_ago),
        )

    def ids(self, state='pending'):
        response = self.client.get(self.url, {'state': state})
        self.assertEqual(response.status_code, 200)
        return {row['id'] for row in response.json()['data']}

    def test_departments_only_see_current_unreturned_exits_in_their_scope(self):
        parole = self.exit('PAROLE', '假释')
        medical = self.exit('MEDICAL', '保外就医')
        education = self.exit('EDUCATION', '外出教育')
        self.exit('SENTENCE', '刑满释放')
        self.exit('RETURNED', '假释')
        self.returned('RETURNED')
        self.returned('LATEST', days_ago=3)
        self.exit('LATEST', '外出教育')
        latest = self.exit('LATEST', '假释', days_ago=1)
        self.exit('FUTURE', '保外就医', days_ago=-1)
        self.client.force_authenticate(self.enforcement)
        self.assertEqual(self.ids(), {parole.pk, medical.pk, latest.pk})
        self.client.force_authenticate(self.affairs)
        self.assertEqual(self.ids(), {education.pk})

    def test_only_assigned_account_can_save_once_and_return_removes_record(self):
        parole = self.exit('PAROLE', '假释')
        data = {'exit_record_id': parole.pk, 'note': '已核实情况'}
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.post(self.url, data).status_code, 403)
        self.client.force_authenticate(self.affairs)
        self.assertEqual(self.client.post(self.url, data).status_code, 409)
        self.client.force_authenticate(self.enforcement)
        self.assertEqual(self.client.post(self.url, {**data, 'note': ' '}).status_code, 400)
        self.assertEqual(self.client.post(self.url, data).status_code, 200)
        self.assertEqual(self.client.post(self.url, {**data, 'note': '重复提交'}).status_code, 409)
        self.assertEqual(self.ids(), set())
        self.assertEqual(self.ids('handled'), {parole.pk})
        self.returned('PAROLE')
        self.assertEqual(self.ids('handled'), set())
        self.assertEqual(EnforcementFollowUp.objects.get(exit_record=parole).note, '已核实情况')
