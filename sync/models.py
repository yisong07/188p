import uuid
from django.db import models
from django.conf import settings
from django.utils import timezone


class Workspace(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'workspace'
        ordering = ['-created_at']

    def __str__(self):
        return self.name


class Device(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    device_id = models.CharField(max_length=255, unique=True, db_index=True)
    workspace = models.ForeignKey(
        Workspace,
        on_delete=models.CASCADE,
        related_name='devices'
    )
    name = models.CharField(max_length=255, blank=True, default='')
    
    last_sync_at = models.DateTimeField(null=True, blank=True)
    last_pull_at = models.DateTimeField(null=True, blank=True)
    last_push_at = models.DateTimeField(null=True, blank=True)
    
    last_pulled_version = models.PositiveBigIntegerField(default=0)
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'device'
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.name or 'Unnamed Device'} ({self.device_id[:10]})"
    
    def update_pull_version(self, version: int):
        self.last_pulled_version = version
        self.last_pull_at = timezone.now()
        self.last_sync_at = timezone.now()
        self.save(update_fields=[
            'last_pulled_version',
            'last_pull_at',
            'last_sync_at',
            'updated_at'
        ])
    
    def update_push_time(self):
        self.last_push_at = timezone.now()
        self.last_sync_at = timezone.now()
        self.save(update_fields=[
            'last_push_at',
            'last_sync_at',
            'updated_at'
        ])


class Note(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        Workspace,
        on_delete=models.CASCADE,
        related_name='notes'
    )
    title = models.TextField(blank=True, default='')
    content = models.TextField(blank=True, default='')
    tags = models.JSONField(default=list)
    version = models.PositiveBigIntegerField(default=1)
    is_deleted = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_by = models.ForeignKey(
        Device,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='created_notes'
    )
    updated_by = models.ForeignKey(
        Device,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='updated_notes'
    )

    class Meta:
        db_table = 'note'
        ordering = ['-updated_at']
        indexes = [
            models.Index(fields=['workspace', 'updated_at']),
            models.Index(fields=['workspace', 'version']),
            models.Index(fields=['is_deleted']),
        ]

    def __str__(self):
        return self.title or 'Untitled Note'


class NoteRevision(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    note = models.ForeignKey(
        Note,
        on_delete=models.CASCADE,
        related_name='revisions'
    )
    version = models.PositiveBigIntegerField()
    title = models.TextField(blank=True, default='')
    content = models.TextField(blank=True, default='')
    tags = models.JSONField(default=list)
    is_deleted = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        Device,
        on_delete=models.SET_NULL,
        null=True,
        blank=True
    )

    class Meta:
        db_table = 'note_revision'
        ordering = ['-version']
        unique_together = [['note', 'version']]
        indexes = [
            models.Index(fields=['note', 'version']),
        ]

    def __str__(self):
        return f"Note {self.note.id} v{self.version}"


class Conflict(models.Model):
    CONFLICT_TYPES = [
        ('version_mismatch', 'Version Mismatch'),
        ('concurrent_edit', 'Concurrent Edit'),
        ('delete_vs_edit', 'Delete vs Edit'),
    ]

    RESOLUTION_TYPES = [
        ('pending', 'Pending'),
        ('keep_client', 'Keep Client Version'),
        ('keep_server', 'Keep Server Version'),
        ('create_duplicate', 'Create Duplicate'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        Workspace,
        on_delete=models.CASCADE,
        related_name='conflicts'
    )
    note = models.ForeignKey(
        Note,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='conflicts'
    )
    device = models.ForeignKey(
        Device,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='conflicts'
    )
    
    client_version = models.PositiveBigIntegerField()
    server_version = models.PositiveBigIntegerField()
    
    client_title = models.TextField(blank=True, default='')
    client_content = models.TextField(blank=True, default='')
    client_tags = models.JSONField(default=list)
    client_is_deleted = models.BooleanField(default=False)
    
    server_title = models.TextField(blank=True, default='')
    server_content = models.TextField(blank=True, default='')
    server_tags = models.JSONField(default=list)
    server_is_deleted = models.BooleanField(default=False)
    
    conflict_type = models.CharField(
        max_length=50,
        choices=CONFLICT_TYPES,
        default='version_mismatch'
    )
    reason = models.TextField(blank=True, default='')
    
    resolution = models.CharField(
        max_length=50,
        choices=RESOLUTION_TYPES,
        default='pending'
    )
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolved_by = models.ForeignKey(
        Device,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='resolved_conflicts'
    )
    
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'conflict'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['workspace', 'resolution']),
            models.Index(fields=['created_at']),
        ]

    def __str__(self):
        return f"Conflict {self.id[:8]} - {self.get_conflict_type_display()}"

    def resolve(self, resolution: str, resolved_by: Device = None):
        if self.resolution != 'pending':
            raise ValueError("Conflict already resolved")
        
        valid_resolutions = [r[0] for r in self.RESOLUTION_TYPES if r[0] != 'pending']
        if resolution not in valid_resolutions:
            raise ValueError(f"Invalid resolution: {resolution}")
        
        self.resolution = resolution
        self.resolved_at = timezone.now()
        self.resolved_by = resolved_by
        self.save()


class SyncLog(models.Model):
    SYNC_TYPES = [
        ('pull', 'Pull'),
        ('push', 'Push'),
        ('full', 'Full Sync'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    device = models.ForeignKey(
        Device,
        on_delete=models.CASCADE,
        related_name='sync_logs'
    )
    workspace = models.ForeignKey(
        Workspace,
        on_delete=models.CASCADE,
        related_name='sync_logs'
    )
    
    sync_type = models.CharField(
        max_length=20,
        choices=SYNC_TYPES,
        default='push'
    )
    notes_synced = models.PositiveIntegerField(default=0)
    conflicts_created = models.PositiveIntegerField(default=0)
    conflicts_resolved = models.PositiveIntegerField(default=0)
    
    from_version = models.PositiveBigIntegerField(null=True, blank=True)
    to_version = models.PositiveBigIntegerField(null=True, blank=True)
    
    error_message = models.TextField(blank=True, default='')
    success = models.BooleanField(default=True)
    
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'sync_log'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['device', 'created_at']),
            models.Index(fields=['workspace', 'created_at']),
        ]

    def __str__(self):
        return f"Sync {self.id[:8]} - {self.device}"
