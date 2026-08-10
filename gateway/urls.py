from django.urls import path
from .views import WebhookDeliveryView, WebhookInboundView, GatewayQueueView

app_name = 'gateway'

urlpatterns = [
    path('queue/', GatewayQueueView.as_view(), name='gateway-queue'),
    path('webhooks/delivery/', WebhookDeliveryView.as_view(), name='webhook-delivery'),
    path('webhooks/inbound/', WebhookInboundView.as_view(), name='webhook-inbound'),
]
