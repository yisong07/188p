import pytest
import uuid
from django.test import RequestFactory
from django.conf import settings as django_settings
from sync.models import Workspace, Device, Note, NoteRevision, Conflict, SyncLog
from sync.middleware import DeviceMiddleware


@pytest.fixture
def workspace():
    return Workspace.objects.create(name='Test Workspace')


@pytest.fixture
def device(workspace):
    return Device.objects.create(
        device_id='test-device-001',
        workspace=workspace,
        name='Test Device'
    )


@pytest.fixture
def device2(workspace):
    return Device.objects.create(
        device_id='test-device-002',
        workspace=workspace,
        name='Test Device 2'
    )


@pytest.fixture
def note(workspace, device):
    note = Note.objects.create(
        id=uuid.UUID('12345678-1234-5678-1234-567812345678'),
        workspace=workspace,
        title='Test Note',
        content='Test Content',
        tags=['test', 'note'],
        version=1,
        created_by=device,
        updated_by=device
    )
    NoteRevision.objects.create(
        note=note,
        version=1,
        title='Test Note',
        content='Test Content',
        tags=['test', 'note'],
        created_by=device
    )
    return note


@pytest.fixture
def request_factory():
    return RequestFactory()


@pytest.fixture
def api_client():
    from rest_framework.test import APIClient
    return APIClient()
