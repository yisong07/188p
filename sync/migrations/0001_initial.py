import django.db.models.deletion
from django.db import migrations, models
import uuid


class Migration(migrations.Migration):

    initial = True

    dependencies = [
    ]

    operations = [
        migrations.CreateModel(
            name='Workspace',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('name', models.CharField(max_length=255)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={
                'db_table': 'workspace',
                'ordering': ['-created_at'],
            },
        ),
        migrations.CreateModel(
            name='Device',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('device_id', models.CharField(db_index=True, max_length=255, unique=True)),
                ('name', models.CharField(blank=True, default='', max_length=255)),
                ('last_sync_at', models.DateTimeField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('workspace', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='devices', to='sync.workspace')),
            ],
            options={
                'db_table': 'device',
                'ordering': ['-created_at'],
            },
        ),
        migrations.CreateModel(
            name='Note',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('title', models.TextField(blank=True, default='')),
                ('content', models.TextField(blank=True, default='')),
                ('tags', models.JSONField(default=list)),
                ('version', models.PositiveBigIntegerField(default=1)),
                ('is_deleted', models.BooleanField(default=False)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('created_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='created_notes', to='sync.device')),
                ('updated_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='updated_notes', to='sync.device')),
                ('workspace', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='notes', to='sync.workspace')),
            ],
            options={
                'db_table': 'note',
                'ordering': ['-updated_at'],
            },
        ),
        migrations.CreateModel(
            name='NoteRevision',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('version', models.PositiveBigIntegerField()),
                ('title', models.TextField(blank=True, default='')),
                ('content', models.TextField(blank=True, default='')),
                ('tags', models.JSONField(default=list)),
                ('is_deleted', models.BooleanField(default=False)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('created_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to='sync.device')),
                ('note', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='revisions', to='sync.note')),
            ],
            options={
                'db_table': 'note_revision',
                'ordering': ['-version'],
                'unique_together': {('note', 'version')},
            },
        ),
        migrations.CreateModel(
            name='Conflict',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('client_version', models.PositiveBigIntegerField()),
                ('server_version', models.PositiveBigIntegerField()),
                ('client_title', models.TextField(blank=True, default='')),
                ('client_content', models.TextField(blank=True, default='')),
                ('client_tags', models.JSONField(default=list)),
                ('client_is_deleted', models.BooleanField(default=False)),
                ('server_title', models.TextField(blank=True, default='')),
                ('server_content', models.TextField(blank=True, default='')),
                ('server_tags', models.JSONField(default=list)),
                ('server_is_deleted', models.BooleanField(default=False)),
                ('conflict_type', models.CharField(choices=[('version_mismatch', 'Version Mismatch'), ('concurrent_edit', 'Concurrent Edit'), ('delete_vs_edit', 'Delete vs Edit')], default='version_mismatch', max_length=50)),
                ('reason', models.TextField(blank=True, default='')),
                ('resolution', models.CharField(choices=[('pending', 'Pending'), ('keep_client', 'Keep Client Version'), ('keep_server', 'Keep Server Version'), ('create_duplicate', 'Create Duplicate')], default='pending', max_length=50)),
                ('resolved_at', models.DateTimeField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('device', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='conflicts', to='sync.device')),
                ('note', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='conflicts', to='sync.note')),
                ('resolved_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='resolved_conflicts', to='sync.device')),
                ('workspace', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='conflicts', to='sync.workspace')),
            ],
            options={
                'db_table': 'conflict',
                'ordering': ['-created_at'],
            },
        ),
        migrations.CreateModel(
            name='SyncLog',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('sync_type', models.CharField(choices=[('pull', 'Pull'), ('push', 'Push'), ('full', 'Full Sync')], default='push', max_length=20)),
                ('notes_synced', models.PositiveIntegerField(default=0)),
                ('conflicts_created', models.PositiveIntegerField(default=0)),
                ('conflicts_resolved', models.PositiveIntegerField(default=0)),
                ('from_version', models.PositiveBigIntegerField(blank=True, null=True)),
                ('to_version', models.PositiveBigIntegerField(blank=True, null=True)),
                ('error_message', models.TextField(blank=True, default='')),
                ('success', models.BooleanField(default=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('device', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='sync_logs', to='sync.device')),
                ('workspace', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='sync_logs', to='sync.workspace')),
            ],
            options={
                'db_table': 'sync_log',
                'ordering': ['-created_at'],
            },
        ),
        migrations.AddIndex(
            model_name='synclog',
            index=models.Index(fields=['device', 'created_at'], name='synclog_device_created_at_idx'),
        ),
        migrations.AddIndex(
            model_name='synclog',
            index=models.Index(fields=['workspace', 'created_at'], name='synclog_workspace_created_at_idx'),
        ),
        migrations.AddIndex(
            model_name='conflict',
            index=models.Index(fields=['workspace', 'resolution'], name='conflict_workspace_resolution_idx'),
        ),
        migrations.AddIndex(
            model_name='conflict',
            index=models.Index(fields=['created_at'], name='conflict_created_at_idx'),
        ),
        migrations.AddIndex(
            model_name='noterevision',
            index=models.Index(fields=['note', 'version'], name='noterevision_note_version_idx'),
        ),
        migrations.AddIndex(
            model_name='note',
            index=models.Index(fields=['workspace', 'updated_at'], name='note_workspace_updated_at_idx'),
        ),
        migrations.AddIndex(
            model_name='note',
            index=models.Index(fields=['workspace', 'version'], name='note_workspace_version_idx'),
        ),
        migrations.AddIndex(
            model_name='note',
            index=models.Index(fields=['is_deleted'], name='note_is_deleted_idx'),
        ),
    ]
