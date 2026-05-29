# NoteSync - 本地优先笔记同步后端

基于 Django 5.x + Django REST Framework 构建的本地优先笔记应用同步后端。

## 技术栈

- Python 3.11+
- Django 5.x
- Django REST Framework 3.14+
- SQLite

## 快速开始（Docker）

### 构建镜像

```bash
docker build -t notesync .
```

### 运行容器

```bash
docker run -d -p 18110:8000 --name docker-question-110 notesync
```

服务将运行在 `http://127.0.0.1:18110`

### 停止容器

```bash
docker stop docker-question-110
docker rm docker-question-110
```

## API 接口

所有接口都需要 `X-Device-Id` 请求头来标识设备身份。如果设备不存在，系统会自动创建设备和默认工作空间。

### 1. 拉取增量变更

**GET** `/api/pull/?last_sync_version={version}`

拉取自 `last_sync_version` 以来的所有笔记变更。

**请求头：**
```
X-Device-Id: device-001
```

### 2. 推送本地变更

**POST** `/api/push/`

批量推送本地修改的笔记。

**请求头：**
```
X-Device-Id: device-001
Content-Type: application/json
```

**请求体：**
```json
{
    "changes": [
        {
            "id": "12345678-1234-5678-1234-567812345678",
            "title": "Updated Note",
            "content": "New content",
            "tags": ["updated"],
            "version": 2,
            "is_deleted": false
        }
    ]
}
```

### 3. 查询待解决冲突

**GET** `/api/conflicts/`

获取当前工作空间所有待解决的冲突。

### 4. 手动解决冲突

**POST** `/api/conflicts/resolve/`

解决指定冲突，支持三种策略：`keep_client`、`keep_server`、`create_duplicate`。

### 5. 批量解决冲突

**POST** `/api/conflicts/resolve/batch/`

一次提交多条冲突的解决决策。

### 6. 获取同步状态

**GET** `/api/status/`

获取当前设备和工作空间的统计信息。

## cURL 请求示例

### 拉取变更
```bash
curl -H "X-Device-Id: my-device-001" \
     "http://127.0.0.1:18110/api/pull/?last_sync_version=0"
```

### 推送变更
```bash
curl -X POST \
     -H "X-Device-Id: my-device-001" \
     -H "Content-Type: application/json" \
     -d '{"changes": [{"id": "11111111-1111-1111-1111-111111111111", "title": "New Note", "content": "Hello World", "tags": ["test"], "version": 1, "is_deleted": false}]}' \
     http://127.0.0.1:18110/api/push/
```

### 获取状态
```bash
curl -H "X-Device-Id: my-device-001" \
     http://127.0.0.1:18110/api/status/
```

## 运行测试

```bash
docker exec docker-question-110 pytest
```