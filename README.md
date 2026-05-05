# Seedance 多供应商视频生成工作流

一个基于 Vue 3、Vite 和 FastAPI 的 AIGC 视频生成工作台，用统一的前端体验接入多家 Seedance 2.0 视频生成供应商。项目提供提示词输入、参考图/参考视频上传、模型和时长选择、任务结果列表、历史记录和供应商配置后台。

## 功能特性

- 视频生成表单：提示词、供应商、模型、时长、比例、分辨率等参数。
- 参考素材上传：支持参考图和参考视频，本地文件可通过公网 refs 地址提供给供应商读取。
- 请求预览：提交前查看即将发送给供应商的 URL、headers 和 body。
- 任务结果：展示任务状态、进度、视频预览、视频下载和尾帧下载。
- 历史记录：保留任务请求、响应、状态和下载状态，过期文件会标记为不可下载。
- 供应商配置：支持新增、编辑、删除、测试连通和 API Key 遮罩。
- 可扩展接入：供应商配置支持自定义 driver type，同一 driver 可以保存多套供应商配置。

## 技术栈

- Frontend：Vue 3 + Vite
- Backend：FastAPI
- Storage：SQLite + 本地文件目录
- HTTP Client：浏览器 `fetch`、后端标准库 HTTP 调用
- Tunnel：Cloudflare Quick Tunnel，用于临时公开本地参考素材

## 目录结构

```text
backend/      FastAPI 后端、SQLite 初始化、供应商 driver
frontend/     Vue 3 + Vite 前端
scripts/      开发启动、停止、refs tunnel 脚本
storage/      SQLite 数据库和上传的参考素材
Fig/          项目截图
```

## 环境准备

激活 conda 环境：

```powershell
conda activate seedance-workflow
```

安装后端依赖：

```powershell
conda run -n seedance-workflow python -m pip install -r requirements.txt
```

安装前端依赖：

```powershell
cd frontend
conda run -n seedance-workflow npm install
cd ..
```

创建环境变量文件：

```powershell
Copy-Item .env.example .env
```

`.env` 示例：

```text
VOLCENGINE_API_KEY=your_volcengine_key
YOBOX_API_KEY=your_yobox_key
BYTEFOR_API_KEY=your_bytefor_key
```

API Key 也可以在供应商配置页保存。前端读取配置时只显示遮罩值，不返回明文 Key。

## 启动项目

推荐使用脚本启动完整开发环境：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\start_dev.ps1 -Restart
```

启动后访问：

```text
http://127.0.0.1:5173
```

脚本会启动：

- FastAPI 后端：`http://127.0.0.1:8000`
- Vite 前端：`http://127.0.0.1:5173`
- refs 文件服务：`http://127.0.0.1:8010`
- Cloudflare Quick Tunnel：自动生成 `https://*.trycloudflare.com`

停止服务：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\stop_dev.ps1
```

不需要公网参考素材时，可以跳过 tunnel：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\start_dev.ps1 -Restart -NoTunnel
```

## 使用流程

1. 打开生成页，选择供应商和模型。
2. 输入视频提示词。
3. 调整时长、比例、分辨率等参数。
4. 可选上传参考图或参考视频。
5. 点击“预览请求”检查供应商请求体。
6. 点击“生成视频”提交任务。
7. 在结果列表中查看任务状态和视频结果。
8. 生成成功后下载视频或尾帧。
9. 在历史页查看全部任务记录。
10. 在供应商页维护 API Key、Base URL、模型列表和 extra JSON。

## 本地参考素材

上传的参考文件会保存到：

```text
storage/refs/
```

部分供应商需要通过公网 URL 拉取参考图或参考视频。启动脚本会自动创建 Cloudflare Quick Tunnel，并把本次公网地址写入供应商配置的 `extra.public_base_url`。

供应商读取到的素材地址格式类似：

```text
https://xxxx.trycloudflare.com/refs/example.mp4
```

注意：

- Quick Tunnel 地址每次启动可能变化。
- 提交带本地参考素材的任务时，需要保持 tunnel 运行。
- tunnel 只暴露 `/refs/` 文件服务，不应指向主后端 API。

## 供应商配置

供应商配置包含：

- 名称
- 接入驱动 type
- Base URL
- API Key
- 模型列表
- extra JSON
- 启用状态

`接入驱动` 字段既可以选择内置模板，也可以输入新的自定义 type。新增未知 type 时配置可以保存；如果后端还没有对应 driver，生成任务时会返回“driver 未实现”。

常用 `extra JSON`：

```json
{
  "public_base_url": "https://your-public-domain.example"
}
```

bytefor 使用原生接口时可配置：

```json
{
  "api_style": "native"
}
```

## 界面预览

### 生成页

![生成页](Fig/生成界面.png)

### 火山参数示例

![火山示例](Fig/火山供应商演示.png)

### yobox 参数示例

![yobox 示例](Fig/yobox演示.png)

### 历史记录

![历史记录](Fig/历史界面.png)

### 供应商配置

![供应商配置](Fig/供应商界面.png)

## API 简表

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | `/api/health` | 后端心跳 |
| GET / POST | `/api/providers` | 列出 / 新增供应商 |
| PUT / DELETE | `/api/providers/{id}` | 编辑 / 删除供应商 |
| POST | `/api/providers/{id}/test` | 测试连通 |
| POST | `/api/files` | 上传参考素材 |
| POST | `/api/generate/preview` | 预览供应商请求 |
| POST | `/api/generate` | 创建生成任务 |
| GET | `/api/tasks` | 查询任务列表 |
| GET | `/api/tasks/{id}` | 查询任务详情 |
| GET | `/api/tasks/{id}/download` | 下载视频 |
| GET | `/api/tasks/{id}/last-frame/download` | 下载尾帧 |

统一任务状态：

```text
pending / running / succeeded / failed / canceled / expired
```

## 构建

前端生产构建：

```powershell
cd frontend
conda run -n seedance-workflow npm run build
cd ..
```

构建产物位于：

```text
frontend/dist/
```
