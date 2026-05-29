from django.urls import path
from sync.views import (
    PullView,
    PushView,
    ConflictListView,
    ResolveConflictView,
    BatchResolveConflictView,
    SyncStatusView,
)

app_name = 'sync'

urlpatterns = [
    path('pull/', PullView.as_view(), name='pull'),
    path('push/', PushView.as_view(), name='push'),
    path('conflicts/', ConflictListView.as_view(), name='conflicts'),
    path('conflicts/resolve/', ResolveConflictView.as_view(), name='resolve-conflict'),
    path('conflicts/resolve/batch/', BatchResolveConflictView.as_view(), name='resolve-conflict-batch'),
    path('status/', SyncStatusView.as_view(), name='status'),
]
