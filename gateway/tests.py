from rest_framework.test import APITestCase
from django.urls import reverse
from rest_framework import status
from messaging.models import SMSMessage, DeliveryEvent
from gateway.models import WebhookEvent

class WebhookDeliveryTests(APITestCase):
    def setUp(self):
        self.url = reverse('gateway:webhook-delivery')
        self.message = SMSMessage.objects.create(
            recipient_number='+639085608811',
            body='Test webhook',
            status='SENT',
            provider_message_id='test-msg-123'
        )

    def test_webhook_unauthorized(self):
        response = self.client.post(self.url, {}, format='json')
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_webhook_missing_fields(self):
        response = self.client.post(self.url, {}, format='json', HTTP_X_GATEWAY_TOKEN='local-secure-token')
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_webhook_success_and_idempotency(self):
        payload = {
            'message_id': 'test-msg-123',
            'status': 'DELIVERED',
            'event_id': 'evt_999'
        }
        
        # First request (should succeed)
        response = self.client.post(self.url, payload, format='json', HTTP_X_GATEWAY_TOKEN='local-secure-token')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        
        # Verify state transition
        self.message.refresh_from_db()
        self.assertEqual(self.message.status, 'DELIVERED')
        self.assertIsNotNone(self.message.delivered_at)
        
        # Verify DeliveryEvent created
        self.assertEqual(DeliveryEvent.objects.count(), 1)
        self.assertEqual(WebhookEvent.objects.count(), 1)
        
        # Second request with same event_id (should be ignored, idempotent)
        response2 = self.client.post(self.url, payload, format='json', HTTP_X_GATEWAY_TOKEN='local-secure-token')
        self.assertEqual(response2.status_code, status.HTTP_200_OK)
        self.assertEqual(response2.data['message'], 'Already processed')
        
        # Verify no duplicate DeliveryEvent
        self.assertEqual(DeliveryEvent.objects.count(), 1)

    def test_webhook_duplicate_state_transition(self):
        payload1 = {
            'message_id': 'test-msg-123',
            'status': 'DELIVERED',
            'event_id': 'evt_888'
        }
        payload2 = {
            'message_id': 'test-msg-123',
            'status': 'DELIVERED',
            'event_id': 'evt_889' # Different event ID, but same state transition
        }
        
        self.client.post(self.url, payload1, format='json', HTTP_X_GATEWAY_TOKEN='local-secure-token')
        response2 = self.client.post(self.url, payload2, format='json', HTTP_X_GATEWAY_TOKEN='local-secure-token')
        
        self.assertEqual(response2.status_code, status.HTTP_200_OK)
        self.assertEqual(response2.data['message'], 'Duplicate state transition ignored')
        self.assertEqual(DeliveryEvent.objects.count(), 1)

class WebhookInboundTests(APITestCase):
    def setUp(self):
        self.url = reverse('gateway:webhook-inbound')

    def test_inbound_webhook_unauthorized(self):
        response = self.client.post(self.url, {}, format='json')
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_inbound_webhook_success(self):
        payload = {
            'message_id': 'inbound-111',
            'sender': '+639123456789',
            'recipient': '+639085608811',
            'message': 'YES'
        }
        response = self.client.post(self.url, payload, format='json', HTTP_X_GATEWAY_TOKEN='local-secure-token')
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        
        # Verify it ignores duplicate
        response2 = self.client.post(self.url, payload, format='json', HTTP_X_GATEWAY_TOKEN='local-secure-token')
        self.assertEqual(response2.status_code, status.HTTP_200_OK)
        self.assertEqual(response2.data['message'], 'Already processed')
