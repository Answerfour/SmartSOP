# 转向架工序流程考核系统

> 纯原生 HTML / CSS / JavaScript 单页应用，无框架、无构建工具，即开即用。

---

## 一、文件结构

```
dcdweb/
├── index.html   — 主页面（登录页 → 开工页 → 主界面）
├── config.js    — 全局配置文件（所有业务参数集中管理）
├── app.js       — 核心交互逻辑（API 模块、状态机、WebRTC、评分）
├── styles.css   — 深色工业风 UI 样式（~1950 行）
├── server.js    — 简易 Node.js 静态文件服务器
└── README.md    — 本文件
```

**加载顺序**：`config.js` → `app.js`（config 必须在 app 之前）

---

## 二、四阶段页面流程

```
┌──────────┐     ┌──────────┐     ┌──────────────┐     ┌──────────────┐
│  登录页   │ ──→ │ 开工准备页 │ ──→ │  工序主界面   │ ──→ │ 评分/完成弹层 │
│ loginPage │     │ startPage │     │   appMain    │     │   overlay    │
└──────────┘     └──────────┘     └──────────────┘     └──────────────┘
```

### 阶段 1：登录页 `#loginPage`
- **双栏布局**：左侧品牌区（系统标题 + 三大特性 + 模式选择），右侧登录表单
- **工作模式选择**：考评模式（默认）/ 在线模式 — 按钮切换，登录后生效
- **安全机制**：
  - 连续 5 次密码错误 → 锁定 60 秒（`CONFIG.login.maxAttempts / lockoutSeconds`）
  - 会话超时 3600 秒自动退出（`CONFIG.login.sessionTimeout`）
- **测试账号提示**：点击芯片自动填入用户名/密码

### 阶段 2：开工准备页 `#startPage`
- 显示当前用户信息，提供"切换账号"按钮返回登录
- **型号选择**：从 `CONFIG.models`（或 API）加载型号卡片，选中后启用"开始检测"按钮

### 阶段 3：工序主界面 `#appMain`
- **顶栏**：系统标题 + 模式徽章（考评/在线）+ 当前型号 + 用户信息 + 系统状态 + 实时时钟
- **左侧视频区**：WebRTC 实时视频 + 本地摄像头画中画 + 控制栏（连接/画中画/截图/全屏/回退）
- **右侧工序面板**：当前工序卡片 + 工序流程列表
- **底部进度条**：百分比 + 进度条 + 各工序节点状态

### 阶段 4：评分/完成弹层
- **考评模式** → `showCompletionOverlay()`：用时统计表 + 评分输入表 + 实时总分 + 等级判定 + 合格线
- **在线模式** → `showOnlineCompleteOverlay()`：仅用时统计摘要 + 确认按钮

---

## 三、CONFIG 配置项说明

`config.js` 定义全局 `CONFIG` 对象，所有参数均从此处读取：

| 配置项 | 说明 | 关键字段 |
|--------|------|---------|
| `server` | API 服务器 | `baseUrl`（留空=纯本地模式）、`timeout`、`token` |
| `system` | 系统信息 | `title`、`station`（工位号）、`language` |
| `accounts` | 登录账号 | `username`、`password`、`displayName`、`role` |
| `login` | 登录策略 | `maxAttempts`(5)、`lockoutSeconds`(60)、`sessionTimeout`(3600) |
| `models` | 产品型号 | `id`、`name`、`desc` |
| `video` | WebRTC | `signalingUrl`、`iceServers`、`mediaConstraints`、`fallbackUrl` |
| `processes` | 工序列表 | `id`、`name`、`desc`、`estimatedTime`（分钟） |
| `scoring` | 评分表 | `title`、`totalScore`(100)、`passScore`(80)、`items`、`levels` |

### 当前工序定义（6 道，总计 15 分钟）

| 序号 | 工序名称 | 预计用时 |
|------|---------|---------|
| 1 | 拆解杠杆 | 5 分钟 |
| 2 | 拆解球头、清理胶水 | 2 分钟 |
| 3 | 检查高度调整阀棒 | 1 分钟 |
| 4 | 涂装配膏、组装球头密封套 | 2 分钟 |
| 5 | 组装套筒 | 2 分钟 |
| 6 | 组装杠杆 | 3 分钟 |

### 评分标准（依据 CRH3 部件检修规程）

| 评分项 | 满分 | 说明 |
|--------|------|------|
| 作业准备 | 10 分 | 劳保用品穿戴、工具材料清点 |
| 作业过程及质量要求 | 70 分 | 6 道工序按权重分配 |
| 作业时间 | 10 分 | 标准 15 分钟，超时每 18 秒扣 1 分 |
| 作业安全 | 10 分 | 工具磕碰扣 3 分、出血扣 5 分等 |

**等级判定**：≥90 优秀 / ≥80 合格 / <80 不合格（80 分为合格线）

---

## 四、双工作模式

在登录页左侧品牌区底部选择，登录后生效：

| 模式 | 变量值 | 行为差异 |
|------|--------|---------|
| **考评模式** | `appMode = "exam"` | 工序完成后弹出评分表，逐项打分，实时计算总分和等级，提交到 API |
| **在线模式** | `appMode = "online"` | 工序完成后仅弹出用时摘要，确认后提交完成记录到 API |

顶栏模式徽章颜色区分：考评=紫色 `#a78bfa`，在线=绿色 `#34d399`。

---

## 五、API 接口

当 `CONFIG.server.baseUrl` 非空时自动启用 API 模式，所有数据优先从 API 获取，失败则回退到本地 CONFIG。

### 请求封装 `API.request(endpoint, options)`
- 自动拼接 `baseUrl + endpoint`
- `AbortController` 超时控制（默认 10 秒）
- `Bearer Token` 认证（`CONFIG.server.token` 非空时自动附加）
- JSON Content-Type

### 接口清单

| 方法 | 端点 | 用途 | 调用时机 |
|------|------|------|---------|
| `POST` | `/auth/login` | 登录验证 | 提交登录表单 |
| `GET` | `/system` | 获取系统配置 | 应用启动 |
| `GET` | `/accounts` | 获取账号列表 | 应用启动 |
| `GET` | `/models` | 获取型号列表 | 进入开工页 |
| `GET` | `/processes` | 获取工序列表 | 进入主界面 |
| `GET` | `/scoring` | 获取评分配置 | 进入主界面 |
| `POST` | `/scoring/submit` | 提交评分结果 | 考评模式确认 |
| `POST` | `/task/complete` | 提交完成记录 | 在线模式确认 |

### 容错机制 `apiOrFallback(apiFn, fallback, loadingMsg)`
```
API 成功 → 使用 API 数据
API 失败 → console.warn 打印警告 → 自动回退到 CONFIG 本地值
```

---

## 六、WebRTC 视频模块

### 视频源优先级
```
远程 WebRTC 流（RTCPeerConnection ontrack）
    ↓ 不可用时
本地摄像头（getUserMedia）
    ↓ 不可用时
回退演示视频（CONFIG.video.fallbackUrl）
```

### 连接流程
1. 点击"本地摄像头" → `connectLocalCamera()` → `getUserMedia()` 获取本地流
2. 本地流同时显示为主画面和画中画
3. 若 `CONFIG.video.signalingUrl` 非空 → `connectSignaling()` 建立 WebSocket 信令
4. 信令连接成功 → `createPeerConnection()` 创建 `RTCPeerConnection`
5. 信令交换 offer/answer/ice-candidate → 远程流接入主画面

### 控制栏按钮
| 按钮 | 功能 |
|------|------|
| 本地摄像头 | 连接/断开本地摄像头 |
| 画中画切换 | 显示/隐藏本地摄像头小窗 |
| 截图 | 将当前主视频帧保存为 PNG 下载 |
| 全屏 | 视频容器进入浏览器全屏 |
| 演示回退 | 播放 fallbackUrl 视频 |

### 关键配置
```js
video: {
  signalingUrl: "",           // WebSocket 信令地址，留空=仅本地摄像头
  iceServers: [...],          // STUN/TURN 服务器
  mediaConstraints: {         // 摄像头约束
    video: { width: { ideal: 1920 }, height: { ideal: 1080 } }
  },
  fallbackUrl: "...",         // 回退视频 URL
}
```

---

## 七、核心架构关键点

### 1. CONFIG 驱动 + API 覆盖
- 所有可变参数集中在 `CONFIG` 对象
- 全局变量用 `let` 声明（`SYS_CFG`、`MODELS`、`PROCESSES`、`COMP_CFG`），运行时可被 API 数据覆盖
- 不可变的配置用 `const`（`SERVER_CFG`、`LOGIN_CFG`、`VIDEO_CFG`）

### 2. 事件监听器统一绑定
- 所有事件在 `bootstrap()` IIFE 中一次性绑定，避免重复绑定
- 工序列表使用**事件委托**（`$modelGrid.addEventListener`）

### 3. 页面切换动画
- 登录页 → 开工页：`fade-out` 动画 480ms → `display:none`
- 开工页 → 主界面：同上
- 返回登录：直接切换，无动画

### 4. 工序状态机
```
currentStep = 0  →  点击"完成"  →  stepTimes[0] = timerSeconds
                                  →  currentStep++
                                  →  重新渲染列表/进度/当前工序
                                  →  重置计时器
                                  →  当 currentStep >= PROCESSES.length → 触发弹层
```

### 5. 评分实时计算
- 每次 `input` 事件触发 `recalc()`
- 自动限制得分范围（0 ~ maxScore）
- 实时求和 → 匹配 `levels` 数组判定等级
- 等级标签颜色动态更新

### 6. 视频框尺寸固定
- `.video-container` 使用 `aspect-ratio: 16/9` + `max-height: 100%`
- `#videoRemote` 使用 `position: absolute; inset: 0` 填满容器
- 无论视频源如何切换，容器尺寸保持不变

---

## 八、部署与运行

### 方式一：Node.js 静态服务器（推荐）

```bash
# 确保已安装 Node.js
node server.js
# 浏览器访问 http://localhost:3000
```

### 方式二：直接打开

双击 `index.html` 即可在浏览器中打开（摄像头功能需要 HTTPS 或 localhost）。

### 方式三：任意 HTTP 服务器

```bash
# Python
python -m http.server 3000

# PHP
php -S localhost:3000

# npx
npx serve .
```

> **注意**：`getUserMedia`（摄像头）API 要求页面在安全上下文运行（HTTPS 或 `localhost`/`127.0.0.1`）。

---

## 九、测试账号

| 用户名 | 密码 | 角色 |
|--------|------|------|
| admin | admin123 | 管理员 |
| hra | 123456 | 操作员 |
| zyc | 123456 | 操作员 |
| lh | 123456 | 操作员 |

---

## 十、浏览器兼容性

- Chrome 90+、Edge 90+（推荐）
- Firefox 88+
- Safari 15+
- 需要支持：`getUserMedia`、`RTCPeerConnection`、`AbortController`、CSS `aspect-ratio`
