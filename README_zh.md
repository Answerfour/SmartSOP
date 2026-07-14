<div align="center">

<img src="https://capsule-render.vercel.app/api?type=waving&height=120&color=gradient&text=SmartSOP&fontSize=42&fontColor=ffffff&animation=scaleUp&fontAlignY=38&width=400&from=blue&to=purple" width="100%" />


[![License](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE) [![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/) [![FastAPI](https://img.shields.io/badge/FastAPI-0.100+-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/) [![PyTorch](https://img.shields.io/badge/PyTorch-2.0+-EE4C2C?logo=pytorch&logoColor=white)](https://pytorch.org/) [![WebRTC](https://img.shields.io/badge/WebRTC-Real--time-E04E4E?logo=webrtc&logoColor=white)](https://webrtc.org/)

### AI 智能作业规范校验与数字化考评平台

[English](README.md) | 中文

</div>

---

### ✨ 核心特性

- **🔬 多阶段状态机** — 可配置的 S0→S3 SOP 工作流，支持自动阶段流转与稳定性确认
- **👁️ 实时 AI 感知** — 基于 YOLO 的目标检测 + RTMPose 人体姿态估计，GPU 加速多线程流水线
- **📡 双通道架构** — WebRTC 超低延迟视频流 + WebSocket 实时事件/状态推送
- **📊 自动评分与报告** — 规则引擎驱动的合规评分，支持 JSON 报告生成与历史考评追溯
- **🛡️ 安全合规检查** — 阶段入口强制劳保检测，可配置最低防护装备阈值
- **⚙️ YAML 驱动规则** — 所有检测阈值、确认帧数、评分规则外部配置，零代码修改
- **🖥️ 实时可视化** — 浏览器端实时叠加检测框、跟踪 ID、姿态关键点与 ROI 区域

### 🏗️ 系统架构

```
┌─────────────────────────────────────────────────────────────┐
│                        前端（浏览器）                          │
│           实时视频 · 状态仪表盘 · 考评报告                      │
└────────────┬──────────────────────────────┬─────────────────┘
             │ WebRTC（视频）                 │ WebSocket（数据）
             ▼                              ▼
┌────────────────────────┐   ┌────────────────────────────────┐
│    WebRTC 媒体服务器     │   │     WebSocket 数据通道          │
│   aiortc · 超低延迟     │   │   事件 · 状态 · 评分            │
└────────────┬───────────┘   └──────────────┬─────────────────┘
             │                              │
             ▼                              ▼
┌─────────────────────────────────────────────────────────────┐
│                   Backend（FastAPI）                          │
│  ┌──────────┐ ┌────────────┐ ┌──────────┐ ┌─────────────┐  │
│  │ REST API │ │  状态机     │ │ 规则引擎  │ │  报告生成器  │  │
│  │ /api/v1  │ │ S0→S1→S2→S3│ │          │ │             │  │
│  └──────────┘ └────────────┘ └──────────┘ └─────────────┘  │
│  ┌──────────┐ ┌────────────┐ ┌──────────┐                  │
│  │ 事件总线  │ │  业务服务   │ │ 数据模型  │  SQLAlchemy +   │
│  │ EventBus │ │  Services  │ │  (ORM)   │  aiosqlite       │
│  └──────────┘ └────────────┘ └──────────┘                  │
└──────────────────────────┬──────────────────────────────────┘
                           │ AI 事件
                           ▼
┌─────────────────────────────────────────────────────────────┐
│                    AI 引擎（感知层）                           │
│  ┌──────────────────────────────────────────────────────┐   │
│  │   4 线程流水线：解码 → 检测 → 跟踪 → 姿态估计          │   │
│  │   YOLO12 · ByteTrack · RTMPose · GPU 加速            │   │
│  └──────────────────────────────────────────────────────┘   │
│  ┌────────────┐ ┌─────────────┐ ┌────────────────┐         │
│  │  劳保检测   │ │  SOP 检测   │ │  杆跟踪器       │         │
│  │  Detector  │ │  (杠杆)     │ │  (OKS + 姿态)   │         │
│  └────────────┘ └─────────────┘ └────────────────┘         │
└─────────────────────────────────────────────────────────────┘
```

### 🚀 快速开始

#### 环境要求

- Python 3.10+
- NVIDIA GPU + CUDA（推荐，用于实时推理）
- FFmpeg（视频处理）

#### 安装与启动

```bash
# 克隆仓库
git clone https://github.com/your-org/SmartSOP.git
cd SmartSOP

# 安装依赖（按需选择模块）
pip install -e ".[ai,backend,app]"

# 启动完整系统
./scripts/start.ps1          # PowerShell (Windows)
# 或
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

#### 运行配置

所有运行时参数通过 [`backend/config/rules.yaml`](backend/config/rules.yaml) 集中管理：

```yaml
sop:
  min_ppe_count: 2              # 劳保检查最低装备数量
  lever_close_thresh: 50.0      # 杆-杠杆靠近阈值（像素）
  lever_confirm_frames: 5       # 阶段确认连续帧数
  s1_timeout_seconds: 30        # 阶段超时时间

scoring:
  total_score: 100              # 考评总分
```

### 📦 技术栈

| 层级 | 技术 |
|------|------|
| **AI 感知** | YOLO12, RTMPose, ByteTrack, PyTorch, ONNX Runtime (GPU) |
| **后端框架** | FastAPI, Uvicorn, Pydantic v2 |
| **实时流媒体** | WebRTC (aiortc), WebSocket |
| **数据存储** | SQLAlchemy (async), aiosqlite |
| **视频处理** | OpenCV, FFmpeg (av) |
| **前端** | Vanilla JS, WebRTC API |

### 🧩 核心功能模块

SmartSOP 由六大松耦合核心模块组成，每个模块负责 SOP 合规流水线中的一项独立能力：

<table>
<thead>
<tr>
<th width="60">模块</th>
<th width="180">名称</th>
<th>说明</th>
</tr>
</thead>
<tbody>
<tr>
<td align="center">🧠</td>
<td><b>AI 感知引擎</b></td>
<td>
多线程 4 阶段流水线：<b>解码 → 检测 → 跟踪 → 姿态估计</b>。<br>
• 双 YOLO12 模型 — <code>yolo12s-safety.pt</code> 用于劳保检测，<code>yolo12s-sop.pt</code> 用于 SOP 目标检测（杆 / 杠杆 / 清洁剂）<br>
• <b>RTMPose</b> 17 关键点人体姿态估计，支持跳帧缓存复用<br>
• <b>ByteTrack</b> 单杆专用跟踪器，类别固定 ID 分配<br>
• 状态感知检测过滤 — 每个 SOP 阶段仅接收相关目标类别
</td>
</tr>
<tr>
<td align="center">⚙️</td>
<td><b>SOP 状态机</b></td>
<td>
严格 S0→S1→S2→S3 顺序执行，事件驱动状态流转。<br>
• <b>S0 劳保检查</b> — 劳保装备数量 ≥ 阈值，连续 N 帧确认后通过<br>
• <b>S1 拆卸杠杆</b> — 清洁剂出现 + 静止检测（欧氏距离阈值判定）<br>
• <b>S2 清洁球头</b> — 杆竖直方向确认（基于 bbox 宽高比分析）<br>
• <b>S3 检查整杆</b> — 终态，杆抬起检测后保持不再流转<br>
• 每次状态转换均需连续帧确认，抑制误触发<br>
• 状态转换时自动触发截图保存
</td>
</tr>
<tr>
<td align="center">📏</td>
<td><b>规则引擎</b></td>
<td>
YAML 驱动的评分与评估框架。<br>
• 所有检测阈值、确认帧数、评分规则启动时从 <code>rules.yaml</code> 加载<br>
• 步骤级评估，支持扣分明细追踪<br>
• 调整检测或评分参数无需修改代码<br>
• 可通过配置扩展至任意 SOP 工作流
</td>
</tr>
<tr>
<td align="center">📡</td>
<td><b>双通道通信</b></td>
<td>
通过两个独立通道实现实时数据交付。<br>
• <b>WebRTC</b> — 基于 <code>aiortc</code> 的超低延迟标注视频流，支持可配置 UDP 端口范围<br>
• <b>WebSocket</b> — 实时推送 AI 事件、状态机流转、评分更新与系统状态<br>
• <b>REST API</b>（<code>/api/v1/*</code>）— 任务生命周期管理、考评查询、报告获取<br>
• 基于会话的架构设计，每个连接独立状态隔离
</td>
</tr>
<tr>
<td align="center">📊</td>
<td><b>报告与评分系统</b></td>
<td>
自动化合规评估，结构化输出。<br>
• <b>报告生成器</b> — 收集状态转换数据，输出带时间戳的 JSON 报告，含各阶段详细信息<br>
• <b>评分服务</b> — 汇总各步骤评分，生成最终考评结果<br>
• 基于 SQLAlchemy + aiosqlite 持久化存储，支持历史考评追溯<br>
• 自动命名规则：<code>report_{video}_{timestamp}.json</code>
</td>
</tr>
<tr>
<td align="center">🖥️</td>
<td><b>实时可视化</b></td>
<td>
浏览器端实时监控仪表盘。<br>
• 标注视频叠加：检测框、跟踪 ID、姿态关键点、ROI 区域<br>
• 实时状态机状态展示，含阶段进度指示器<br>
• 安全合规状态面板，实时劳保检测反馈<br>
• 帧级感知结果渲染，与视频播放同步
</td>
</tr>
</tbody>
</table>

### 📐 SOP 工作流

SmartSOP 执行严格的 4 阶段 SOP 合规工作流：

| 阶段 | 名称 | 说明 |
|------|------|------|
| **S0** | 劳保检查 | 检测劳保装备，确保最低安全防护后方可进入作业 |
| **S1** | 拆卸杠杆 | 检测杆与杠杆靠近状态，支持超时备选触发 |
| **S2** | 清洁球头 | 通过姿态估计验证清洁剂静止 + 杆竖直状态 |
| **S3** | 检查整杆 | 检测杆抬起动作，最终考评阶段并生成评分 |

每个阶段均需**连续帧确认**，杜绝误触发，确保工业级可靠性。

### 📡 双通道通信

```
浏览器 ←── WebRTC ──── 视频帧（超低延迟）
浏览器 ←── WebSocket ── AI 事件、状态流转、评分
浏览器 ←── REST API ─── 系统控制、报告、历史记录
```

- **WebRTC 通道**：基于 aiortc 处理实时标注视频流
- **WebSocket 通道**：推送感知结果、状态机流转与评分事件
- **REST API**：任务管理、考评查询、报告生成

### 📂 项目结构

```
SmartSOP/
├── ai-engine/          # AI 感知流水线（检测、跟踪、姿态）
│   ├── detectors/      # 劳保、SOP、杆检测器
│   ├── pose/           # RTMPose 推理
│   └── tracking/       # ByteTrack + 类别固定跟踪
├── backend/            # FastAPI 服务层
│   ├── api/v1/         # REST API 端点
│   ├── state_machine/  # S0→S3 SOP 状态机
│   ├── rules/          # 可配置规则引擎
│   ├── events/         # 内部事件总线
│   ├── webrtc/         # WebRTC 信令与媒体
│   ├── websocket/      # WebSocket 广播器
│   ├── services/       # 业务逻辑层
│   ├── models/         # SQLAlchemy ORM 模型
│   └── schemas/        # Pydantic 请求/响应 Schema
├── app/                # 独立 AI 引擎入口
├── frontend_prod/      # 生产前端包
├── models/             # 预训练模型权重
├── storage/            # 报告、快照、视频归档
├── datasets/           # 训练数据与标注
└── scripts/            # 启动与训练脚本
```

### 📄 API 文档

后端启动后，可访问交互式 API 文档：

- **Swagger UI**: `http://localhost:8000/docs`
- **ReDoc**: `http://localhost:8000/redoc`

详见 [API.md](docs/API.md)。



### 📜 开源协议

本项目基于 Apache License 2.0 开源协议，详见 [LICENSE](LICENSE) 文件。

---

<div align="center">

**⭐ 如果这个项目对你有帮助，请给一个 Star！**

</div>
