from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from sync.serializers import (
    PullRequestSerializer,
    PullResponseSerializer,
    PushRequestSerializer,
    ConflictListResponseSerializer,
    ResolveConflictRequestSerializer,
    ResolveConflictResponseSerializer,
    BatchResolveConflictRequestSerializer,
    BatchResolveConflictResponseSerializer,
)
from sync.services import SyncService


class PullView(APIView):
    @method_decorator(csrf_exempt)
    def dispatch(self, *args, **kwargs):
        return super().dispatch(*args, **kwargs)

    def get(self, request):
        serializer = PullRequestSerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        
        last_sync_version = serializer.validated_data.get('last_sync_version', 0)
        
        sync_service = SyncService(
            workspace=request.workspace,
            device=request.device
        )
        
        result = sync_service.pull_changes(last_sync_version)
        
        response_data = {
            'changes': result['changes'],
            'current_version': result['current_version'],
            'has_more': result['has_more'],
            'sync_log_id': result.get('sync_log_id'),
            'from_version': result.get('from_version'),
            'to_version': result.get('to_version'),
        }
        
        return Response(response_data, status=status.HTTP_200_OK)


class PushView(APIView):
    @method_decorator(csrf_exempt)
    def dispatch(self, *args, **kwargs):
        return super().dispatch(*args, **kwargs)

    def post(self, request):
        serializer = PushRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        changes = serializer.validated_data['changes']
        
        sync_service = SyncService(
            workspace=request.workspace,
            device=request.device
        )
        
        try:
            result = sync_service.push_changes(changes)
            return Response(result, status=status.HTTP_200_OK)
        except ValueError as e:
            return Response(
                {'error': str(e)},
                status=status.HTTP_400_BAD_REQUEST
            )


class ConflictListView(APIView):
    @method_decorator(csrf_exempt)
    def dispatch(self, *args, **kwargs):
        return super().dispatch(*args, **kwargs)

    def get(self, request):
        sync_service = SyncService(
            workspace=request.workspace,
            device=request.device
        )
        
        conflicts = sync_service.get_pending_conflicts()
        
        result = {
            'conflicts': conflicts,
            'total': len(conflicts)
        }
        
        return Response(result, status=status.HTTP_200_OK)


class ResolveConflictView(APIView):
    @method_decorator(csrf_exempt)
    def dispatch(self, *args, **kwargs):
        return super().dispatch(*args, **kwargs)

    def post(self, request):
        serializer = ResolveConflictRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        conflict_id = str(serializer.validated_data['conflict_id'])
        resolution = serializer.validated_data['resolution']
        
        sync_service = SyncService(
            workspace=request.workspace,
            device=request.device
        )
        
        try:
            result = sync_service.resolve_conflict(conflict_id, resolution)
            
            response_serializer = ResolveConflictResponseSerializer(data=result)
            response_serializer.is_valid(raise_exception=True)
            
            return Response(response_serializer.data, status=status.HTTP_200_OK)
        except ValueError as e:
            return Response(
                {'error': str(e)},
                status=status.HTTP_400_BAD_REQUEST
            )


class BatchResolveConflictView(APIView):
    @method_decorator(csrf_exempt)
    def dispatch(self, *args, **kwargs):
        return super().dispatch(*args, **kwargs)

    def post(self, request):
        serializer = BatchResolveConflictRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        
        resolutions = serializer.validated_data['resolutions']
        
        sync_service = SyncService(
            workspace=request.workspace,
            device=request.device
        )
        
        result = sync_service.resolve_conflicts_batch(resolutions)
        
        response_serializer = BatchResolveConflictResponseSerializer(data=result)
        response_serializer.is_valid(raise_exception=True)
        
        return Response(response_serializer.data, status=status.HTTP_200_OK)


class SyncStatusView(APIView):
    @method_decorator(csrf_exempt)
    def dispatch(self, *args, **kwargs):
        return super().dispatch(*args, **kwargs)

    def get(self, request):
        from sync.models import Note, Conflict, SyncLog
        
        note_count = Note.objects.filter(
            workspace=request.workspace,
            is_deleted=False
        ).count()
        
        deleted_note_count = Note.objects.filter(
            workspace=request.workspace,
            is_deleted=True
        ).count()
        
        pending_conflicts = Conflict.objects.filter(
            workspace=request.workspace,
            resolution='pending'
        ).count()
        
        total_syncs = SyncLog.objects.filter(
            workspace=request.workspace
        ).count()
        
        return Response({
            'device_id': str(request.device.id),
            'device_name': request.device.name,
            'workspace_id': str(request.workspace.id),
            'workspace_name': request.workspace.name,
            'stats': {
                'active_notes': note_count,
                'deleted_notes': deleted_note_count,
                'pending_conflicts': pending_conflicts,
                'total_syncs': total_syncs,
            }
        }, status=status.HTTP_200_OK)
