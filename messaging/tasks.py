from celery import shared_task
from django.utils import timezone
from messaging.models import SMSMessage
from gateway.services import ProviderFactory

@shared_task(bind=True, max_retries=3)
def dispatch_sms_task(self, message_id):
    try:
        sms_message = SMSMessage.objects.get(id=message_id)
    except SMSMessage.DoesNotExist:
        return

    # Idempotency Check
    if sms_message.status in ['SENT', 'FAILED']:
        return

    # 1. Get active provider
    provider = ProviderFactory.get_provider()

    # 2. Submit through provider abstraction
    try:
        result = provider.send_sms(sms_message)
        
        # 3. Update status based on result
        sms_message.provider_message_id = result.get('provider_message_id')
        sms_message.status = result.get('status', 'SENDING')
        
        if sms_message.status == 'SENT':
            sms_message.sent_at = timezone.now()
            
        sms_message.save()

    except Exception as exc:
        if self.request.retries < self.max_retries:
            # Exponential backoff: 60s, 120s, 180s
            countdown = 60 * (self.request.retries + 1)
            raise self.retry(exc=exc, countdown=countdown)
        else:
            # Terminal Failure
            sms_message.status = 'FAILED'
            sms_message.failure_reason = f"Max retries exceeded. Last error: {str(exc)}"
            sms_message.failed_at = timezone.now()
            sms_message.save()
