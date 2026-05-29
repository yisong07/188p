import uuid
from typing import List, Dict, Optional, Tuple, Any
from django.db import transaction
from django.db.models import Max
from django.utils import timezone
from django.conf import settings
from sync.models import (
    Workspace,
    Device,
    Note,
    NoteRevision,
    Conflict,
    SyncLog
)


class SyncService:
    def __init__(self, workspace: Workspace, device: Device):
        self.workspace = workspace
        self.device = device

    def get_incremental_changes(self, last_sync_version: int = 0) -> Dict[str, Any]:
        notes = Note.objects.filter(
            workspace=self.workspace,
            version__gt=last_sync_version
        ).order_by('version')
        
        changes = []
        latest_version = last_sync_version
        
        for note in notes:
            changes.append({
                'id': str(note.id),
                'title': note.title,
                'content': note.content,
                'tags': note.tags,
                'version': note.version,
                'is_deleted': note.is_deleted,
                'created_at': note.created_at.isoformat(),
                'updated_at': note.updated_at.isoformat(),
            })
            if note.version > latest_version:
                latest_version = note.version
        
        return {
            'changes': changes,
            'current_version': latest_version,
            'has_more': False,
        }

    def pull_changes(self, last_sync_version: int = 0) -> Dict[str, Any]:
        with transaction.atomic():
            result = self.get_incremental_changes(last_sync_version)
            
            current_version = result['current_version']
            changes_count = len(result['changes'])
            
            self.device.update_pull_version(current_version)
            
            sync_log = SyncLog.objects.create(
                device=self.device,
                workspace=self.workspace,
                sync_type='pull',
                notes_synced=changes_count,
                conflicts_created=0,
                from_version=last_sync_version,
                to_version=current_version,
            )
            
            result['sync_log_id'] = str(sync_log.id)
            result['from_version'] = last_sync_version
            result['to_version'] = current_version
            
            return result

    def push_changes(self, changes: List[Dict[str, Any]]) -> Dict[str, Any]:
        max_batch_size = settings.SYNC_CONFIG.get('MAX_BATCH_SIZE', 100)
        if len(changes) > max_batch_size:
            raise ValueError(f"Batch size exceeds maximum of {max_batch_size}")
        
        with transaction.atomic():
            synced_count = 0
            conflict_count = 0
            conflicts = []
            processed_notes = []
            
            for change in changes:
                result = self._process_single_change(change)
                processed_notes.append(result)
                
                if result.get('conflict'):
                    conflict_count += 1
                    conflicts.append(result['conflict'])
                else:
                    synced_count += 1
            
            self.device.update_push_time()
            
            max_note_version = Note.objects.filter(
                workspace=self.workspace
            ).aggregate(max_version=Max('version'))['max_version'] or 0
            
            sync_log = SyncLog.objects.create(
                device=self.device,
                workspace=self.workspace,
                sync_type='push',
                notes_synced=synced_count,
                conflicts_created=conflict_count,
                from_version=self.device.last_pulled_version,
                to_version=max_note_version,
            )
            
            return {
                'synced_count': synced_count,
                'conflict_count': conflict_count,
                'conflicts': conflicts,
                'processed_notes': processed_notes,
                'sync_log_id': str(sync_log.id),
                'from_version': self.device.last_pulled_version,
                'to_version': max_note_version,
            }

    def _process_single_change(self, change: Dict[str, Any]) -> Dict[str, Any]:
        note_id = change.get('id')
        client_version = change.get('version', 1)
        title = change.get('title', '')
        content = change.get('content', '')
        tags = change.get('tags', [])
        is_deleted = change.get('is_deleted', False)
        
        try:
            note = Note.objects.select_for_update().get(
                id=note_id,
                workspace=self.workspace
            )
            
            if client_version < note.version:
                if self._has_other_device_modified(note):
                    conflict = self._create_conflict(
                        note=note,
                        client_version=client_version,
                        client_title=title,
                        client_content=content,
                        client_tags=tags,
                        client_is_deleted=is_deleted,
                        conflict_type='concurrent_edit',
                        reason='Client version is outdated and note was modified by another device'
                    )
                    return {
                        'note_id': note_id,
                        'status': 'conflict',
                        'conflict': {
                            'id': str(conflict.id),
                            'conflict_type': conflict.conflict_type,
                            'reason': conflict.reason,
                            'client_version': conflict.client_version,
                            'server_version': conflict.server_version,
                        }
                    }
                else:
                    self._update_note(
                        note=note,
                        title=title,
                        content=content,
                        tags=tags,
                        is_deleted=is_deleted,
                        new_version=client_version
                    )
                    return {
                        'note_id': note_id,
                        'status': 'updated',
                        'version': note.version,
                    }
            
            if note.version < client_version:
                self._update_note(
                    note=note,
                    title=title,
                    content=content,
                    tags=tags,
                    is_deleted=is_deleted,
                    new_version=client_version
                )
                return {
                    'note_id': note_id,
                    'status': 'updated',
                    'version': note.version,
                }
            else:
                if self._has_other_device_modified(note):
                    conflict = self._create_conflict(
                        note=note,
                        client_version=client_version,
                        client_title=title,
                        client_content=content,
                        client_tags=tags,
                        client_is_deleted=is_deleted,
                        conflict_type='concurrent_edit',
                        reason='Note was modified by another device with the same version'
                    )
                    return {
                        'note_id': note_id,
                        'status': 'conflict',
                        'conflict': {
                            'id': str(conflict.id),
                            'conflict_type': conflict.conflict_type,
                            'reason': conflict.reason,
                            'client_version': conflict.client_version,
                            'server_version': conflict.server_version,
                        }
                    }
                else:
                    return {
                        'note_id': note_id,
                        'status': 'unchanged',
                        'version': note.version,
                    }
                    
        except Note.DoesNotExist:
            note = self._create_note(
                note_id=note_id,
                title=title,
                content=content,
                tags=tags,
                is_deleted=is_deleted,
                version=client_version
            )
            return {
                'note_id': note_id,
                'status': 'created',
                'version': note.version,
            }

    def _has_other_device_modified(self, note: Note) -> bool:
        latest_revision = NoteRevision.objects.filter(
            note=note
        ).order_by('-version').first()
        
        if not latest_revision:
            return False
        
        if latest_revision.created_by is None:
            return True
        
        return latest_revision.created_by.id != self.device.id

    def _create_conflict(
        self,
        note: Note,
        client_version: int,
        client_title: str,
        client_content: str,
        client_tags: List[str],
        client_is_deleted: bool,
        conflict_type: str,
        reason: str
    ) -> Conflict:
        return Conflict.objects.create(
            workspace=self.workspace,
            note=note,
            device=self.device,
            client_version=client_version,
            server_version=note.version,
            client_title=client_title,
            client_content=client_content,
            client_tags=client_tags or [],
            client_is_deleted=client_is_deleted,
            server_title=note.title,
            server_content=note.content,
            server_tags=note.tags or [],
            server_is_deleted=note.is_deleted,
            conflict_type=conflict_type,
            reason=reason,
        )

    def _create_note(
        self,
        note_id: Optional[str],
        title: str,
        content: str,
        tags: List[str],
        is_deleted: bool,
        version: int
    ) -> Note:
        note = Note.objects.create(
            id=note_id or uuid.uuid4(),
            workspace=self.workspace,
            title=title,
            content=content,
            tags=tags or [],
            version=version,
            is_deleted=is_deleted,
            created_by=self.device,
            updated_by=self.device,
        )
        
        NoteRevision.objects.create(
            note=note,
            version=version,
            title=title,
            content=content,
            tags=tags or [],
            is_deleted=is_deleted,
            created_by=self.device,
        )
        
        return note

    def _update_note(
        self,
        note: Note,
        title: str,
        content: str,
        tags: List[str],
        is_deleted: bool,
        new_version: int
    ) -> Note:
        note.title = title
        note.content = content
        note.tags = tags or []
        note.is_deleted = is_deleted
        note.version = new_version
        note.updated_by = self.device
        note.save()
        
        NoteRevision.objects.create(
            note=note,
            version=new_version,
            title=title,
            content=content,
            tags=tags or [],
            is_deleted=is_deleted,
            created_by=self.device,
        )
        
        return note

    def get_pending_conflicts(self) -> List[Dict[str, Any]]:
        conflicts = Conflict.objects.filter(
            workspace=self.workspace,
            resolution='pending'
        ).order_by('-created_at')
        
        result = []
        for conflict in conflicts:
            result.append({
                'id': str(conflict.id),
                'note_id': str(conflict.note.id) if conflict.note else None,
                'device_id': str(conflict.device.id) if conflict.device else None,
                'client_version': conflict.client_version,
                'server_version': conflict.server_version,
                'client_data': {
                    'title': conflict.client_title,
                    'content': conflict.client_content,
                    'tags': conflict.client_tags,
                    'is_deleted': conflict.client_is_deleted,
                },
                'server_data': {
                    'title': conflict.server_title,
                    'content': conflict.server_content,
                    'tags': conflict.server_tags,
                    'is_deleted': conflict.server_is_deleted,
                },
                'conflict_type': conflict.conflict_type,
                'reason': conflict.reason,
                'created_at': conflict.created_at.isoformat(),
            })
        
        return result

    def _resolve_single_conflict_internal(
        self,
        conflict: Conflict,
        resolution: str
    ) -> None:
        if conflict.resolution != 'pending':
            raise ValueError("Conflict already resolved")
        
        valid_resolutions = ['keep_client', 'keep_server', 'create_duplicate']
        if resolution not in valid_resolutions:
            raise ValueError(f"Invalid resolution: {resolution}")
        
        if resolution == 'keep_client':
            if conflict.note:
                new_version = max(conflict.client_version, conflict.server_version) + 1
                self._update_note(
                    note=conflict.note,
                    title=conflict.client_title,
                    content=conflict.client_content,
                    tags=conflict.client_tags,
                    is_deleted=conflict.client_is_deleted,
                    new_version=new_version
                )
        
        elif resolution == 'keep_server':
            if conflict.note:
                new_version = max(conflict.client_version, conflict.server_version) + 1
                conflict.note.version = new_version
                conflict.note.updated_by = self.device
                conflict.note.save()
        
        elif resolution == 'create_duplicate':
            if conflict.note:
                duplicate_note = Note.objects.create(
                    workspace=self.workspace,
                    title=f"{conflict.client_title} (Conflict Copy)",
                    content=conflict.client_content,
                    tags=conflict.client_tags,
                    version=1,
                    is_deleted=conflict.client_is_deleted,
                    created_by=self.device,
                    updated_by=self.device,
                )
                NoteRevision.objects.create(
                    note=duplicate_note,
                    version=1,
                    title=f"{conflict.client_title} (Conflict Copy)",
                    content=conflict.client_content,
                    tags=conflict.client_tags,
                    is_deleted=conflict.client_is_deleted,
                    created_by=self.device,
                )
        
        conflict.resolve(resolution, resolved_by=self.device)

    def resolve_conflict(
        self,
        conflict_id: str,
        resolution: str
    ) -> Dict[str, Any]:
        try:
            conflict = Conflict.objects.select_related('note').get(
                id=conflict_id,
                workspace=self.workspace,
                resolution='pending'
            )
        except Conflict.DoesNotExist:
            raise ValueError("Conflict not found or already resolved")
        
        with transaction.atomic():
            self._resolve_single_conflict_internal(conflict, resolution)
            
            SyncLog.objects.create(
                device=self.device,
                workspace=self.workspace,
                sync_type='push',
                notes_synced=0,
                conflicts_created=0,
                conflicts_resolved=1,
            )
            
            return {
                'conflict_id': str(conflict.id),
                'resolution': resolution,
                'resolved_at': conflict.resolved_at.isoformat() if conflict.resolved_at else None,
            }

    def resolve_conflicts_batch(
        self,
        resolutions: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        max_batch_size = settings.SYNC_CONFIG.get('MAX_BATCH_SIZE', 100)
        if len(resolutions) > max_batch_size:
            raise ValueError(f"Batch size exceeds maximum of {max_batch_size}")
        
        conflict_ids = []
        valid_resolutions = []
        for idx, item in enumerate(resolutions):
            conflict_id = item.get('conflict_id')
            resolution = item.get('resolution')
            index = item.get('index', idx)
            
            conflict_ids.append(str(conflict_id))
            valid_resolutions.append({
                'conflict_id': str(conflict_id),
                'resolution': resolution,
                'index': index
            })
        
        pending_conflicts = {
            str(c.id): c 
            for c in Conflict.objects.select_related('note').filter(
                id__in=conflict_ids,
                workspace=self.workspace,
                resolution='pending'
            )
        }
        
        results = []
        resolved_count = 0
        
        for item in valid_resolutions:
            conflict_id = item['conflict_id']
            resolution = item['resolution']
            index = item.get('index')
            
            result = {
                'index': index,
                'conflict_id': conflict_id,
                'success': False,
                'resolution': resolution,
                'error': None,
                'resolved_at': None
            }
            
            if conflict_id not in pending_conflicts:
                result['error'] = 'Conflict not found or already resolved'
                results.append(result)
                continue
            
            conflict = pending_conflicts[conflict_id]
            
            try:
                with transaction.atomic():
                    self._resolve_single_conflict_internal(conflict, resolution)
                
                result['success'] = True
                result['resolved_at'] = conflict.resolved_at.isoformat() if conflict.resolved_at else None
                resolved_count += 1
                
            except ValueError as e:
                result['error'] = str(e)
            except Exception as e:
                result['error'] = f'Unexpected error: {str(e)}'
            
            results.append(result)
        
        if resolved_count > 0:
            SyncLog.objects.create(
                device=self.device,
                workspace=self.workspace,
                sync_type='push',
                notes_synced=0,
                conflicts_created=0,
                conflicts_resolved=resolved_count,
            )
        
        success_count = sum(1 for r in results if r['success'])
        failure_count = len(results) - success_count
        
        return {
            'results': results,
            'summary': {
                'total': len(results),
                'success': success_count,
                'failure': failure_count
            }
        }
