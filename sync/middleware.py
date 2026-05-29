from django.utils.deprecation import MiddlewareMixin
from django.http import JsonResponse
from sync.models import Device, Workspace
from django.conf import settings
from django.utils import timezone
import uuid


class DeviceMiddleware(MiddlewareMixin):
    def process_request(self, request):
        device_id = request.META.get('HTTP_X_DEVICE_ID')
        
        if not device_id:
            return JsonResponse(
                {'error': 'X-Device-Id header is required'},
                status=400
            )
        
        try:
            device = Device.objects.select_related('workspace').get(device_id=device_id)
            request.device = device
            request.workspace = device.workspace
        except Device.DoesNotExist:
            workspace, created = Workspace.objects.get_or_create(
                name=settings.SYNC_CONFIG.get('DEFAULT_WORKSPACE_NAME', 'Default Workspace')
            )
            device = Device.objects.create(
                device_id=device_id,
                workspace=workspace,
                name=f'Device {device_id[:8]}'
            )
            request.device = device
            request.workspace = workspace
        
        return None
