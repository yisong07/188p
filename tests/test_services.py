import pytest
import uuid
from sync.services import SyncService
from sync.models import Note, NoteRevision, Conflict, SyncLog, Device


@pytest.mark.django_db
class TestSyncServiceIncrementalPull:
    def test_get_incremental_changes_empty(self, workspace, device):
        service = SyncService(workspace=workspace, device=device)
        result = service.get_incremental_changes(last_sync_version=0)
        
        assert result['changes'] == []
        assert result['current_version'] == 0
        assert result['has_more'] is False
    
    def test_get_incremental_changes_with_notes(self, workspace, device):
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
        
        service = SyncService(workspace=workspace, device=device)
        result = service.get_incremental_changes(last_sync_version=0)
        
        assert len(result['changes']) == 2
        assert result['current_version'] == 2
        
        titles = {c['title'] for c in result['changes']}
        assert 'Note 1' in titles
        assert 'Note 2' in titles
    
    def test_get_incremental_changes_with_version_filter(self, workspace, device):
        Note.objects.create(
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
        
        service = SyncService(workspace=workspace, device=device)
        result = service.get_incremental_changes(last_sync_version=1)
        
        assert len(result['changes']) == 1
        assert result['changes'][0]['title'] == 'Note 2'
        assert result['current_version'] == 2
    
    def test_get_incremental_changes_includes_deleted_notes(self, workspace, device):
        Note.objects.create(
            workspace=workspace,
            title='Deleted Note',
            version=1,
            is_deleted=True,
            created_by=device,
            updated_by=device
        )
        
        service = SyncService(workspace=workspace, device=device)
        result = service.get_incremental_changes(last_sync_version=0)
        
        assert len(result['changes']) == 1
        assert result['changes'][0]['is_deleted'] is True


@pytest.mark.django_db
class TestSyncServicePullWithLogging:
    def test_pull_changes_creates_sync_log(self, workspace, device):
        assert SyncLog.objects.count() == 0
        
        service = SyncService(workspace=workspace, device=device)
        result = service.pull_changes(last_sync_version=0)
        
        assert SyncLog.objects.count() == 1
        sync_log = SyncLog.objects.get()
        
        assert sync_log.sync_type == 'pull'
        assert sync_log.notes_synced == 0
        assert sync_log.conflicts_created == 0
        assert sync_log.from_version == 0
        assert sync_log.to_version == 0
        
        assert result['sync_log_id'] == str(sync_log.id)
        assert result['from_version'] == 0
        assert result['to_version'] == 0
    
    def test_pull_changes_updates_device_version(self, workspace, device):
        Note.objects.create(
            workspace=workspace,
            title='Test Note',
            version=5,
            created_by=device,
            updated_by=device
        )
        
        assert device.last_pulled_version == 0
        assert device.last_pull_at is None
        assert device.last_sync_at is None
        
        service = SyncService(workspace=workspace, device=device)
        service.pull_changes(last_sync_version=0)
        
        device.refresh_from_db()
        assert device.last_pulled_version == 5
        assert device.last_pull_at is not None
        assert device.last_sync_at is not None
    
    def test_pull_changes_with_notes(self, workspace, device):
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
        
        service = SyncService(workspace=workspace, device=device)
        result = service.pull_changes(last_sync_version=0)
        
        assert len(result['changes']) == 2
        assert result['current_version'] == 2
        
        sync_log = SyncLog.objects.get()
        assert sync_log.notes_synced == 2
        assert sync_log.from_version == 0
        assert sync_log.to_version == 2
        
        device.refresh_from_db()
        assert device.last_pulled_version == 2
    
    def test_pull_changes_incremental(self, workspace, device):
        note1 = Note.objects.create(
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
        
        service = SyncService(workspace=workspace, device=device)
        result = service.pull_changes(last_sync_version=1)
        
        assert len(result['changes']) == 1
        assert result['changes'][0]['title'] == 'Note 2'
        
        sync_log = SyncLog.objects.get()
        assert sync_log.notes_synced == 1
        assert sync_log.from_version == 1
        assert sync_log.to_version == 2


@pytest.mark.django_db
class TestDeviceSyncMethods:
    def test_update_pull_version(self, workspace, device):
        assert device.last_pulled_version == 0
        assert device.last_pull_at is None
        assert device.last_sync_at is None
        
        device.update_pull_version(5)
        
        device.refresh_from_db()
        assert device.last_pulled_version == 5
        assert device.last_pull_at is not None
        assert device.last_sync_at is not None
    
    def test_update_push_time(self, workspace, device):
        assert device.last_push_at is None
        assert device.last_sync_at is None
        
        device.update_push_time()
        
        device.refresh_from_db()
        assert device.last_push_at is not None
        assert device.last_sync_at is not None


@pytest.mark.django_db
class TestSyncServicePush:
    def test_push_creates_new_note(self, workspace, device):
        note_id = '11111111-1111-1111-1111-111111111111'
        changes = [{
            'id': note_id,
            'title': 'New Note',
            'content': 'New Content',
            'tags': ['new'],
            'version': 1,
            'is_deleted': False
        }]
        
        service = SyncService(workspace=workspace, device=device)
        result = service.push_changes(changes)
        
        assert result['synced_count'] == 1
        assert result['conflict_count'] == 0
        
        note = Note.objects.get(id=note_id)
        assert note.title == 'New Note'
        assert note.content == 'New Content'
        assert note.tags == ['new']
        assert note.version == 1
        assert note.created_by == device
        assert note.updated_by == device
        
        revision = NoteRevision.objects.get(note=note)
        assert revision.version == 1
        assert revision.title == 'New Note'
    
    def test_push_updates_existing_note(self, workspace, device, note):
        changes = [{
            'id': str(note.id),
            'title': 'Updated Title',
            'content': 'Updated Content',
            'tags': ['updated'],
            'version': 2,
            'is_deleted': False
        }]
        
        service = SyncService(workspace=workspace, device=device)
        result = service.push_changes(changes)
        
        assert result['synced_count'] == 1
        assert result['conflict_count'] == 0
        
        note.refresh_from_db()
        assert note.title == 'Updated Title'
        assert note.version == 2
        
        revisions = NoteRevision.objects.filter(note=note).order_by('version')
        assert len(revisions) == 2
        assert revisions[0].version == 1
        assert revisions[1].version == 2
        assert revisions[1].title == 'Updated Title'
    
    def test_push_no_conflict_when_same_device_modifies(self, workspace, device, note):
        changes = [{
            'id': str(note.id),
            'title': 'Updated by Same Device',
            'version': 2,
            'is_deleted': False
        }]
        
        service = SyncService(workspace=workspace, device=device)
        result = service.push_changes(changes)
        
        assert result['synced_count'] == 1
        assert result['conflict_count'] == 0
    
    def test_push_creates_conflict_when_other_device_modified(self, workspace, device, device2, note):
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
        
        changes = [{
            'id': str(note.id),
            'title': 'Modified by Device 1',
            'version': 2,
            'is_deleted': False
        }]
        
        service = SyncService(workspace=workspace, device=device)
        result = service.push_changes(changes)
        
        assert result['synced_count'] == 0
        assert result['conflict_count'] == 1
        
        conflict = Conflict.objects.get()
        assert conflict.note == note
        assert conflict.device == device
        assert conflict.client_version == 2
        assert conflict.server_version == 2
        assert conflict.conflict_type == 'concurrent_edit'
        assert conflict.resolution == 'pending'
        
        sync_log = SyncLog.objects.get()
        assert sync_log.notes_synced == 0
        assert sync_log.conflicts_created == 1
    
    def test_push_same_version_unchanged(self, workspace, device, note):
        changes = [{
            'id': str(note.id),
            'title': 'Different Title',
            'version': 1,
            'is_deleted': False
        }]
        
        service = SyncService(workspace=workspace, device=device)
        result = service.push_changes(changes)
        
        note.refresh_from_db()
        assert result['processed_notes'][0]['status'] == 'unchanged'
        assert note.title == 'Test Note'
    
    def test_push_multiple_changes(self, workspace, device):
        note1_id = '11111111-1111-1111-1111-111111111111'
        note2_id = '22222222-2222-2222-2222-222222222222'
        
        changes = [
            {
                'id': note1_id,
                'title': 'Note 1',
                'version': 1,
                'is_deleted': False
            },
            {
                'id': note2_id,
                'title': 'Note 2',
                'version': 1,
                'is_deleted': False
            }
        ]
        
        service = SyncService(workspace=workspace, device=device)
        result = service.push_changes(changes)
        
        assert result['synced_count'] == 2
        assert Note.objects.count() == 2
    
    def test_push_creates_sync_log(self, workspace, device):
        assert SyncLog.objects.count() == 0
        
        note_id = '11111111-1111-1111-1111-111111111111'
        changes = [{
            'id': note_id,
            'title': 'New Note',
            'version': 1,
            'is_deleted': False
        }]
        
        service = SyncService(workspace=workspace, device=device)
        result = service.push_changes(changes)
        
        assert SyncLog.objects.count() == 1
        sync_log = SyncLog.objects.get()
        
        assert sync_log.sync_type == 'push'
        assert sync_log.notes_synced == 1
        assert sync_log.conflicts_created == 0
        assert sync_log.device == device
        assert sync_log.workspace == workspace
        
        assert result['sync_log_id'] == str(sync_log.id)
    
    def test_push_records_version_range(self, workspace, device):
        device.last_pulled_version = 3
        device.save()
        
        Note.objects.create(
            workspace=workspace,
            title='Existing Note',
            version=5,
            created_by=device,
            updated_by=device
        )
        
        note_id = '11111111-1111-1111-1111-111111111111'
        changes = [{
            'id': note_id,
            'title': 'New Note',
            'version': 7,
            'is_deleted': False
        }]
        
        service = SyncService(workspace=workspace, device=device)
        result = service.push_changes(changes)
        
        assert result['from_version'] == 3
        assert result['to_version'] == 7
        
        sync_log = SyncLog.objects.get()
        assert sync_log.from_version == 3
        assert sync_log.to_version == 7
    
    def test_push_updates_device_timestamps(self, workspace, device):
        assert device.last_push_at is None
        assert device.last_sync_at is None
        
        note_id = '11111111-1111-1111-1111-111111111111'
        changes = [{
            'id': note_id,
            'title': 'New Note',
            'version': 1,
            'is_deleted': False
        }]
        
        service = SyncService(workspace=workspace, device=device)
        service.push_changes(changes)
        
        device.refresh_from_db()
        assert device.last_push_at is not None
        assert device.last_sync_at is not None
    
    def test_push_with_empty_workspace_versions(self, workspace, device):
        device.last_pulled_version = 0
        device.save()
        
        note_id = '11111111-1111-1111-1111-111111111111'
        changes = [{
            'id': note_id,
            'title': 'First Note',
            'version': 1,
            'is_deleted': False
        }]
        
        service = SyncService(workspace=workspace, device=device)
        result = service.push_changes(changes)
        
        assert result['from_version'] == 0
        assert result['to_version'] == 1
        
        sync_log = SyncLog.objects.get()
        assert sync_log.from_version == 0
        assert sync_log.to_version == 1


@pytest.mark.django_db
class TestSyncServiceConflictResolution:
    def test_get_pending_conflicts(self, workspace, device, note):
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
        
        service = SyncService(workspace=workspace, device=device)
        conflicts = service.get_pending_conflicts()
        
        assert len(conflicts) == 1
        assert conflicts[0]['conflict_type'] == 'concurrent_edit'
        assert 'client_data' in conflicts[0]
        assert 'server_data' in conflicts[0]
    
    def test_resolve_conflict_keep_client(self, workspace, device, note):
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
        
        service = SyncService(workspace=workspace, device=device)
        result = service.resolve_conflict(str(conflict.id), 'keep_client')
        
        conflict.refresh_from_db()
        note.refresh_from_db()
        
        assert conflict.resolution == 'keep_client'
        assert conflict.resolved_at is not None
        assert conflict.resolved_by == device
        
        assert note.title == 'Client Title'
        assert note.content == 'Client Content'
        assert note.tags == ['client']
        assert note.version == 3
        
        assert SyncLog.objects.filter(conflicts_resolved=1).exists()
    
    def test_resolve_conflict_keep_server(self, workspace, device, note):
        original_title = note.title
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
        
        service = SyncService(workspace=workspace, device=device)
        result = service.resolve_conflict(str(conflict.id), 'keep_server')
        
        conflict.refresh_from_db()
        note.refresh_from_db()
        
        assert conflict.resolution == 'keep_server'
        assert note.version == 3
    
    def test_resolve_conflict_create_duplicate(self, workspace, device, note):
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
        
        assert Note.objects.count() == 1
        
        service = SyncService(workspace=workspace, device=device)
        result = service.resolve_conflict(str(conflict.id), 'create_duplicate')
        
        conflict.refresh_from_db()
        
        assert conflict.resolution == 'create_duplicate'
        assert Note.objects.count() == 2
        
        duplicate = Note.objects.exclude(id=note.id).get()
        assert 'Client Title' in duplicate.title
        assert duplicate.content == 'Client Content'
        assert duplicate.tags == ['client']
        assert duplicate.version == 1
    
    def test_resolve_nonexistent_conflict(self, workspace, device):
        service = SyncService(workspace=workspace, device=device)
        
        with pytest.raises(ValueError, match='Conflict not found or already resolved'):
            service.resolve_conflict('00000000-0000-0000-0000-000000000000', 'keep_client')
    
    def test_resolve_already_resolved_conflict(self, workspace, device, note):
        conflict = Conflict.objects.create(
            workspace=workspace,
            note=note,
            device=device,
            client_version=1,
            server_version=2,
            conflict_type='concurrent_edit',
            resolution='keep_client',
            resolved_by=device
        )
        
        service = SyncService(workspace=workspace, device=device)
        
        with pytest.raises(ValueError, match='Conflict not found or already resolved'):
            service.resolve_conflict(str(conflict.id), 'keep_server')


@pytest.mark.django_db
class TestSyncServiceBatchConflictResolution:
    def test_resolve_conflicts_batch_all_success(self, workspace, device, note):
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
        
        service = SyncService(workspace=workspace, device=device)
        result = service.resolve_conflicts_batch([
            {'conflict_id': str(conflict1.id), 'resolution': 'keep_client', 'index': 0},
            {'conflict_id': str(conflict2.id), 'resolution': 'keep_server', 'index': 1}
        ])
        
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
        
        sync_log = SyncLog.objects.get(conflicts_resolved=2)
        assert sync_log.conflicts_resolved == 2
    
    def test_resolve_conflicts_batch_partial_failure(self, workspace, device, note):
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
        
        service = SyncService(workspace=workspace, device=device)
        result = service.resolve_conflicts_batch([
            {'conflict_id': str(conflict1.id), 'resolution': 'keep_client', 'index': 0},
            {'conflict_id': str(conflict2.id), 'resolution': 'keep_server', 'index': 1},
            {'conflict_id': '00000000-0000-0000-0000-000000000000', 'resolution': 'keep_client', 'index': 2}
        ])
        
        assert len(result['results']) == 3
        assert result['summary']['total'] == 3
        assert result['summary']['success'] == 1
        assert result['summary']['failure'] == 2
        
        assert result['results'][0]['success'] is True
        assert result['results'][1]['success'] is False
        assert 'Conflict not found or already resolved' in result['results'][1]['error']
        assert result['results'][2]['success'] is False
        assert 'Conflict not found or already resolved' in result['results'][2]['error']
        
        sync_log = SyncLog.objects.get(conflicts_resolved=1)
        assert sync_log.conflicts_resolved == 1
    
    def test_resolve_conflicts_batch_with_invalid_resolution(self, workspace, device, note):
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
        
        service = SyncService(workspace=workspace, device=device)
        result = service.resolve_conflicts_batch([
            {'conflict_id': str(conflict1.id), 'resolution': 'keep_client', 'index': 0},
            {'conflict_id': str(conflict2.id), 'resolution': 'invalid_option', 'index': 1}
        ])
        
        assert result['summary']['total'] == 2
        assert result['summary']['success'] == 1
        assert result['summary']['failure'] == 1
        
        assert result['results'][0]['success'] is True
        assert result['results'][1]['success'] is False
        assert 'Invalid resolution' in result['results'][1]['error']
    
    def test_resolve_conflicts_batch_create_duplicate(self, workspace, device, note):
        initial_note_count = Note.objects.count()
        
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
        
        service = SyncService(workspace=workspace, device=device)
        result = service.resolve_conflicts_batch([
            {'conflict_id': str(conflict.id), 'resolution': 'create_duplicate', 'index': 0}
        ])
        
        assert result['summary']['success'] == 1
        assert Note.objects.count() == initial_note_count + 1
        
        conflict.refresh_from_db()
        assert conflict.resolution == 'create_duplicate'
    
    def test_resolve_conflicts_batch_empty_list(self, workspace, device):
        service = SyncService(workspace=workspace, device=device)
        
        result = service.resolve_conflicts_batch([])
        assert result['summary']['total'] == 0
        assert result['summary']['success'] == 0
        assert result['summary']['failure'] == 0
        assert SyncLog.objects.filter(conflicts_resolved__gt=0).count() == 0
    
    def test_resolve_conflicts_batch_index_preserved(self, workspace, device, note):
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
        
        service = SyncService(workspace=workspace, device=device)
        result = service.resolve_conflicts_batch([
            {'conflict_id': str(conflict1.id), 'resolution': 'keep_client', 'index': 100},
            {'conflict_id': str(conflict2.id), 'resolution': 'keep_server', 'index': 200}
        ])
        
        assert result['results'][0]['index'] == 100
        assert result['results'][1]['index'] == 200
    
    def test_resolve_conflicts_batch_default_index(self, workspace, device, note):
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
        
        service = SyncService(workspace=workspace, device=device)
        result = service.resolve_conflicts_batch([
            {'conflict_id': str(conflict1.id), 'resolution': 'keep_client'},
            {'conflict_id': str(conflict2.id), 'resolution': 'keep_server'}
        ])
        
        assert result['results'][0]['index'] == 0
        assert result['results'][1]['index'] == 1
