<div align="center">

<img src="https://capsule-render.vercel.app/api?type=waving&height=120&color=gradient&text=SmartSOP&fontSize=42&fontColor=ffffff&animation=scaleUp&fontAlignY=38&width=400&from=blue&to=purple" width="100%" />

[![License](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE) [![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/) [![FastAPI](https://img.shields.io/badge/FastAPI-0.100+-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/) [![PyTorch](https://img.shields.io/badge/PyTorch-2.0+-EE4C2C?logo=pytorch&logoColor=white)](https://pytorch.org/) [![WebRTC](https://img.shields.io/badge/WebRTC-Real--time-E04E4E?logo=webrtc&logoColor=white)](https://webrtc.org/)

English | [中文](README_zh.md)

</div>

---

### ✨ Key Features

- **🔬 Multi-Stage State Machine** — Configurable S0→S3 SOP workflow enforcement with automatic stage transitions and stability confirmation
- **👁️ Real-Time AI Perception** — YOLO-based object detection + RTMPose human pose estimation running on GPU-accelerated multi-threaded pipeline
- **📡 Dual-Channel Architecture** — WebRTC for ultra-low-latency video streaming + WebSocket for real-time event/state push
- **📊 Automated Scoring & Reporting** — Rule-engine-driven compliance scoring with JSON report generation and historical assessment tracking
- **🛡️ Safety Compliance** — PPE detection at stage entry with configurable minimum equipment thresholds
- **⚙️ YAML-Driven Rules** — All detection thresholds, confirmation frames, and scoring rules externally configurable — zero code changes
- **🖥️ Live Visualization** — Browser-based real-time overlay of detection boxes, tracking IDs, pose keypoints, and ROI regions

### 🏗️ Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                      Frontend (Browser)                      │
│         Real-time Video · State Dashboard · Reports          │
└────────────┬──────────────────────────────┬─────────────────┘
             │ WebRTC (Video)               │ WebSocket (Data)
             ▼                              ▼
┌────────────────────────┐   ┌────────────────────────────────┐
│   WebRTC Media Server  │   │     WebSocket Data Channel     │
│   aiortc · Low-Latency │   │  Events · States · Scores      │
└────────────┬───────────┘   └──────────────┬─────────────────┘
             │                              │
             ▼                              ▼
┌─────────────────────────────────────────────────────────────┐
│                   Backend (FastAPI)                           │
│  ┌──────────┐ ┌────────────┐ ┌──────────┐ ┌─────────────┐  │
│  │ REST API │ │State Machine│ │  Rules   │ │   Reports   │  │
│  │ /api/v1  │ │ S0→S1→S2→S3│ │  Engine  │ │  Generator  │  │
│  └──────────┘ └────────────┘ └──────────┘ └─────────────┘  │
│  ┌──────────┐ ┌────────────┐ ┌──────────┐                  │
│  │  Events  │ │  Services  │ │  Models  │  SQLAlchemy +     │
│  │ EventBus │ │  (Business)│ │  (ORM)   │  aiosqlite        │
│  └──────────┘ └────────────┘ └──────────┘                  │
└──────────────────────────┬──────────────────────────────────┘
                           │ AI Events
                           ▼
┌─────────────────────────────────────────────────────────────┐
│                   AI Engine (Perception)                      │
│  ┌──────────────────────────────────────────────────────┐   │
│  │  4-Thread Pipeline: Decode → Detect → Track → Pose   │   │
│  │  YOLO12 · ByteTrack · RTMPose · GPU Accelerated      │   │
│  └──────────────────────────────────────────────────────┘   │
│  ┌────────────┐ ┌─────────────┐ ┌────────────────┐         │
│  │   Safety   │ │  SOP Detect │ │  Rod Tracker   │         │
│  │  Detector  │ │   (Lever)   │ │  (OKS + Pose)  │         │
│  └────────────┘ └─────────────┘ └────────────────┘         │
└─────────────────────────────────────────────────────────────┘
```

### 🚀 Quick Start

#### Prerequisites

- Python 3.10+
- NVIDIA GPU with CUDA support (recommended for real-time inference)
- FFmpeg (for video processing)

#### Installation

```bash
# Clone the repository
git clone https://github.com/your-org/SmartSOP.git
cd SmartSOP

# Install dependencies (select modules as needed)
pip install -e ".[ai,backend,app]"

# Start the full system
./scripts/start.ps1          # PowerShell (Windows)
# or
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

#### Configuration

All runtime parameters are managed via [`backend/config/rules.yaml`](backend/config/rules.yaml):

```yaml
sop:
  min_ppe_count: 2              # Minimum PPE items for safety check
  lever_close_thresh: 50.0      # Rod-lever proximity threshold (px)
  lever_confirm_frames: 5       # Consecutive frames for stage confirmation
  s1_timeout_seconds: 30        # Stage timeout

scoring:
  total_score: 100              # Total assessment score
```

### 📦 Tech Stack

| Layer | Technology |
|-------|-----------|
| **AI Perception** | YOLO12, RTMPose, ByteTrack, PyTorch, ONNX Runtime (GPU) |
| **Backend Framework** | FastAPI, Uvicorn, Pydantic v2 |
| **Real-Time Streaming** | WebRTC (aiortc), WebSocket |
| **Database** | SQLAlchemy (async), aiosqlite |
| **Video Processing** | OpenCV, FFmpeg (av) |
| **Frontend** | Vanilla JS, WebRTC API |

### 🧩 Core Modules

SmartSOP is composed of six loosely coupled core modules, each responsible for a distinct capability in the SOP compliance pipeline:

<table>
<thead>
<tr>
<th width="60">Module</th>
<th width="180">Name</th>
<th>Description</th>
</tr>
</thead>
<tbody>
<tr>
<td align="center">🧠</td>
<td><b>AI Perception Engine</b></td>
<td>
Multi-threaded 4-stage pipeline: <b>Decode → Detect → Track → Pose</b>.<br>
• Dual YOLO12 models — <code>yolo12s-safety.pt</code> for PPE detection, <code>yolo12s-sop.pt</code> for SOP object detection (rod / lever / detergent)<br>
• <b>RTMPose</b> for 17-keypoint human pose estimation with frame-skip caching<br>
• <b>ByteTrack</b> single-rod tracker with class-fixed ID assignment<br>
• State-aware detection filtering — each SOP stage only receives relevant object classes
</td>
</tr>
<tr>
<td align="center">⚙️</td>
<td><b>SOP State Machine</b></td>
<td>
Strict S0→S1→S2→S3 sequential enforcement with event-driven transitions.<br>
• <b>S0 Safety Check</b> — PPE count ≥ threshold for N consecutive frames<br>
• <b>S1 Lever Disassembly</b> — detergent appearance + stillness detection (Euclidean distance threshold)<br>
• <b>S2 Ball Head Cleaning</b> — rod verticality confirmation via bbox aspect ratio analysis<br>
• <b>S3 Rod Inspection</b> — terminal state with rod-lift detection<br>
• Consecutive frame confirmation on every transition to suppress false positives<br>
• Automatic snapshot capture on each state transition
</td>
</tr>
<tr>
<td align="center">📏</td>
<td><b>Rules Engine</b></td>
<td>
YAML-driven scoring and evaluation framework.<br>
• All thresholds, confirmation frame counts, and scoring rules loaded from <code>rules.yaml</code> at startup<br>
• Step-level evaluation with deduction tracking<br>
• Zero code changes required when tuning detection or scoring parameters<br>
• Extensible to arbitrary SOP workflows via configuration
</td>
</tr>
<tr>
<td align="center">📡</td>
<td><b>Dual-Channel Communication</b></td>
<td>
Real-time data delivery via two independent channels.<br>
• <b>WebRTC</b> — ultra-low-latency annotated video streaming powered by <code>aiortc</code>, with configurable UDP port range<br>
• <b>WebSocket</b> — real-time push of AI events, state machine transitions, scoring updates, and system status<br>
• <b>REST API</b> (<code>/api/v1/*</code>) — task lifecycle management, assessment queries, report retrieval<br>
• Session-based architecture with isolated state per connection
</td>
</tr>
<tr>
<td align="center">📊</td>
<td><b>Report & Scoring System</b></td>
<td>
Automated compliance assessment with structured output.<br>
• <b>Report Generator</b> — collects state transition data, outputs timestamped JSON reports with per-stage details<br>
• <b>Score Service</b> — aggregates step-level scores into final assessment results<br>
• Persistent storage via SQLAlchemy + aiosqlite for historical assessment tracking<br>
• Auto-naming: <code>report_{video}_{timestamp}.json</code>
</td>
</tr>
<tr>
<td align="center">🖥️</td>
<td><b>Live Visualization</b></td>
<td>
Browser-based real-time monitoring dashboard.<br>
• Annotated video overlay: detection bounding boxes, tracking IDs, pose keypoints, ROI regions<br>
• Real-time state machine status display with stage progression indicator<br>
• Safety compliance status panel with live PPE detection feedback<br>
• Frame-level perception result rendering synchronized with video playback
</td>
</tr>
</tbody>
</table>

### 📐 SOP Workflow

SmartSOP enforces a strict 4-stage SOP compliance workflow:

| Stage | Name | Description |
|-------|------|-------------|
| **S0** | Safety Check | PPE detection — ensures minimum safety equipment before proceeding |
| **S1** | Lever Disassembly | Rod-lever proximity detection with timeout fallback trigger |
| **S2** | Ball Head Cleaning | Detergent stillness + rod verticality verification via pose estimation |
| **S3** | Full Rod Inspection | Rod lift detection — final assessment stage with scoring |

Each stage requires **consecutive frame confirmation** to prevent false triggers, ensuring industrial-grade reliability.

### 📡 Dual-Channel Communication

```
Browser ←── WebRTC ──── Video frames (ultra-low latency)
Browser ←── WebSocket ── AI events, state transitions, scores
Browser ←── REST API ─── System control, reports, history
```

- **WebRTC Channel**: Handles real-time annotated video streaming via aiortc
- **WebSocket Channel**: Pushes perception results, state machine transitions, and scoring events
- **REST API**: Task management, assessment queries, report generation

### 📂 Project Structure

```
SmartSOP/
├── ai-engine/          # AI perception pipeline (detection, tracking, pose)
│   ├── detectors/      # Safety, SOP, and rod detectors
│   ├── pose/           # RTMPose inference
│   └── tracking/       # ByteTrack + class-fixed tracking
├── backend/            # FastAPI service layer
│   ├── api/v1/         # REST API endpoints
│   ├── state_machine/  # S0→S3 SOP state machine
│   ├── rules/          # Configurable rule engine
│   ├── events/         # Internal event bus
│   ├── webrtc/         # WebRTC signaling & media
│   ├── websocket/      # WebSocket broadcaster
│   ├── services/       # Business logic layer
│   ├── models/         # SQLAlchemy ORM models
│   └── schemas/        # Pydantic request/response schemas
├── app/                # Standalone AI engine entry point
├── frontend_prod/      # Production frontend bundle
├── models/             # Pre-trained model weights
├── storage/            # Reports, snapshots, video archives
├── datasets/           # Training data & labels
└── scripts/            # Startup & training scripts
```

### 📄 API Documentation

Once the backend is running, interactive API docs are available at:

- **Swagger UI**: `http://localhost:8000/docs`
- **ReDoc**: `http://localhost:8000/redoc`

See [API.md](docs/API.md) for detailed endpoint documentation.



### 📜 License

This project is licensed under the Apache License 2.0 — see the [LICENSE](LICENSE) file for details.

---

<div align="center">

**⭐ If this project helps you, please give it a star!**

</div>
