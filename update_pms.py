import os
settings_path = "/Users/jeremiahpantaras/Downloads/PMS/backend/config/settings.py"
urls_path = "/Users/jeremiahpantaras/Downloads/PMS/backend/config/urls.py"

with open(settings_path, 'r') as f:
    content = f.read()

if "'apps.gateway'," not in content:
    content = content.replace(
        "LOCAL_APPS = [",
        "LOCAL_APPS = [\n    'apps.gateway',\n    'apps.smsgateway',"
    )
if "GATEWAY_REGISTRATION_SECRET" not in content:
    content += "\n# Gateway Secret\nGATEWAY_REGISTRATION_SECRET = os.getenv('GATEWAY_REGISTRATION_SECRET', 'test-secret')\n"

with open(settings_path, 'w') as f:
    f.write(content)

with open(urls_path, 'r') as f:
    urls_content = f.read()

if "api/gateway/" not in urls_content:
    urls_content = urls_content.replace(
        "urlpatterns = [",
        "urlpatterns = [\n    path('api/gateway/', include('apps.gateway.urls')),\n    path('api/messages/', include('apps.smsgateway.urls')),"
    )

with open(urls_path, 'w') as f:
    f.write(urls_content)

print("Updated settings and urls")
