import pytest
import uuid
import json
from django.urls import reverse
from rest_framework import status
from sync.models import Workspace, Device, Note, NoteRevision, Conflict, SyncLog


@pytest.mark.django_db
class TestDeviceMiddleware:
    def test_missing_device_id_header(self, api_client):
        url = reverse('sync:status')
        response = api_client.get(url)
        assert response.status_code == 400
        assert 'X-Device-Id' in response.json()['error']
    
    def test_creates_new_device_and_workspace(self, api_client):
        device_id = 'new-device-001'
        url = reverse('sync:status')
        response = api_client.get(url, HTTP_X_DEVICE_ID=device_id)
        
        assert response.status_code == 200
        
        device = Device.objects.get(device_id=device_id)
        assert device is not None
        assert device.workspace is not None
    
    def test_uses_existing_device(self, api_client, workspace, device):
        url = reverse('sync:status')
        response = api_client.get(url, HTTP_X_DEVICE_ID=device.device_id)
        
        assert response.status_code == 200
        data = response.json()
        assert data['device_id'] == str(device.id)
        assert data['device_name'] == device.name


@pytest.mark.django_db
class TestPullView:
    def test_pull_empty(self, api_client, workspace, device):
        url = reverse('sync:pull')
        response = api_client.get(url, HTTP_X_DEVICE_ID=device.device_id)
        
        assert response.status_code == 200
        data = response.json()
        assert data['changes'] == []
        assert data['current_version'] == 0
        assert data['has_more'] is False
        
        assert 'sync_log_id' in data
        assert 'from_version' in data
        assert 'to_version' in data
        
        sync_log = SyncLog.objects.get(id=data['sync_log_id'])
        assert sync_log.sync_type == 'pull'
        assert sync_log.from_version == 0
        assert sync_log.to_version == 0
    
    def test_pull_with_notes(self, api_client, workspace, device):
        note1 = Note.objects.create(
            workspace=workspace,
            title='Note 1',
            version=1,
            created_by=device,
            updated_by=device
        )
        note2 = Note.objects.create(
            workspace=workspace,
            title='Note 2',
            version=2,
            created_by=device,
            updated_by=device
        )
        
        url = reverse('sync:pull')
        response = api_client.get(url, HTTP_X_DEVICE_ID=device.device_id)
        
        assert response.status_code == 200
        data = response.json()
        assert len(data['changes']) == 2
        assert data['current_version'] == 2
        
        assert data['from_version'] == 0
        assert data['to_version'] == 2
        
        sync_log = SyncLog.objects.get(id=data['sync_log_id'])
        assert sync_log.sync_type == 'pull'
        assert sync_log.notes_synced == 2
        assert sync_log.from_version == 0
        assert sync_log.to_version == 2
        
        device.refresh_from_db()
        assert device.last_pulled_version == 2
        assert device.last_pull_at is not None
        assert device.last_sync_at is not None
    
    def test_pull_with_version_filter(self, api_client, workspace, device):
        Note.objects.create(
            workspace=workspace,
            title='Note 1',
            version=1,
            created_by=device,
            updated_by=device
        )
        Note.objects.create(
            workspace=workspace,
            title='Note 2',
            version=2,
            created_by=device,
            updated_by=device
        )
        
        url = reverse('sync:pull')
        response = api_client.get(
            url,
            {'last_sync_version': 1},
            HTTP_X_DEVICE_ID=device.device_id
        )
        
        assert response.status_code == 200
        data = response.json()
        assert len(data['changes']) == 1
        assert data['changes'][0]['title'] == 'Note 2'
        
        assert data['from_version'] == 1
        assert data['to_version'] == 2
        
        sync_log = SyncLog.objects.get(id=data['sync_log_id'])
        assert sync_log.notes_synced == 1
        assert sync_log.from_version == 1
        assert sync_log.to_version == 2


@pytest.mark.django_db
class TestPushView:
    def test_push_creates_note(self, api_client, workspace, device):
        note_id = '11111111-1111-1111-1111-111111111111'
        url = reverse('sync:push')
        data = {
            'changes': [{
                'id': note_id,
                'title': 'New Note',
                'content': 'New Content',
                'tags': ['test'],
                'version': 1,
                'is_deleted': False
            }]
        }
        
        response = api_client.post(
            url,
            data,
            format='json',
            HTTP_X_DEVICE_ID=device.device_id
        )
        
        assert response.status_code == 200
        result = response.json()
        assert result['synced_count'] == 1
        assert result['conflict_count'] == 0
        
        note = Note.objects.get(id=note_id)
        assert note.title == 'New Note'
    
    def test_push_updates_note(self, api_client, workspace, device, note):
        url = reverse('sync:push')
        data = {
            'changes': [{
                'id': str(note.id),
                'title': 'Updated Title',
                'content': 'Updated Content',
                'tags': ['updated'],
                'version': 2,
                'is_deleted': False
            }]
        }
        
        response = api_client.post(
            url,
            data,
            format='json',
            HTTP_X_DEVICE_ID=device.device_id
        )
        
        assert response.status_code == 200
        result = response.json()
        assert result['synced_count'] == 1
        
        note.refresh_from_db()
        assert note.title == 'Updated Title'
        assert note.version == 2
    
    def test_push_creates_conflict(self, api_client, workspace, device, device2, note):
        NoteRevision.objects.create(
            note=note,
            version=2,
            title='Modified by Device 2',
            content='Content',
            tags=[],
            is_deleted=False,
            created_by=device2
        )
        note.version = 2
        note.title = 'Modified by Device 2'
        note.save()
        
        url = reverse('sync:push')
        data = {
            'changes': [{
                'id': str(note.id),
                'title': 'Modified by Device 1',
                'version': 2,
                'is_deleted': False
            }]
        }
        
        response = api_client.post(
            url,
            data,
            format='json',
            HTTP_X_DEVICE_ID=device.device_id
        )
        
        assert response.status_code == 200
        result = response.json()
        assert result['synced_count'] == 0
        assert result['conflict_count'] == 1
        assert len(result['conflicts']) == 1
        
        conflict = Conflict.objects.get()
        assert conflict.resolution == 'pending'
    
    def test_push_empty_changes(self, api_client, workspace, device):
        url = reverse('sync:push')
        data = {'changes': []}
        
        response = api_client.post(
            url,
            data,
            format='json',
            HTTP_X_DEVICE_ID=device.device_id
        )
        
        assert response.status_code == 400
    
    def test_push_creates_sync_log(self, api_client, workspace, device):
        assert SyncLog.objects.count() == 0
        
        note_id = '11111111-1111-1111-1111-111111111111'
        url = reverse('sync:push')
        data = {
            'changes': [{
                'id': note_id,
                'title': 'New Note',
                'content': 'Content',
                'tags': ['test'],
                'version': 1,
                'is_deleted': False
            }]
        }
        
        response = api_client.post(
            url,
            data,
            format='json',
            HTTP_X_DEVICE_ID=device.device_id
        )
        
        assert response.status_code == 200
        result = response.json()
        
        assert SyncLog.objects.count() == 1
        sync_log = SyncLog.objects.get()
        
        assert sync_log.sync_type == 'push'
        assert sync_log.notes_synced == 1
        assert sync_log.device == device
        
        assert 'sync_log_id' in result
        assert result['sync_log_id'] == str(sync_log.id)
    
    def test_push_returns_version_range(self, api_client, workspace, device):
        device.last_pulled_version = 2
        device.save()
        
        Note.objects.create(
            workspace=workspace,
            title='Existing Note',
            version=3,
            created_by=device,
            updated_by=device
        )
        
        note_id = '11111111-1111-1111-1111-111111111111'
        url = reverse('sync:push')
        data = {
            'changes': [{
                'id': note_id,
                'title': 'New Note',
                'version': 5,
                'is_deleted': False
            }]
        }
        
        response = api_client.post(
            url,
            data,
            format='json',
            HTTP_X_DEVICE_ID=device.device_id
        )
        
        assert response.status_code == 200
        result = response.json()
        
        assert 'from_version' in result
        assert 'to_version' in result
        assert result['from_version'] == 2
        assert result['to_version'] == 5
        
        sync_log = SyncLog.objects.get()
        assert sync_log.from_version == 2
        assert sync_log.to_version == 5
    
    def test_push_updates_device_timestamps(self, api_client, workspace, device):
        assert device.last_push_at is None
        assert device.last_sync_at is None
        
        note_id = '11111111-1111-1111-1111-111111111111'
        url = reverse('sync:push')
        data = {
            'changes': [{
                'id': note_id,
                'title': 'New Note',
                'version': 1,
                'is_deleted': False
            }]
        }
        
        api_client.post(
            url,
            data,
            format='json',
            HTTP_X_DEVICE_ID=device.device_id
        )
        
        device.refresh_from_db()
        assert device.last_push_at is not None
        assert device.last_sync_at is not None


@pytest.mark.django_db
class TestConflictListView:
    def test_get_conflicts_empty(self, api_client, workspace, device):
        url = reverse('sync:conflicts')
        response = api_client.get(url, HTTP_X_DEVICE_ID=device.device_id)
        
        assert response.status_code == 200
        data = response.json()
        assert data['conflicts'] == []
        assert data['total'] == 0
    
    def test_get_pending_conflicts(self, api_client, workspace, device, note):
        Conflict.objects.create(
            workspace=workspace,
            note=note,
            device=device,
            client_version=1,
            server_version=2,
            conflict_type='concurrent_edit',
            resolution='pending'
        )
        Conflict.objects.create(
            workspace=workspace,
            note=note,
            device=device,
            client_version=1,
            server_version=3,
            conflict_type='concurrent_edit',
            resolution='keep_client',
            resolved_by=device
        )
        
        url = reverse('sync:conflicts')
        response = api_client.get(url, HTTP_X_DEVICE_ID=device.device_id)
        
        assert response.status_code == 200
        data = response.json()
        assert len(data['conflicts']) == 1
        assert data['total'] == 1


@pytest.mark.django_db
class TestResolveConflictView:
    def test_resolve_conflict_keep_client(self, api_client, workspace, device, note):
        conflict = Conflict.objects.create(
            workspace=workspace,
            note=note,
            device=device,
            client_version=1,
            server_version=2,
            client_title='Client Title',
            client_content='Client Content',
            client_tags=['client'],
            client_is_deleted=False,
            server_title='Server Title',
            server_content='Server Content',
            server_tags=['server'],
            server_is_deleted=False,
            conflict_type='concurrent_edit',
            resolution='pending'
        )
        
        url = reverse('sync:resolve-conflict')
        data = {
            'conflict_id': str(conflict.id),
            'resolution': 'keep_client'
        }
        
        response = api_client.post(
            url,
            data,
            format='json',
            HTTP_X_DEVICE_ID=device.device_id
        )
        
        assert response.status_code == 200
        result = response.json()
        assert result['resolution'] == 'keep_client'
        assert result['resolved_at'] is not None
        
        conflict.refresh_from_db()
        assert conflict.resolution == 'keep_client'
        
        note.refresh_from_db()
        assert note.title == 'Client Title'
    
    def test_resolve_invalid_conflict_id(self, api_client, workspace, device):
        url = reverse('sync:resolve-conflict')
        data = {
            'conflict_id': '00000000-0000-0000-0000-000000000000',
            'resolution': 'keep_client'
        }
        
        response = api_client.post(
            url,
            data,
            format='json',
            HTTP_X_DEVICE_ID=device.device_id
        )
        
        assert response.status_code == 400
    
    def test_resolve_invalid_resolution(self, api_client, workspace, device, note):
        conflict = Conflict.objects.create(
            workspace=workspace,
            note=note,
            device=device,
            client_version=1,
            server_version=2,
            conflict_type='concurrent_edit',
            resolution='pending'
        )
        
        url = reverse('sync:resolve-conflict')
        data = {
            'conflict_id': str(conflict.id),
            'resolution': 'invalid_option'
        }
        
        response = api_client.post(
            url,
            data,
            format='json',
            HTTP_X_DEVICE_ID=device.device_id
        )
        
        assert response.status_code == 400


@pytest.mark.django_db
class TestBatchResolveConflictView:
    def test_batch_resolve_all_success(self, api_client, workspace, device, note):
        conflict1 = Conflict.objects.create(
            workspace=workspace,
            note=note,
            device=device,
            client_version=1,
            server_version=2,
            client_title='Client Title 1',
            client_content='Client Content 1',
            client_tags=['client1'],
            client_is_deleted=False,
            server_title='Server Title 1',
            server_content='Server Content 1',
            server_tags=['server1'],
            server_is_deleted=False,
            conflict_type='concurrent_edit',
            resolution='pending'
        )
        conflict2 = Conflict.objects.create(
            workspace=workspace,
            note=note,
            device=device,
            client_version=1,
            server_version=3,
            client_title='Client Title 2',
            client_content='Client Content 2',
            client_tags=['client2'],
            client_is_deleted=False,
            server_title='Server Title 2',
            server_content='Server Content 2',
            server_tags=['server2'],
            server_is_deleted=False,
            conflict_type='concurrent_edit',
            resolution='pending'
        )
        
        url = reverse('sync:resolve-conflict-batch')
        data = {
            'resolutions': [
                {'conflict_id': str(conflict1.id), 'resolution': 'keep_client', 'index': 0},
                {'conflict_id': str(conflict2.id), 'resolution': 'keep_server', 'index': 1}
            ]
        }
        
        response = api_client.post(
            url,
            data,
            format='json',
            HTTP_X_DEVICE_ID=device.device_id
        )
        
        assert response.status_code == 200
        result = response.json()
        
        assert len(result['results']) == 2
        assert result['summary']['total'] == 2
        assert result['summary']['success'] == 2
        assert result['summary']['failure'] == 0
        
        for r in result['results']:
            assert r['success'] is True
            assert r['error'] is None
            assert r['resolved_at'] is not None
        
        conflict1.refresh_from_db()
        conflict2.refresh_from_db()
        assert conflict1.resolution == 'keep_client'
        assert conflict2.resolution == 'keep_server'
    
    def test_batch_resolve_partial_failure(self, api_client, workspace, device, note):
        conflict1 = Conflict.objects.create(
            workspace=workspace,
            note=note,
            device=device,
            client_version=1,
            server_version=2,
            client_title='Client Title 1',
            client_content='Client Content 1',
            client_tags=['client1'],
            client_is_deleted=False,
            server_title='Server Title 1',
            server_content='Server Content 1',
            server_tags=['server1'],
            server_is_deleted=False,
            conflict_type='concurrent_edit',
            resolution='pending'
        )
        conflict2 = Conflict.objects.create(
            workspace=workspace,
            note=note,
            device=device,
            client_version=1,
            server_version=3,
            client_title='Client Title 2',
            client_content='Client Content 2',
            client_tags=['client2'],
            client_is_deleted=False,
            server_title='Server Title 2',
            server_content='Server Content 2',
            server_tags=['server2'],
            server_is_deleted=False,
            conflict_type='concurrent_edit',
            resolution='keep_client',
            resolved_by=device
        )
        
        url = reverse('sync:resolve-conflict-batch')
        data = {
            'resolutions': [
                {'conflict_id': str(conflict1.id), 'resolution': 'keep_client', 'index': 0},
                {'conflict_id': str(conflict2.id), 'resolution': 'keep_server', 'index': 1},
                {'conflict_id': '00000000-0000-0000-0000-000000000000', 'resolution': 'keep_client', 'index': 2}
            ]
        }
        
        response = api_client.post(
            url,
            data,
            format='json',
            HTTP_X_DEVICE_ID=device.device_id
        )
        
        assert response.status_code == 200
        result = response.json()
        
        assert result['summary']['total'] == 3
        assert result['summary']['success'] == 1
        assert result['summary']['failure'] == 2
        
        assert result['results'][0]['success'] is True
        assert result['results'][1]['success'] is False
        assert result['results'][2]['success'] is False
    
    def test_batch_resolve_empty_list(self, api_client, workspace, device):
        url = reverse('sync:resolve-conflict-batch')
        data = {'resolutions': []}
        
        response = api_client.post(
            url,
            data,
            format='json',
            HTTP_X_DEVICE_ID=device.device_id
        )
        
        assert response.status_code == 400
    
    def test_batch_resolve_invalid_resolution(self, api_client, workspace, device, note):
        conflict = Conflict.objects.create(
            workspace=workspace,
            note=note,
            device=device,
            client_version=1,
            server_version=2,
            client_title='Client Title',
            client_content='Client Content',
            client_tags=['client'],
            client_is_deleted=False,
            server_title='Server Title',
            server_content='Server Content',
            server_tags=['server'],
            server_is_deleted=False,
            conflict_type='concurrent_edit',
            resolution='pending'
        )
        
        url = reverse('sync:resolve-conflict-batch')
        data = {
            'resolutions': [
                {'conflict_id': str(conflict.id), 'resolution': 'invalid_option', 'index': 0}
            ]
        }
        
        response = api_client.post(
            url,
            data,
            format='json',
            HTTP_X_DEVICE_ID=device.device_id
        )
        
        assert response.status_code == 400
    
    def test_batch_resolve_without_index(self, api_client, workspace, device, note):
        conflict1 = Conflict.objects.create(
            workspace=workspace,
            note=note,
            device=device,
            client_version=1,
            server_version=2,
            client_title='Client Title 1',
            client_content='Client Content 1',
            client_tags=['client1'],
            client_is_deleted=False,
            server_title='Server Title 1',
            server_content='Server Content 1',
            server_tags=['server1'],
            server_is_deleted=False,
            conflict_type='concurrent_edit',
            resolution='pending'
        )
        conflict2 = Conflict.objects.create(
            workspace=workspace,
            note=note,
            device=device,
            client_version=1,
            server_version=3,
            client_title='Client Title 2',
            client_content='Client Content 2',
            client_tags=['client2'],
            client_is_deleted=False,
            server_title='Server Title 2',
            server_content='Server Content 2',
            server_tags=['server2'],
            server_is_deleted=False,
            conflict_type='concurrent_edit',
            resolution='pending'
        )
        
        url = reverse('sync:resolve-conflict-batch')
        data = {
            'resolutions': [
                {'conflict_id': str(conflict1.id), 'resolution': 'keep_client'},
                {'conflict_id': str(conflict2.id), 'resolution': 'keep_server'}
            ]
        }
        
        response = api_client.post(
            url,
            data,
            format='json',
            HTTP_X_DEVICE_ID=device.device_id
        )
        
        assert response.status_code == 200
        result = response.json()
        
        assert result['results'][0]['index'] == 0
        assert result['results'][1]['index'] == 1
    
    def test_batch_resolve_creates_sync_log(self, api_client, workspace, device, note):
        conflict1 = Conflict.objects.create(
            workspace=workspace,
            note=note,
            device=device,
            client_version=1,
            server_version=2,
            client_title='Client Title 1',
            client_content='Client Content 1',
            client_tags=['client1'],
            client_is_deleted=False,
            server_title='Server Title 1',
            server_content='Server Content 1',
            server_tags=['server1'],
            server_is_deleted=False,
            conflict_type='concurrent_edit',
            resolution='pending'
        )
        conflict2 = Conflict.objects.create(
            workspace=workspace,
            note=note,
            device=device,
            client_version=1,
            server_version=3,
            client_title='Client Title 2',
            client_content='Client Content 2',
            client_tags=['client2'],
            client_is_deleted=False,
            server_title='Server Title 2',
            server_content='Server Content 2',
            server_tags=['server2'],
            server_is_deleted=False,
            conflict_type='concurrent_edit',
            resolution='pending'
        )
        
        initial_log_count = SyncLog.objects.count()
        
        url = reverse('sync:resolve-conflict-batch')
        data = {
            'resolutions': [
                {'conflict_id': str(conflict1.id), 'resolution': 'keep_client', 'index': 0},
                {'conflict_id': str(conflict2.id), 'resolution': 'keep_server', 'index': 1}
            ]
        }
        
        api_client.post(
            url,
            data,
            format='json',
            HTTP_X_DEVICE_ID=device.device_id
        )
        
        assert SyncLog.objects.count() == initial_log_count + 1
        sync_log = SyncLog.objects.latest('created_at')
        assert sync_log.conflicts_resolved == 2
        assert sync_log.sync_type == 'push'


@pytest.mark.django_db
class TestSyncStatusView:
    def test_get_status(self, api_client, workspace, device):
        Note.objects.create(
            workspace=workspace,
            title='Active Note',
            version=1,
            is_deleted=False,
            created_by=device,
            updated_by=device
        )
        Note.objects.create(
            workspace=workspace,
            title='Deleted Note',
            version=1,
            is_deleted=True,
            created_by=device,
            updated_by=device
        )
        Conflict.objects.create(
            workspace=workspace,
            device=device,
            client_version=1,
            server_version=2,
            conflict_type='concurrent_edit',
            resolution='pending'
        )
        SyncLog.objects.create(
            device=device,
            workspace=workspace,
            sync_type='push'
        )
        
        url = reverse('sync:status')
        response = api_client.get(url, HTTP_X_DEVICE_ID=device.device_id)
        
        assert response.status_code == 200
        data = response.json()
        
        assert data['device_id'] == str(device.id)
        assert data['device_name'] == device.name
        assert data['workspace_id'] == str(workspace.id)
        assert data['workspace_name'] == workspace.name
        
        stats = data['stats']
        assert stats['active_notes'] == 1
        assert stats['deleted_notes'] == 1
        assert stats['pending_conflicts'] == 1
        assert stats['total_syncs'] == 1
