# SmartSOP Backend API 文档

> **版本**: 0.5.0 | **基础路径**: `http://<host>:8000` | **协议**: REST + WebRTC + WebSocket

---

## 目录

- **概述**
  - [核心业务流程](#核心业务流程)
  - [双通道架构](#双通道架构)
  - [启动方式](#启动方式)
- [通用约定](#通用约定)
- [健康检查](#健康检查)
- [Task — 任务管理](#task--任务管理)
- [Assessment — 考评会话](#assessment--考评会话)
- [State — 状态查询](#state--状态查询)
- [Score — 评分](#score--评分)
- [Report — 报告](#report--报告)
- [AI Event — AI 引擎事件流](#ai-event--ai-引擎事件流)
- [Engine — AI 引擎控制](#engine--ai-引擎控制)
- [Session — 会话信息](#session--会话信息)
- [WebRTC — 视频流传输](#webrtc--视频流传输)
- [WebSocket — 实时状态推送](#websocket--实时状态推送)
- [SOP 状态机说明](#sop-状态机说明)
- [前端集成指南](#前端集成指南)
- [典型调用流程](#典型调用流程)

---

## 概述

SmartSOP Backend 是一个基于 **FastAPI** 构建的 SOP（标准作业流程）合规检测后端服务。它为前端的 AI 视觉引擎提供事件接收、状态管理、考评打分和报告生成等能力。

**核心业务流程**：

```
创建任务 → 开始考评 → AI引擎推送事件 → 状态机转换 → 评分 → 结束考评 → 生成报告
```

**双通道架构**：

```
WebRTC 视频通道 (<500ms)  ←→  浏览器播放视频
WebSocket 数据通道 (<100ms) ←→  实时状态/AI结果/评分推送
REST API                  ←→  控制接口（任务/考评/报告）
```

**启动方式**：

```bash
# 方式 1: 仅启动 API 服务
uvicorn backend.api.app:create_app --factory --host 0.0.0.0 --port 8000

# 方式 2: 启动视频识别 + API 服务（推荐）
python app/main.py --sop-model models/detection/yolo12s-sop.pt --serve

# 方式 3: 仅启动 API 服务（不运行 AI 引擎，通过 Engine API 远程控制）
python app/main.py --serve-only
```

启动后可访问自动生成的交互式文档：
- Swagger UI: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`

### `python app/main.py` 参数说明

| 参数               | 默认值          | 说明                                              |
|--------------------|----------------|---------------------------------------------------|
| `--video`          | 内置默认视频    | 视频文件路径                                       |
| `--sop-model`      | `null`         | SOP 检测模型路径（指定后启用 SOP 双模型模式）       |
| `--safety-model`   | 内置默认模型    | 劳保检测模型路径                                   |
| `--det-model`      | 内置默认模型    | 通用检测模型路径（未指定 `--sop-model` 时使用）     |
| `--conf`           | `0.15`         | 检测置信度阈值                                     |
| `--device`         | `gpu`          | 计算设备（`gpu` / `cpu` / 指定 GPU 编号）          |
| `--skip-frames`    | `2`            | 每 N 帧执行一次 YOLO 推理                          |
| `--batch-size`     | `4`            | YOLO 批推理大小                                    |
| `--roi`            | `556 355 1635 1119` | ROI 区域 (X Y W H)                           |
| `--draw-roi`       | 禁用           | 启动时弹出 ROI 选择窗口                            |
| `--no-smooth`      | 禁用           | 禁用平滑播放，按 `--render-fps` 渲染               |
| `--render-fps`     | `10`           | `--no-smooth` 模式下的渲染帧率                     |
| **服务相关参数**   |                |                                                   |
| `--serve`          | 禁用           | 启用 Backend API 服务（WebRTC + WebSocket + REST）  |
| `--serve-only`     | 禁用           | 仅启动 API 服务器，不运行 AI 引擎（通过 Engine API 远程控制） |
| `--host`           | `0.0.0.0`      | API 服务监听地址                                   |
| `--port`           | `8000`         | API 服务监听端口                                   |
| `--session-id`     | 自动生成        | 会话 ID（WebRTC/WebSocket 共用）                   |

> **`--serve` vs `--serve-only`**：
> - `--serve`：启动 AI 引擎 + API 服务，视频分析在本地运行
> - `--serve-only`：仅启动 API 服务，AI 引擎通过 `POST /api/v1/engine/start` 远程启动（适合前端控制场景）

---

## 通用约定

### 统一响应格式

所有接口返回统一的 `ApiResponse` 结构：

```json
{
  "code": 0,
  "message": "success",
  "data": { ... }
}
```

| 字段      | 类型     | 说明                                         |
|-----------|----------|----------------------------------------------|
| `code`    | `int`    | `0` 表示成功，非 `0` 表示错误                 |
| `message` | `string` | 描述信息                                      |
| `data`    | `object` | 业务数据（可为 `null`）                        |

### 分页参数

列表接口统一使用 Query 参数分页：

| 参数        | 类型  | 默认值 | 说明           |
|-------------|-------|--------|----------------|
| `page`      | `int` | `1`    | 页码（≥ 1）    |
| `page_size` | `int` | `20`   | 每页条数（1~100）|

### 错误码

| HTTP 状态码 | 说明                |
|-------------|---------------------|
| `200`       | 请求成功             |
| `400`       | 请求参数错误         |
| `404`       | 资源不存在           |
| `500`       | 服务端内部错误       |
| `501`       | 功能未实现           |

---

## 健康检查

### `GET /health`

检查服务是否存活。

**请求**：无参数

**响应**：

```json
{
  "status": "ok",
  "services": {
    "rest_api": true,
    "webrtc": true,
    "websocket": true
  }
}
```

---

## Task — 任务管理

> **前缀**: `/api/v1/task` | **标签**: `task`

任务（Task）是整个考评流程的顶层实体，代表一次待检测的视频分析任务。

### 数据模型

#### TaskCreate（创建请求）

```json
{
  "name": "小部件检修线-第3批次",
  "workstation": "12号检修工作台",
  "video_path": "/storage/video/pending/sample.mp4"
}
```

| 字段           | 类型     | 必填 | 约束          | 说明         |
|----------------|----------|------|---------------|--------------|
| `name`         | `string` | 是   | 1~256 字符    | 任务名称     |
| `workstation`  | `string` | 否   | ≤128 字符     | 工作台名称   |
| `video_path`   | `string` | 是   | 1~512 字符    | 视频文件路径 |

#### TaskUpdate（更新请求）

所有字段可选，仅传入需要更新的字段：

```json
{
  "name": "新名称",
  "status": "completed"
}
```

| 字段           | 类型     | 约束                                        | 说明         |
|----------------|----------|---------------------------------------------|--------------|
| `name`         | `string` | ≤256 字符                                   | 任务名称     |
| `workstation`  | `string` | ≤128 字符                                   | 工作台名称   |
| `video_path`   | `string` | ≤512 字符                                   | 视频文件路径 |
| `status`       | `string` | `pending` \| `running` \| `completed` \| `failed` | 任务状态     |

#### TaskResponse（响应体）

```json
{
  "id": 1,
  "name": "小部件检修线-第3批次",
  "workstation": "12号检修工作台",
  "video_path": "/storage/video/pending/sample.mp4",
  "status": "pending",
  "created_at": "2026-06-30T10:00:00",
  "updated_at": "2026-06-30T10:00:00"
}
```

### 接口列表

---

### `POST /api/v1/task` — 创建任务

创建一个新的视频分析任务。

**请求体**：`TaskCreate`

**响应**：`ApiResponse[TaskResponse]`

```bash
curl -X POST http://localhost:8000/api/v1/task \
  -H "Content-Type: application/json" \
  -d '{"name": "小部件检修", "workstation": "12号台", "video_path": "/video/sample.mp4"}'
```

---

### `GET /api/v1/task` — 任务列表

分页查询所有任务。

**Query 参数**：`page`（默认 1）、`page_size`（默认 20）

**响应**：`ApiResponse[TaskListResponse]`

```json
{
  "code": 0,
  "message": "success",
  "data": {
    "items": [ { "id": 1, "name": "...", ... } ],
    "total": 42
  }
}
```

---

### `GET /api/v1/task/{task_id}` — 获取单个任务

**路径参数**：`task_id`（int）

**响应**：`ApiResponse[TaskResponse]`

**错误**：`404` — 任务不存在

---

### `PATCH /api/v1/task/{task_id}` — 更新任务

部分更新任务字段，仅传入需要修改的字段。

**路径参数**：`task_id`（int）

**请求体**：`TaskUpdate`

**响应**：`ApiResponse[TaskResponse]`

**错误**：`404` — 任务不存在

---

### `DELETE /api/v1/task/{task_id}` — 删除任务

**路径参数**：`task_id`（int）

**响应**：`ApiResponse`（`message: "deleted"`）

**错误**：`404` — 任务不存在

---

## Assessment — 考评会话

> **前缀**: `/api/v1/assessment` | **标签**: `assessment`

考评会话（Assessment）绑定到一个任务，记录一次完整的 SOP 合规检测过程。

### 数据模型

#### AssessmentCreate（创建请求）

```json
{
  "task_id": 1
}
```

| 字段      | 类型  | 必填 | 说明           |
|-----------|-------|------|----------------|
| `task_id` | `int` | 是   | 关联的任务 ID  |

#### AssessmentResponse（响应体）

```json
{
  "id": 1,
  "task_id": 1,
  "started_at": "2026-06-30T10:00:00",
  "ended_at": null,
  "final_state": "S3: 检查整杆",
  "total_frames": 5400,
  "fps": 30.0
}
```

| 字段           | 类型              | 说明                         |
|----------------|-------------------|------------------------------|
| `id`           | `int`             | 考评 ID                      |
| `task_id`      | `int`             | 关联任务 ID                  |
| `started_at`   | `datetime`        | 开始时间                     |
| `ended_at`     | `datetime \| null`| 结束时间（未结束时为 null）   |
| `final_state`  | `string`          | 最终 SOP 状态                |
| `total_frames` | `int`             | 总处理帧数                   |
| `fps`          | `float`           | 视频帧率                     |

#### AssessmentDetailResponse（详情响应）

继承 `AssessmentResponse`，额外包含：

```json
{
  "...AssessmentResponse 字段...",
  "state_transitions": [
    { "state": "S0: 劳保检查", "action": "safety_passed", "frame_id": 120 },
    { "state": "S1: 拆卸杠杆", "action": "lever_detected", "frame_id": 450 }
  ],
  "scores": [
    { "state": "S0: 劳保检查", "score": 15.0 },
    { "state": "S1: 拆卸杠杆", "score": 10.0 }
  ]
}
```

### 接口列表

---

### `POST /api/v1/assessment` — 开始考评

为指定任务创建并启动一个考评会话。

**请求体**：`AssessmentCreate`

**响应**：`ApiResponse[AssessmentResponse]`

**错误**：`404` — 关联任务不存在

```bash
curl -X POST http://localhost:8000/api/v1/assessment \
  -H "Content-Type: application/json" \
  -d '{"task_id": 1}'
```

---

### `GET /api/v1/assessment` — 考评列表

分页查询所有考评会话。

**Query 参数**：`page`、`page_size`

**响应**：`ApiResponse[AssessmentListResponse]`

---

### `GET /api/v1/assessment/{assessment_id}` — 考评详情

获取考评的完整详情，包括状态转换历史和每步评分。

**路径参数**：`assessment_id`（int）

**响应**：`ApiResponse[AssessmentDetailResponse]`

**错误**：`404` — 考评不存在

---

### `POST /api/v1/assessment/{assessment_id}/finish` — 结束考评

标记考评会话为已完成，记录最终状态和视频元数据。

**路径参数**：`assessment_id`（int）

**Query 参数**：

| 参数           | 类型     | 默认值 | 说明             |
|----------------|----------|--------|------------------|
| `final_state`  | `string` | `""`   | 最终 SOP 状态    |
| `total_frames` | `int`    | `0`    | 总处理帧数       |
| `fps`          | `float`  | `0.0`  | 视频帧率         |

**响应**：`ApiResponse[AssessmentResponse]`

**错误**：`404` — 考评不存在

```bash
curl -X POST "http://localhost:8000/api/v1/assessment/1/finish?final_state=S7%3A%20%E5%AE%8C%E6%88%90&total_frames=5400&fps=30.0"
```

---

## State — 状态查询

> **前缀**: `/api/v1/state` | **标签**: `state`

查询考评会话的 SOP 状态机当前状态及转换历史。

### 数据模型

#### StateResponse

```json
{
  "assessment_id": 1,
  "current_state": "S3: 检查整杆",
  "states_completed": 3,
  "states_total": 8,
  "transitions": [
    {
      "state": "S0: 劳保检查",
      "action": "safety_passed",
      "frame_id": 120,
      "timestamp_sec": 4.0,
      "details": {}
    }
  ]
}
```

| 字段               | 类型     | 说明                       |
|--------------------|----------|----------------------------|
| `assessment_id`    | `int`    | 考评 ID                    |
| `current_state`    | `string` | 当前 SOP 状态              |
| `states_completed` | `int`    | 已完成的步骤数             |
| `states_total`     | `int`    | 总步骤数（8 步：S0~S7）    |
| `transitions`      | `array`  | 状态转换记录列表           |

#### StateTransitionResponse

```json
{
  "state": "S1: 拆卸杠杆",
  "action": "lever_detected",
  "frame_id": 450,
  "timestamp_sec": 15.0,
  "details": {}
}
```

### 接口列表

---

### `GET /api/v1/state/{assessment_id}` — 当前状态

获取指定考评的 SOP 状态机当前状态和转换历史。

**路径参数**：`assessment_id`（int）

**响应**：`ApiResponse[StateResponse]`

**错误**：`404` — 考评不存在

---

### `GET /api/v1/state/{assessment_id}/transitions` — 转换历史

获取指定考评的全部状态转换记录。

**路径参数**：`assessment_id`（int）

**响应**：`ApiResponse[list[StateTransitionResponse]]`

```json
{
  "code": 0,
  "message": "success",
  "data": [
    { "state": "S0: 劳保检查", "action": "safety_passed", "frame_id": 120, "timestamp_sec": 4.0, "details": {} },
    { "state": "S1: 拆卸杠杆", "action": "lever_detected", "frame_id": 450, "timestamp_sec": 15.0, "details": {} }
  ]
}
```

---

## Score — 评分

> **前缀**: `/api/v1/score` | **标签**: `score`

触发评分计算并查询评分结果。

### 数据模型

#### ScoreResponse

```json
{
  "assessment_id": 1,
  "total_score": 85.0,
  "step_scores": [
    {
      "state": "S0: 劳保检查",
      "score": 15.0,
      "deductions": []
    },
    {
      "state": "S2: 清洁球头",
      "score": 8.0,
      "deductions": [
        { "reason": "清洁时间不足", "points": -2.0 }
      ]
    }
  ]
}
```

| 字段             | 类型              | 说明                     |
|------------------|-------------------|--------------------------|
| `assessment_id`  | `int`             | 考评 ID                  |
| `total_score`    | `float \| null`   | 总分（满分 100）          |
| `step_scores`    | `array`           | 各步骤评分明细           |

#### ScoreDetailResponse（步骤评分）

| 字段          | 类型              | 说明                 |
|---------------|-------------------|----------------------|
| `state`       | `string`          | SOP 步骤名称         |
| `score`       | `float \| null`   | 该步骤得分           |
| `deductions`  | `array`           | 扣分明细列表         |

### 接口列表

---

### `POST /api/v1/score/{assessment_id}/evaluate` — 触发评分

对指定考评执行评分计算（根据规则引擎对各步骤打分）。

**路径参数**：`assessment_id`（int）

**响应**：`ApiResponse[ScoreResponse]`

**错误**：`404` — 考评不存在

```bash
curl -X POST http://localhost:8000/api/v1/score/1/evaluate
```

---

### `GET /api/v1/score/{assessment_id}` — 查询评分

获取已计算的评分结果（需先调用 evaluate 接口）。

**路径参数**：`assessment_id`（int）

**响应**：`ApiResponse[ScoreResponse]`

**错误**：`404` — 考评不存在

---

## Report — 报告

> **前缀**: `/api/v1/report` | **标签**: `report`

生成和查询考评报告（JSON 格式，存储于 `storage/reports/` 目录）。

### 数据模型

#### ReportResponse

```json
{
  "id": 1,
  "assessment_id": 1,
  "video_path": "/storage/video/pending/sample.mp4",
  "report_json": {
    "task": { "name": "...", "workstation": "..." },
    "assessment": { "started_at": "...", "ended_at": "..." },
    "scores": { "total_score": 85.0, "steps": [...] },
    "transitions": [...]
  },
  "file_path": "/storage/reports/report_xxx.json"
}
```

| 字段             | 类型              | 说明                         |
|------------------|-------------------|------------------------------|
| `id`             | `int`             | 报告 ID                      |
| `assessment_id`  | `int`             | 关联考评 ID                  |
| `video_path`     | `string`          | 视频路径                     |
| `report_json`    | `object`          | 报告完整 JSON 内容           |
| `file_path`      | `string \| null`  | 报告文件磁盘路径             |

### 接口列表

---

### `POST /api/v1/report/{assessment_id}` — 生成报告

根据考评数据生成完整报告并持久化到磁盘。

**路径参数**：`assessment_id`（int）

**响应**：`ApiResponse[ReportResponse]`

**错误**：`404` — 考评不存在

```bash
curl -X POST http://localhost:8000/api/v1/report/1
```

---

### `GET /api/v1/report` — 报告列表

分页查询所有已生成的报告。

**Query 参数**：`page`、`page_size`

**响应**：`ApiResponse[ReportListResponse]`

---

### `GET /api/v1/report/{report_id}` — 获取单个报告

**路径参数**：`report_id`（int）

**响应**：`ApiResponse[ReportResponse]`

**错误**：`404` — 报告不存在

---

## AI Event — AI 引擎事件流

> **前缀**: `/api/v1/ai_event` | **标签**: `ai_event`

接收来自 `ai-engine` 视觉引擎的结构化事件，驱动状态机进行状态转换。这是 AI 感知层与业务逻辑层之间的核心通信接口。

### 数据模型

#### AIEventPayload（通用事件载荷）

```json
{
  "event_type": "safety",
  "frame_id": 120,
  "timestamp": 4.0,
  "detections": [
    {
      "class_id": 0,
      "class_name": "gloves",
      "bbox": [100.0, 200.0, 300.0, 400.0],
      "conf": 0.92
    }
  ],
  "hand_keypoints": [],
  "target_bbox": [],
  "distance": Infinity,
  "track_id": 0,
  "bbox": [],
  "orientation": "",
  "delta_cy": 0.0,
  "orientation_changed": false
}
```

| 字段                   | 类型            | 说明                                              |
|------------------------|-----------------|---------------------------------------------------|
| `event_type`           | `string`        | **必填**。事件类型，见下表                         |
| `frame_id`             | `int`           | **必填**。当前帧号                                 |
| `timestamp`            | `float`         | 视频时间戳（秒）                                   |
| `detections`           | `array`         | 检测目标列表（safety / sop_detection 事件使用）     |
| `hand_keypoints`       | `array[array]`  | 手部关键点坐标（hand_interaction 事件使用）         |
| `target_bbox`          | `array[float]`  | 目标边界框（hand_interaction 事件使用）             |
| `distance`             | `float`         | 手-目标距离（hand_interaction 事件使用）            |
| `track_id`             | `int`           | 跟踪 ID（rod_motion 事件使用）                     |
| `bbox`                 | `array[float]`  | 杆边界框（rod_motion 事件使用）                    |
| `orientation`          | `string`        | 杆方向：`horizontal` \| `vertical`（rod_motion）   |
| `delta_cy`             | `float`         | 杆中心 Y 轴位移（rod_motion 事件使用）              |
| `orientation_changed`  | `bool`          | 杆方向是否发生变化（rod_motion 事件使用）           |

### 事件类型

| `event_type`       | 说明                   | 关键字段                                     | 触发状态   |
|--------------------|------------------------|----------------------------------------------|------------|
| `safety`           | S0 劳保检测事件         | `detections`（gloves/helmet/glasses 等）      | S0 → S1    |
| `sop_detection`    | S1/S3 SOP 目标检测事件  | `detections`（rod/lever/detergent 等）        | S1、S3     |
| `hand_interaction` | S2 手部交互事件         | `hand_keypoints`, `target_bbox`, `distance`   | S2 → S3    |
| `rod_motion`       | S3 杆运动事件           | `track_id`, `bbox`, `orientation`, `delta_cy` | S3 → S4    |

#### DetectionItem（检测项）

```json
{
  "class_id": 0,
  "class_name": "gloves",
  "bbox": [100.0, 200.0, 300.0, 400.0],
  "conf": 0.92
}
```

### 接口列表

---

### `POST /api/v1/ai_event/{assessment_id}` — 推送事件

将 AI 引擎检测到的事件推送给指定考评，状态机根据事件内容进行状态转换。

**路径参数**：`assessment_id`（int）

**请求体**：`AIEventPayload`

**响应**：`ApiResponse`（`message: "event processed"`）

**错误**：
- `400` — 事件数据无效（如非法 event_type）
- `500` — 事件处理失败

**示例 — 推送劳保检测事件**：

```bash
curl -X POST http://localhost:8000/api/v1/ai_event/1 \
  -H "Content-Type: application/json" \
  -d '{
    "event_type": "safety",
    "frame_id": 120,
    "timestamp": 4.0,
    "detections": [
      {"class_id": 0, "class_name": "gloves", "bbox": [100, 200, 300, 400], "conf": 0.92},
      {"class_id": 1, "class_name": "helmet", "bbox": [150, 50, 350, 200], "conf": 0.88}
    ]
  }'
```

**示例 — 推送杆运动事件**：

```bash
curl -X POST http://localhost:8000/api/v1/ai_event/1 \
  -H "Content-Type: application/json" \
  -d '{
    "event_type": "rod_motion",
    "frame_id": 3500,
    "timestamp": 116.67,
    "track_id": 1,
    "bbox": [200, 100, 800, 150],
    "orientation": "vertical",
    "delta_cy": -45.5,
    "orientation_changed": true
  }'
```

---

## Engine — AI 引擎控制

> **前缀**: `/api/v1/engine` | **标签**: `engine`

AI 引擎控制端点，提供远程启动、停止和状态查询能力。前端可通过这些接口控制视频识别流水线的运行。

### 数据模型

#### EngineStartRequest（启动请求）

```json
{
  "video_path": "/storage/video/pending/sample.mp4",
  "sop_model": "models/detection/yolo12s-sop.pt",
  "safety_model": "models/detection/yolo12s-safety.pt",
  "loop": true,
  "realtime": true
}
```

| 字段           | 类型      | 默认值 | 说明                                              |
|----------------|-----------|--------|---------------------------------------------------|
| `video_path`   | `string`  | `null` | 视频文件路径（为 null 时使用默认视频）             |
| `sop_model`    | `string`  | `null` | SOP 检测模型路径（为 null 时使用默认模型）         |
| `safety_model` | `string`  | `null` | 劳保检测模型路径（为 null 时使用默认模型）         |
| `loop`         | `bool`    | `true` | 是否循环播放视频                                  |
| `realtime`     | `bool`    | `true` | `true`=按原始帧率播放，`false`=加速（不限速）      |

#### EngineStatusResponse（状态响应）

```json
{
  "state": "running",
  "session_id": "smartsop-a1b2c3d4",
  "loop": true,
  "video": "/storage/video/pending/sample.mp4",
  "error": null
}
```

| 字段         | 类型              | 说明                                              |
|--------------|-------------------|---------------------------------------------------|
| `state`      | `string`          | 引擎状态：`idle` \| `running` \| `stopping`       |
| `session_id` | `string`          | 当前会话 ID                                       |
| `loop`       | `bool`            | 是否循环播放                                      |
| `video`      | `string \| null`  | 当前分析的视频路径                                |
| `error`      | `string \| null`  | 错误信息（正常运行时为 null）                     |

### 接口列表

---

### `POST /api/v1/engine/start` — 启动引擎

启动 AI 引擎（视频分析 + SOP 状态机）。如果模型路径未指定，将自动使用 `models/detection/` 目录下的默认模型。

**请求体**：`EngineStartRequest`（所有字段可选）

**响应**：`ApiResponse`

```json
{
  "code": 0,
  "message": "success",
  "data": {
    "status": "started",
    "session_id": "smartsop-a1b2c3d4",
    "video": "/storage/video/pending/sample.mp4"
  }
}
```

> `status` 可能值：`started`（成功启动）、`already_running`（引擎已在运行）

```bash
curl -X POST http://localhost:8000/api/v1/engine/start \
  -H "Content-Type: application/json" \
  -d '{"video_path": "/video/sample.mp4", "realtime": true}'
```

**错误**：`500` — 引擎启动失败（如已在运行）

---

### `POST /api/v1/engine/stop` — 停止引擎

停止正在运行的 AI 引擎。

**请求**：无参数

**响应**：`ApiResponse`

```json
{
  "code": 0,
  "message": "success",
  "data": {
    "status": "stopped"
  }
}
```

> `status` 可能值：`stopped`（成功停止）、`not_running`（引擎未在运行）

```bash
curl -X POST http://localhost:8000/api/v1/engine/stop
```

---

### `GET /api/v1/engine/status` — 引擎状态

获取 AI 引擎当前运行状态。

**请求**：无参数

**响应**：`ApiResponse[EngineStatusResponse]`

```bash
curl http://localhost:8000/api/v1/engine/status
```

---

## Session — 会话信息

> **前缀**: `/api/v1/session` | **标签**: `session`

查询当前活跃会话的状态、连接统计和端点信息。

### `GET /api/v1/session` — 获取当前会话

**响应**：

```json
{
  "code": 0,
  "message": "success",
  "data": {
    "session_id": "smartsop-a1b2c3d4",
    "state_machine_state": "S1: 拆卸杠杆",
    "host": "0.0.0.0",
    "port": 8000,
    "webrtc": { "active_peers": 1, "peer_ids": ["smartsop-a1b2c3d4"] },
    "websocket": { "active_sessions": { "smartsop-a1b2c3d4": 1 }, "total_connections": 1 },
    "endpoints": {
      "webrtc_offer": "http://0.0.0.0:8000/webrtc/offer",
      "websocket": "ws://0.0.0.0:8000/ws/smartsop-a1b2c3d4",
      "health": "http://0.0.0.0:8000/health",
      "docs": "http://0.0.0.0:8000/docs"
    }
  }
}
```

---

## WebRTC — 视频流传输

> **前缀**: `/webrtc` | **标签**: `WebRTC`

基于 aiortc 实现的 WebRTC 视频流服务，将 AI 处理后的视频帧实时传输到前端浏览器（延迟 < 500ms）。

### 连接流程

```
浏览器 (RTCPeerConnection)
  │
  ├─ 1. createOffer() → 本地 SDP offer
  ├─ 2. POST /webrtc/offer { session_id, sdp } → 服务端 SDP answer
  ├─ 3. setRemoteDescription(answer)
  ├─ 4. ICE candidate 交换 (POST /webrtc/ice-candidate)
  └─ 5. 视频流开始播放
```

### 接口列表

---

### `POST /webrtc/offer` — SDP Offer 交换

浏览器发送本地 offer，服务端返回 answer。

**请求体**：

```json
{
  "session_id": "smartsop-a1b2c3d4",
  "sdp": "v=0\r\no=- ...",
  "type": "offer"
}
```

**响应**：

```json
{
  "sdp": "v=0\r\no=- ...",
  "type": "answer"
}
```

---

### `POST /webrtc/answer` — SDP Answer 处理

**请求体**：

```json
{
  "session_id": "smartsop-a1b2c3d4",
  "sdp": "v=0\r\no=- ..."
}
```

---

### `POST /webrtc/ice-candidate` — ICE Candidate 交换

**请求体**：

```json
{
  "session_id": "smartsop-a1b2c3d4",
  "candidate": {
    "candidate": "candidate:1 1 udp 2130706431 ...",
    "sdpMid": "0",
    "sdpMLineIndex": 0
  }
}
```

---

### `GET /webrtc/stats` — 连接统计

**响应**：

```json
{
  "active_peers": 1,
  "peer_ids": ["smartsop-a1b2c3d4"]
}
```

---

### `POST /webrtc/close/{session_id}` — 关闭会话

关闭指定 session 的 WebRTC 连接。

---

## WebSocket — 实时状态推送

> **端点**: `ws://<host>:<port>/ws/{session_id}` | **标签**: `WebSocket`

WebSocket 实时推送 AI 检测结果、状态机变更、评分更新等事件到前端（延迟 < 100ms）。

### 连接方式

```
ws://localhost:8000/ws/{session_id}
```

连接成功后收到欢迎消息：

```json
{
  "type": "connected",
  "session_id": "smartsop-a1b2c3d4",
  "message": "WebSocket connection established"
}
```

### 事件类型

#### 1. `state_change` — 状态机状态变更

```json
{
  "type": "state_change",
  "state": "S1: 拆卸杠杆",
  "prev_state": "S0: 劳保检查",
  "session_id": "smartsop-a1b2c3d4",
  "timestamp": 1719760000.123
}
```

#### 2. `ai_result` — AI 检测结果

```json
{
  "type": "ai_result",
  "data": {
    "event_type": "safety",
    "frame_id": 120,
    "detections": [
      {"class_name": "gloves", "conf": 0.92}
    ]
  },
  "session_id": "smartsop-a1b2c3d4",
  "timestamp": 1719760004.0
}
```

#### 3. `score_update` — 评分更新

```json
{
  "type": "score_update",
  "score": 95,
  "reason": "S0 劳保检查通过",
  "session_id": "smartsop-a1b2c3d4",
  "timestamp": 1719760004.5
}
```

#### 4. `task_complete` — 任务完成

```json
{
  "type": "task_complete",
  "result": "PASS",
  "session_id": "smartsop-a1b2c3d4",
  "timestamp": 1719760180.0
}
```

### `GET /ws/stats` — WebSocket 统计

**响应**：

```json
{
  "active_sessions": { "smartsop-a1b2c3d4": 1 },
  "total_connections": 1
}
```

---

## 前端集成指南

### 完整前端集成示例

```javascript
const SESSION_ID = 'smartsop-a1b2c3d4';
const WS_URL = `ws://localhost:8000/ws/${SESSION_ID}`;
const API_BASE = 'http://localhost:8000';

// ═══ 1. WebSocket 状态推送 ═══
const ws = new WebSocket(WS_URL);
ws.onmessage = (event) => {
  const msg = JSON.parse(event.data);
  switch (msg.type) {
    case 'state_change':
      console.log(`状态变更: ${msg.prev_state} → ${msg.state}`);
      updateStateUI(msg.state);
      break;
    case 'ai_result':
      console.log(`AI 结果: ${msg.data.event_type}`, msg.data.detections);
      break;
    case 'score_update':
      console.log(`评分: ${msg.score} (${msg.reason})`);
      break;
    case 'task_complete':
      console.log(`任务完成: ${msg.result}`);
      break;
  }
};

// ═══ 2. WebRTC 视频流 ═══
async function startWebRTC() {
  const pc = new RTCPeerConnection();
  
  pc.ontrack = (event) => {
    // 将视频流绑定到 <video> 元素
    document.getElementById('video').srcObject = event.streams[0];
  };
  
  // 添加接收轨道
  pc.addTransceiver('video', { direction: 'recvonly' });
  
  // 创建 offer 并发送给服务端
  const offer = await pc.createOffer();
  await pc.setLocalDescription(offer);
  
  const resp = await fetch(`${API_BASE}/webrtc/offer`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      session_id: SESSION_ID,
      sdp: pc.localDescription.sdp,
      type: 'offer',
    }),
  });
  const answer = await resp.json();
  
  await pc.setRemoteDescription(
    new RTCSessionDescription({ sdp: answer.sdp, type: answer.type })
  );
  
  // ICE candidate 交换
  pc.onicecandidate = async (event) => {
    if (event.candidate) {
      await fetch(`${API_BASE}/webrtc/ice-candidate`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          session_id: SESSION_ID,
          candidate: event.candidate.toJSON(),
        }),
      });
    }
  };
}

startWebRTC();
```

---

## SOP 状态机说明

SOP 状态机定义了 8 个严格顺序的步骤状态（当前实现 S0→S3，S4→S6 为预留扩展）：

| 状态码  | 名称           | 说明                           | 触发事件类型         | 状态       |
|---------|----------------|--------------------------------|----------------------|------------|
| `S0`    | 劳保检查       | 检测手套/头盔/护目镜等劳保用品  | `safety`             | ✅ 已实现   |
| `S1`    | 拆卸杠杆       | 清洁剂静止检测触发流转          | `sop_detection`      | ✅ 已实现   |
| `S2`    | 清洁球头       | 杆竖直方向确认触发流转          | `sop_detection`      | ✅ 已实现   |
| `S3`    | 检查整杆       | 终态，杆抬起检测                | `sop_detection`      | ✅ 已实现   |
| `S4`    | 装配球头       | 球头装配动作检测                | —                    | 🔲 预留     |
| `S5`    | 装配套筒       | 套筒装配动作检测                | —                    | 🔲 预留     |
| `S6`    | 组装杠杆       | 杠杆组装动作检测                | —                    | 🔲 预留     |
| `S7`    | 完成           | 所有步骤完成                    | —                    | 🔲 预留     |

**当前状态流转**：`S0 → S1 → S2 → S3`（严格顺序，S3 为终态）

每个状态转换都需要满足特定的确认帧数阈值（防止误判），具体参数在 `backend/config/rules.yaml` 中配置。

---

## 典型调用流程

### 完整考评流程（REST API）

```
1. POST   /api/v1/task                          → 创建任务（获得 task_id）
2. POST   /api/v1/assessment                    → 开始考评（获得 assessment_id）
3. POST   /api/v1/ai_event/{assessment_id}      → 持续推送 AI 事件（循环调用）
   ├── event_type: "safety"                     → S0 劳保检测
   ── event_type: "sop_detection"              → S1/S2/S3 SOP 目标检测
4. GET    /api/v1/state/{assessment_id}         → 实时查询当前状态（可轮询）
5. POST   /api/v1/assessment/{assessment_id}/finish → 结束考评
6. POST   /api/v1/score/{assessment_id}/evaluate   → 触发评分
7. POST   /api/v1/report/{assessment_id}           → 生成报告
```

### 远程引擎控制流程（Engine API）

```
1. POST   /api/v1/engine/start                  → 启动 AI 引擎（可选指定视频/模型）
2. GET    /api/v1/engine/status                 → 查询引擎运行状态
3. （引擎自动运行，通过 WebSocket 推送实时状态）
4. POST   /api/v1/engine/stop                   → 停止引擎
```

### 实时双通道流程（WebRTC + WebSocket）

```
1. POST   /api/v1/engine/start                  → 启动引擎
   └─ 服务器打印 session_id 和连接 URL

2. GET /api/v1/session → 获取当前 session_id 和端点信息

3. WebSocket 连接:
   ws://localhost:8000/ws/{session_id}
   └─ 实时接收 state_change / ai_result / score_update / task_complete

4. WebRTC 连接:
   POST /webrtc/offer → 浏览器 SDP 交换
   └─ 视频流开始播放

5. POST   /api/v1/engine/stop                   → 停止引擎
```

### 完整示例

```bash
# 1. 创建任务
TASK=$(curl -s -X POST http://localhost:8000/api/v1/task \
  -H "Content-Type: application/json" \
  -d '{"name": "检修测试", "workstation": "12号台", "video_path": "/video/test.mp4"}')
TASK_ID=$(echo $TASK | jq '.data.id')

# 2. 开始考评
ASSESS=$(curl -s -X POST http://localhost:8000/api/v1/assessment \
  -H "Content-Type: application/json" \
  -d "{\"task_id\": $TASK_ID}")
ASSESS_ID=$(echo $ASSESS | jq '.data.id')

# 3. 推送 AI 事件（循环，由 ai-engine 驱动）
curl -X POST "http://localhost:8000/api/v1/ai_event/$ASSESS_ID" \
  -H "Content-Type: application/json" \
  -d '{"event_type": "safety", "frame_id": 120, "detections": [...]}'

# 4. 查询当前状态
curl "http://localhost:8000/api/v1/state/$ASSESS_ID"

# 5. 结束考评
curl -X POST "http://localhost:8000/api/v1/assessment/$ASSESS_ID/finish?final_state=S7:%20完成&total_frames=5400&fps=30.0"

# 6. 评分
curl -X POST "http://localhost:8000/api/v1/score/$ASSESS_ID/evaluate"
curl "http://localhost:8000/api/v1/score/$ASSESS_ID"

# 7. 生成并获取报告
REPORT=$(curl -s -X POST "http://localhost:8000/api/v1/report/$ASSESS_ID")
REPORT_ID=$(echo $REPORT | jq '.data.id')
curl "http://localhost:8000/api/v1/report/$REPORT_ID"
```
