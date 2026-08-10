from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django.utils import timezone
from .models import WebhookEvent
from messaging.models import SMSMessage, DeliveryEvent, InboundSMS
from django.db import transaction, models
import phonenumbers

class WebhookDeliveryView(APIView):
    # Webhooks usually use a different authentication method (e.g., signature or fixed token),
    # so we might bypass the default TokenAuthentication or use a custom permission.
    # For now, we will allow it and simulate basic token validation in the header.
    permission_classes = []
    authentication_classes = []

    def post(self, request, *args, **kwargs):
        # 1. Basic security validation (Mocked for local gateway)
        secret_token = request.headers.get('X-Gateway-Token')
        if secret_token != 'local-secure-token':
            return Response({"error": "Unauthorized webhook"}, status=status.HTTP_401_UNAUTHORIZED)

        payload = request.data
        provider_message_id = payload.get('message_id')
        new_status = payload.get('status')
        event_id = payload.get('event_id')

        if not provider_message_id or not new_status:
            return Response({"error": "Missing required fields"}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            # 2. Idempotency Check using WebhookEvent
            # Check if we already processed this exact event_id
            if event_id and WebhookEvent.objects.filter(raw_payload__event_id=event_id, status='PROCESSED').exists():
                return Response({"message": "Already processed"}, status=status.HTTP_200_OK)

            # Record the incoming webhook
            webhook_event = WebhookEvent.objects.create(
                event_type='delivery_receipt',
                raw_payload=payload,
                status='PENDING'
            )

            # 3. Process the state transition
            try:
                sms_message = SMSMessage.objects.get(provider_message_id=provider_message_id)
                
                # Check for state transition idempotency (e.g., if we already marked it delivered)
                if sms_message.status == new_status and sms_message.delivery_events.filter(status=new_status).exists():
                    webhook_event.status = 'IGNORED'
                    webhook_event.save()
                    return Response({"message": "Duplicate state transition ignored"}, status=status.HTTP_200_OK)

                # Create the delivery event
                DeliveryEvent.objects.create(
                    message=sms_message,
                    status=new_status,
                    description=payload.get('description', ''),
                    provider_timestamp=timezone.now() # In real scenario, parse payload.get('timestamp')
                )

                # Update main message status and timestamp
                sms_message.status = new_status
                if new_status == 'DELIVERED':
                    sms_message.delivered_at = timezone.now()
                elif new_status == 'FAILED' or new_status == 'UNDELIVERED':
                    sms_message.failed_at = timezone.now()
                    sms_message.failure_reason = payload.get('description', 'Unknown failure')
                
                sms_message.save()

                webhook_event.status = 'PROCESSED'
                webhook_event.save()

                return Response({"message": "Webhook processed successfully"}, status=status.HTTP_200_OK)

            except SMSMessage.DoesNotExist:
                webhook_event.status = 'FAILED'
                webhook_event.save()
                # Still return 200 OK so the provider doesn't retry infinitely for a message we don't know about
                return Response({"error": "Message not found"}, status=status.HTTP_200_OK)

class GatewayQueueView(APIView):
    # Depending on how the physical phone authenticates, we can use the same X-Gateway-Token
    permission_classes = []
    authentication_classes = []

    def get(self, request, *args, **kwargs):
        secret_token = request.headers.get('X-Gateway-Token')
        if secret_token != 'local-secure-token':
            return Response({"error": "Unauthorized gateway"}, status=status.HTTP_401_UNAUTHORIZED)

        # Fetch messages that are queued and scheduled_time is None or in the past
        queued_messages = SMSMessage.objects.filter(
            status='QUEUED'
        ).filter(
            models.Q(scheduled_time__isnull=True) | models.Q(scheduled_time__lte=timezone.now())
        ).order_by('created_at')[:50] # Fetch up to 50 at a time

        messages_data = [{
            "id": msg.provider_message_id or str(msg.id), # Fallback to our internal ID
            "internal_id": str(msg.id),
            "recipient": msg.recipient_number,
            "body": msg.body
        } for msg in queued_messages]

        return Response({"messages": messages_data}, status=status.HTTP_200_OK)

class WebhookInboundView(APIView):
    permission_classes = []
    authentication_classes = []

    def post(self, request, *args, **kwargs):
        # 1. Basic security validation
        secret_token = request.headers.get('X-Gateway-Token')
        if secret_token != 'local-secure-token':
            return Response({"error": "Unauthorized webhook"}, status=status.HTTP_401_UNAUTHORIZED)

        payload = request.data
        provider_message_id = payload.get('message_id')
        sender = payload.get('sender')
        recipient = payload.get('recipient')
        body = payload.get('message')

        if not all([provider_message_id, sender, recipient, body]):
            return Response({"error": "Missing required fields"}, status=status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            # 2. Idempotency Check using provider_message_id
            if InboundSMS.objects.filter(provider_message_id=provider_message_id).exists():
                return Response({"message": "Already processed"}, status=status.HTTP_200_OK)

            # 3. Normalize sender number
            try:
                parsed = phonenumbers.parse(sender, "PH")
                if phonenumbers.is_valid_number(parsed):
                    sender = phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
            except Exception:
                pass  # Fallback to the raw string if unparseable

            # 4. Create InboundSMS record
            InboundSMS.objects.create(
                sender_number=sender,
                recipient_number=recipient,
                body=body,
                provider_message_id=provider_message_id,
                processed_status='PENDING',
                received_at=timezone.now() # Real payload might contain timestamp
            )
            
            return Response({"message": "Inbound message received"}, status=status.HTTP_200_OK)
