from rest_framework.test import APITestCase
from rest_framework.authtoken.models import Token
from django.contrib.auth.models import User
from django.urls import reverse
from rest_framework import status
from messaging.models import SMSMessage

class SendSMSTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='testuser', password='password123')
        self.token = Token.objects.create(user=self.user)
        self.url = reverse('messaging:send-sms')
        self.valid_phone = '+639085608811'

    def test_send_sms_unauthorized(self):
        """Test that sending SMS without a token fails with 401 Unauthorized."""
        response = self.client.post(self.url, {'to': self.valid_phone, 'message': 'Test'})
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_send_sms_valid(self):
        """Test sending a valid SMS using the user's specific phone format."""
        self.client.credentials(HTTP_AUTHORIZATION='Token ' + self.token.key)
        response = self.client.post(self.url, {
            'to': '(+63) 9085608811',
            'message': 'Hello this is a secure test.'
        })
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        
        # Verify it was saved to the Database and normalized
        message = SMSMessage.objects.first()
        self.assertIsNotNone(message)
        self.assertEqual(message.recipient_number, '+639085608811')
        self.assertEqual(message.status, 'SENT')

    def test_send_sms_invalid_number(self):
        """Test sending SMS with an invalid number fails with 400 Bad Request."""
        self.client.credentials(HTTP_AUTHORIZATION='Token ' + self.token.key)
        response = self.client.post(self.url, {
            'to': 'invalid',
            'message': 'Test message.'
        })
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('to', response.data)

    def test_send_sms_empty_message(self):
        """Test sending SMS with an empty message fails with 400 Bad Request."""
        self.client.credentials(HTTP_AUTHORIZATION='Token ' + self.token.key)
        response = self.client.post(self.url, {
            'to': self.valid_phone,
            'message': '   '
        })
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('non_field_errors', response.data)

class MessageDetailTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='testuser2', password='password123')
        self.token = Token.objects.create(user=self.user)
        self.message = SMSMessage.objects.create(
            recipient_number='+639085608811',
            body='Detail test',
            status='SENT'
        )
        self.url = reverse('messaging:message-detail', kwargs={'id': self.message.id})

    def test_get_message_detail(self):
        self.client.credentials(HTTP_AUTHORIZATION='Token ' + self.token.key)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data['status'], 'SENT')
        self.assertIn('delivery_events', response.data)
        self.assertEqual(len(response.data['delivery_events']), 0)

from messaging.models import SMSTemplate

class SMSTemplateTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='testuser3', password='password123')
        self.token = Token.objects.create(user=self.user)
        self.template = SMSTemplate.objects.create(
            name="Appointment Reminder",
            content="Hi {{ name }}, your appointment is at {{ time }}."
        )
        self.send_url = reverse('messaging:send-sms')
        self.valid_phone = '+639085608811'

    def test_send_sms_with_template(self):
        self.client.credentials(HTTP_AUTHORIZATION='Token ' + self.token.key)
        payload = {
            'to': self.valid_phone,
            'template_id': str(self.template.id),
            'template_vars': {
                'name': 'John Doe',
                'time': '2:00 PM'
            }
        }
        response = self.client.post(self.send_url, payload, format='json')
        self.assertEqual(response.status_code, status.HTTP_202_ACCEPTED)
        
        message = SMSMessage.objects.first()
        self.assertEqual(message.body, "Hi John Doe, your appointment is at 2:00 PM.")

    def test_send_sms_with_template_and_message_fails(self):
        self.client.credentials(HTTP_AUTHORIZATION='Token ' + self.token.key)
        payload = {
            'to': self.valid_phone,
            'message': 'Direct message',
            'template_id': str(self.template.id),
        }
        response = self.client.post(self.send_url, payload, format='json')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

from unittest.mock import patch

class RateLimitingTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='testuser4', password='password123')
        self.token = Token.objects.create(user=self.user)
        self.send_url = reverse('messaging:send-sms')
        self.valid_phone = '+639085608811'

    @patch('rest_framework.throttling.ScopedRateThrottle.get_rate', return_value='2/min')
    def test_send_sms_rate_limit(self, mock_get_rate):
        self.client.credentials(HTTP_AUTHORIZATION='Token ' + self.token.key)
        payload = {'to': self.valid_phone, 'message': 'Test limit'}
        
        # 1st request (Allowed)
        response1 = self.client.post(self.send_url, payload, format='json')
        self.assertEqual(response1.status_code, status.HTTP_202_ACCEPTED)
        
        # 2nd request (Allowed)
        response2 = self.client.post(self.send_url, payload, format='json')
        self.assertEqual(response2.status_code, status.HTTP_202_ACCEPTED)
        
        # 3rd request (Blocked)
        response3 = self.client.post(self.send_url, payload, format='json')
        self.assertEqual(response3.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
        self.assertIn('Expected available in', response3.data['detail'])
