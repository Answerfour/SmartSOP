# 转向架工序流程考核系统 — 前端

> Vue 3 + Vite + Pinia 组件化单页应用（Composition API），深色工业风 UI。

---

## 一、技术栈

| 技术 | 版本 | 用途 |
|------|------|------|
| Vue 3 | ^3.5 | UI 框架（`<script setup>` Composition API） |
| Vite | ^6 | 开发服务器 / 构建工具 |
| Pinia | ^2 | 状态管理（认证 / 引擎 / SOP 工序） |

---

## 二、目录结构

```
frontend/
├── index.html              — Vite 入口
├── package.json
├── vite.config.js          — 端口 3000、@ → src 别名
├── server.js               — 生产静态服务器（服务 dist/，SPA 回退）
└── src/
    ├── main.js             — 应用入口（挂载 Pinia）
    ├── App.vue             — 根组件（登录页 ↔ 主界面切换）
    ├── config.js           — 全局配置 CONFIG（所有业务参数集中管理）
    ├── api/
    │   └── index.js        — 后端 /api/v1 请求封装（超时 / Token / 错误处理）
    ├── stores/
    │   ├── auth.js         — 认证：登录验证、锁定策略、会话超时
    │   ├── engine.js       — 引擎：启动/停止/3秒轮询，协调 WS 与 WebRTC
    │   └── sop.js          — SOP：状态机解析、工序同步、计时、评分
    ├── composables/
    │   ├── useWebRTC.js    — WebRTC 视频流（REST 信令，recvonly 接收）
    │   ├── useWebSocket.js — 状态推送（5 秒自动重连）
    │   └── useClock.js     — 实时时钟
    ├── utils/
    │   └── format.js       — 时间格式化
    ├── views/
    │   ├── LoginPage.vue   — 登录页
    │   └── DashboardView.vue — 主界面
    ├── components/
    │   ├── AppHeader.vue           — 顶栏（标题/状态/时钟/用户）
    │   ├── VideoPanel.vue          — 视频面板（截图/全屏）
    │   ├── SopStatePanel.vue       — SOP 状态徽章（视频左下角叠加）
    │   ├── EngineControlPanel.vue  — 引擎控制面板
    │   ├── ProcessListPanel.vue    — 工序流程列表
    │   ├── ProgressFooter.vue      — 底部总进度条
    │   ├── ScoreModal.vue          — 评分弹层
    │   └── LoadingOverlay.vue      — 全局加载遮罩
    └── assets/
        └── main.css        — 全局样式（深色主题 CSS 变量）
```

---

## 三、页面流程

```
登录页 LoginPage ──登录成功──→ 主界面 DashboardView
                                   │ 任务完成(task_complete)
                                   ↓
                              评分弹层 ScoreModal
```

- **登录认证**：本地账号表（`CONFIG.accounts`），连续 5 次错误锁定 60 秒，会话 3600 秒超时（sessionStorage 持久化）
- **主界面**：左侧视频 + 右侧（引擎控制 / 工序列表）+ 底部进度条
- **退出登录**：自动断开 WebSocket / WebRTC、停止轮询并重置工序状态

---

## 四、与后端的交互

### REST API（`CONFIG.server.baseUrl` = `http://localhost:8000/api/v1`）

| 方法 | 端点 | 用途 |
|------|------|------|
| `GET` | `/session` | 获取后端会话 ID |
| `POST` | `/engine/start` | 启动引擎（`{ loop, realtime }`） |
| `POST` | `/engine/stop` | 停止引擎 |
| `GET` | `/engine/status` | 引擎状态轮询（3 秒） |

### WebRTC 信令（`CONFIG.video.signalingUrl` = `http://localhost:8000`）

| 端点 | 用途 |
|------|------|
| `POST /webrtc/offer` | 发送 offer，换取 answer |
| `POST /webrtc/ice-candidate` | 交换 ICE candidate |
| `POST /webrtc/close/{session_id}` | 停止时通知后端关闭连接 |

连接策略：`recvonly` transceiver 接收后端视频流；`ontrack` 未触发时从 receiver 手动提取 track（500ms 间隔检查，最多 10 秒）；引擎启动后延迟 2 秒自动连接；轮询发现引擎运行中且未连接时自动重连。

### WebSocket 状态推送（`ws://localhost:8000/ws/{session_id}`）

| 消息类型 | 处理 |
|----------|------|
| `connected` | 标记连接成功 |
| `state_change` | 更新 SOP 状态徽章，同步工序进度 |
| `ai_result` | 更新 AI 提示（安全检测 🛡️ / SOP 检测 📍） |
| `score_update` | 记录实时评分 ⭐ |
| `task_complete` | 全部工序标记完成，弹出评分弹层 |

断开后 5 秒自动重连。

---

## 五、SOP 状态机同步

后端广播中文枚举值（`"S\d+: 描述"` 格式），前端按中文字符串精确匹配映射到工序索引：

| 后端状态 | 工序 |
|----------|------|
| `S0: 劳保检查` | 0（触发新一轮重置） |
| `S1: 拆卸杠杆` | 1 |
| `S2: 清洁球头` | 2 |
| `S3: 检查整杆` | 3 |
| `S4: 装配球头` | 4 |
| `S5: 装配套筒` | 5 |
| `S6: 组装杠杆` | 6 |
| `S7: 完成` | 7（全部完成） |

> ⚠️ 禁止使用枚举常量名（如 `S0_SAFETY_CHECK`）硬编码，必须匹配中文 `.value`。

---

## 六、CONFIG 配置项说明

`src/config.js` 定义全局 `CONFIG` 对象：

| 配置项 | 说明 | 关键字段 |
|--------|------|---------|
| `server` | API 服务器 | `baseUrl`（留空=禁用 API）、`timeout`、`token` |
| `system` | 系统信息 | `title`、`station`（工位号）、`language` |
| `accounts` | 登录账号 | `username`、`password`、`displayName`、`role` |
| `login` | 登录策略 | `maxAttempts`(5)、`lockoutSeconds`(60)、`sessionTimeout`(3600)、`showHint` |
| `models` | 产品型号 | `id`、`name`、`desc` |
| `video` | 视频连接 | `signalingUrl`、`wsUrl`、`iceServers`、`mediaConstraints`、`fallbackUrl` |
| `processes` | 工序列表 | `id`、`name`、`desc`、`estimatedTime`（分钟） |
| `scoring` | 评分表 | `title`、`totalScore`(100)、`passScore`(80)、`items`、`levels` |

---

## 七、开发与部署

### 开发模式

```bash
npm install
npm run dev        # http://localhost:3000（热更新）
```

### 生产部署

```bash
npm run build      # 输出到 dist/
npm run serve      # node server.js 服务 dist/（端口 3000，SPA 回退）
```

> 后端默认运行在 `http://localhost:8000`，请先启动后端再使用引擎控制功能。

---

## 八、测试账号

| 用户名 | 密码 | 角色 |
|--------|------|------|
| admin | admin123 | 管理员 |

---

## 九、浏览器兼容性

- Chrome 90+、Edge 90+（推荐）
- Firefox 88+、Safari 15+
- 需要支持：`RTCPeerConnection`、`WebSocket`、`AbortController`、CSS `aspect-ratio`
