from rest_framework import serializers
from sync.models import Note, Conflict, SyncLog


class NoteSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    title = serializers.CharField(allow_blank=True, default='')
    content = serializers.CharField(allow_blank=True, default='')
    tags = serializers.ListField(
        child=serializers.CharField(),
        default=list
    )
    version = serializers.IntegerField(min_value=1, default=1)
    is_deleted = serializers.BooleanField(default=False)
    created_at = serializers.DateTimeField(read_only=True)
    updated_at = serializers.DateTimeField(read_only=True)


class PullRequestSerializer(serializers.Serializer):
    last_sync_version = serializers.IntegerField(min_value=0, default=0)


class PullResponseSerializer(serializers.Serializer):
    changes = NoteSerializer(many=True)
    current_version = serializers.IntegerField()
    has_more = serializers.BooleanField()


class PushRequestSerializer(serializers.Serializer):
    changes = NoteSerializer(many=True)
    
    def validate_changes(self, value):
        if not value:
            raise serializers.ValidationError("Changes list cannot be empty")
        if len(value) > 100:
            raise serializers.ValidationError("Maximum 100 changes per request")
        return value


class ConflictSerializer(serializers.Serializer):
    id = serializers.CharField()
    note_id = serializers.CharField(allow_null=True)
    device_id = serializers.CharField(allow_null=True)
    client_version = serializers.IntegerField()
    server_version = serializers.IntegerField()
    client_data = serializers.DictField()
    server_data = serializers.DictField()
    conflict_type = serializers.CharField()
    reason = serializers.CharField()
    created_at = serializers.CharField()


class ConflictListResponseSerializer(serializers.Serializer):
    conflicts = ConflictSerializer(many=True)
    total = serializers.IntegerField()


class ResolveConflictRequestSerializer(serializers.Serializer):
    conflict_id = serializers.UUIDField()
    resolution = serializers.ChoiceField(
        choices=['keep_client', 'keep_server', 'create_duplicate']
    )


class ResolveConflictResponseSerializer(serializers.Serializer):
    conflict_id = serializers.UUIDField()
    resolution = serializers.CharField()
    resolved_at = serializers.DateTimeField()


class BatchResolveConflictItemSerializer(serializers.Serializer):
    conflict_id = serializers.UUIDField()
    resolution = serializers.ChoiceField(
        choices=['keep_client', 'keep_server', 'create_duplicate']
    )
    index = serializers.IntegerField(required=False, min_value=0)


class BatchResolveConflictRequestSerializer(serializers.Serializer):
    resolutions = BatchResolveConflictItemSerializer(many=True)
    
    def validate_resolutions(self, value):
        if not value:
            raise serializers.ValidationError("Resolutions list cannot be empty")
        if len(value) > 100:
            raise serializers.ValidationError("Maximum 100 resolutions per request")
        return value


class BatchResolveConflictResultSerializer(serializers.Serializer):
    index = serializers.IntegerField(allow_null=True, required=False)
    conflict_id = serializers.UUIDField()
    success = serializers.BooleanField()
    resolution = serializers.CharField()
    error = serializers.CharField(allow_null=True, required=False)
    resolved_at = serializers.DateTimeField(allow_null=True, required=False)


class BatchResolveConflictSummarySerializer(serializers.Serializer):
    total = serializers.IntegerField()
    success = serializers.IntegerField()
    failure = serializers.IntegerField()


class BatchResolveConflictResponseSerializer(serializers.Serializer):
    results = BatchResolveConflictResultSerializer(many=True)
    summary = BatchResolveConflictSummarySerializer()
