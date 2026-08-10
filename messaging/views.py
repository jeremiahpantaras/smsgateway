from rest_framework.views import APIView
from rest_framework.generics import RetrieveAPIView
from rest_framework.viewsets import ModelViewSet
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework import status
from django.utils import timezone
import re
from .serializers import SendSMSSerializer, MessageDetailSerializer, SMSTemplateSerializer
from .models import SMSMessage, SMSTemplate
from .tasks import dispatch_sms_task

class SendSMSView(APIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'user_sms'

    def post(self, request, *args, **kwargs):
        serializer = SendSMSSerializer(data=request.data)
        if serializer.is_valid():
            recipient = serializer.validated_data['to']
            sender_id = serializer.validated_data.get('sender_id')
            template_id = serializer.validated_data.get('template_id')
            
            if template_id:
                try:
                    template = SMSTemplate.objects.get(id=template_id)
                except SMSTemplate.DoesNotExist:
                    return Response({"error": "Template not found."}, status=status.HTTP_404_NOT_FOUND)
                
                # Secure regex substitution: replace {{ var_name }} with value
                # This prevents injection because it only evaluates flat dictionary lookups
                template_vars = serializer.validated_data.get('template_vars') or {}
                body = template.content
                
                def replace_var(match):
                    var_name = match.group(1).strip()
                    return str(template_vars.get(var_name, match.group(0)))
                
                # Match {{ var_name }} safely
                body = re.sub(r'\{\{([^}]+)\}\}', replace_var, body)
            else:
                body = serializer.validated_data.get('message', '').strip()

            # 1. Create SMSMessage record (QUEUED)
            scheduled_time = serializer.validated_data.get('scheduled_time')
            sms_message = SMSMessage.objects.create(
                recipient_number=recipient,
                sender_id=sender_id,
                body=body,
                status='QUEUED',
                scheduled_time=scheduled_time
            )

            # 2. Dispatch to Celery
            try:
                if scheduled_time:
                    dispatch_sms_task.apply_async(args=[str(sms_message.id)], eta=scheduled_time)
                else:
                    dispatch_sms_task.delay(str(sms_message.id))
            except Exception as e:
                # If Redis/Celery is down, fail safely
                sms_message.status = 'FAILED'
                sms_message.failure_reason = f"Celery Dispatch Error: {str(e)}"
                sms_message.save()
                return Response({
                    "message_id": sms_message.id,
                    "status": "FAILED",
                    "error": "Failed to queue message due to broker error."
                }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

            # 3. Return safe API response instantly
            return Response({
                "message_id": sms_message.id,
                "status": "QUEUED"
            }, status=status.HTTP_202_ACCEPTED)
            
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

class MessageDetailView(RetrieveAPIView):
    queryset = SMSMessage.objects.prefetch_related('delivery_events').all()
    serializer_class = MessageDetailSerializer
    lookup_field = 'id'

class SMSTemplateViewSet(ModelViewSet):
    queryset = SMSTemplate.objects.all()
    serializer_class = SMSTemplateSerializer


