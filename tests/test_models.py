import pytest
import uuid
from django.utils import timezone
from sync.models import Workspace, Device, Note, NoteRevision, Conflict, SyncLog


@pytest.mark.django_db
class TestWorkspaceModel:
    def test_create_workspace(self):
        workspace = Workspace.objects.create(name='My Workspace')
        assert workspace.name == 'My Workspace'
        assert workspace.id is not None
        assert workspace.created_at is not None
        assert workspace.updated_at is not None
    
    def test_workspace_str(self):
        workspace = Workspace.objects.create(name='Test Workspace')
        assert str(workspace) == 'Test Workspace'


@pytest.mark.django_db
class TestDeviceModel:
    def test_create_device(self, workspace):
        device = Device.objects.create(
            device_id='device-123',
            workspace=workspace,
            name='My Device'
        )
        assert device.device_id == 'device-123'
        assert device.name == 'My Device'
        assert device.workspace == workspace
    
    def test_device_str(self, workspace):
        device = Device.objects.create(
            device_id='device-12345678-1234',
            workspace=workspace,
            name='Test Device'
        )
        assert 'Test Device' in str(device)
        assert 'device-12' in str(device)
    
    def test_device_without_name(self, workspace):
        device = Device.objects.create(
            device_id='device-123',
            workspace=workspace
        )
        assert device.name == ''
    
    def test_device_default_sync_fields(self, workspace):
        device = Device.objects.create(
            device_id='device-123',
            workspace=workspace
        )
        assert device.last_pulled_version == 0
        assert device.last_sync_at is None
        assert device.last_pull_at is None
        assert device.last_push_at is None
    
    def test_device_update_pull_version(self, workspace):
        device = Device.objects.create(
            device_id='device-123',
            workspace=workspace
        )
        assert device.last_pulled_version == 0
        assert device.last_pull_at is None
        assert device.last_sync_at is None
        
        device.update_pull_version(5)
        device.refresh_from_db()
        
        assert device.last_pulled_version == 5
        assert device.last_pull_at is not None
        assert device.last_sync_at is not None
    
    def test_device_update_push_time(self, workspace):
        device = Device.objects.create(
            device_id='device-123',
            workspace=workspace
        )
        assert device.last_push_at is None
        assert device.last_sync_at is None
        
        device.update_push_time()
        device.refresh_from_db()
        
        assert device.last_push_at is not None
        assert device.last_sync_at is not None


@pytest.mark.django_db
class TestNoteModel:
    def test_create_note(self, workspace, device):
        note = Note.objects.create(
            workspace=workspace,
            title='Test Note',
            content='Test Content',
            tags=['tag1', 'tag2'],
            version=1,
            created_by=device,
            updated_by=device
        )
        assert note.title == 'Test Note'
        assert note.content == 'Test Content'
        assert note.tags == ['tag1', 'tag2']
        assert note.version == 1
        assert note.is_deleted is False
        assert note.created_by == device
        assert note.updated_by == device
    
    def test_note_str(self, workspace, device):
        note = Note.objects.create(
            workspace=workspace,
            title='My Note',
            created_by=device,
            updated_by=device
        )
        assert str(note) == 'My Note'
        
        note2 = Note.objects.create(
            workspace=workspace,
            title='',
            created_by=device,
            updated_by=device
        )
        assert str(note2) == 'Untitled Note'
    
    def test_note_defaults(self, workspace):
        note = Note.objects.create(
            workspace=workspace
        )
        assert note.title == ''
        assert note.content == ''
        assert note.tags == []
        assert note.version == 1
        assert note.is_deleted is False


@pytest.mark.django_db
class TestNoteRevisionModel:
    def test_create_revision(self, note, device):
        revision = NoteRevision.objects.create(
            note=note,
            version=2,
            title='Updated Note',
            content='Updated Content',
            tags=['updated'],
            created_by=device
        )
        assert revision.note == note
        assert revision.version == 2
        assert revision.title == 'Updated Note'
    
    def test_revision_str(self, note, device):
        revision = NoteRevision.objects.create(
            note=note,
            version=2,
            created_by=device
        )
        assert f'Note {note.id} v2' == str(revision)
    
    def test_unique_together(self, note, device):
        NoteRevision.objects.create(
            note=note,
            version=2,
            created_by=device
        )
        from django.db import IntegrityError
        with pytest.raises(IntegrityError):
            NoteRevision.objects.create(
                note=note,
                version=2,
                created_by=device
            )


@pytest.mark.django_db
class TestConflictModel:
    def test_create_conflict(self, workspace, note, device):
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
            reason='Test conflict'
        )
        assert conflict.resolution == 'pending'
        assert conflict.resolved_at is None
    
    def test_resolve_conflict(self, workspace, note, device):
        conflict = Conflict.objects.create(
            workspace=workspace,
            note=note,
            device=device,
            client_version=1,
            server_version=2,
            conflict_type='concurrent_edit'
        )
        conflict.resolve('keep_client', resolved_by=device)
        
        assert conflict.resolution == 'keep_client'
        assert conflict.resolved_at is not None
        assert conflict.resolved_by == device
    
    def test_resolve_already_resolved(self, workspace, note, device):
        conflict = Conflict.objects.create(
            workspace=workspace,
            note=note,
            device=device,
            client_version=1,
            server_version=2,
            conflict_type='concurrent_edit'
        )
        conflict.resolve('keep_client', resolved_by=device)
        
        with pytest.raises(ValueError, match='Conflict already resolved'):
            conflict.resolve('keep_server', resolved_by=device)
    
    def test_invalid_resolution(self, workspace, note, device):
        conflict = Conflict.objects.create(
            workspace=workspace,
            note=note,
            device=device,
            client_version=1,
            server_version=2,
            conflict_type='concurrent_edit'
        )
        
        with pytest.raises(ValueError, match='Invalid resolution'):
            conflict.resolve('invalid_option', resolved_by=device)


@pytest.mark.django_db
class TestSyncLogModel:
    def test_create_sync_log(self, workspace, device):
        sync_log = SyncLog.objects.create(
            device=device,
            workspace=workspace,
            sync_type='push',
            notes_synced=5,
            conflicts_created=1,
            success=True
        )
        assert sync_log.device == device
        assert sync_log.workspace == workspace
        assert sync_log.sync_type == 'push'
        assert sync_log.notes_synced == 5
        assert sync_log.conflicts_created == 1
        assert sync_log.success is True
    
    def test_sync_log_defaults(self, workspace, device):
        sync_log = SyncLog.objects.create(
            device=device,
            workspace=workspace
        )
        assert sync_log.sync_type == 'push'
        assert sync_log.notes_synced == 0
        assert sync_log.conflicts_created == 0
        assert sync_log.conflicts_resolved == 0
        assert sync_log.success is True
        assert sync_log.error_message == ''
