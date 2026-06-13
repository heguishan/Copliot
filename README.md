# Copliot

## Deployment Templates

This repository includes optional deployment templates:

- `Dockerfile` builds the Flask service image and starts it with Gunicorn.
- `docker-compose.example.yml` provides a local example with app, MongoDB, and Milvus services.
- `gunicorn.conf.py` keeps process, thread, timeout, and logging knobs environment-driven.

Required runtime environment variables:

- `model_api_key` or `API_key` or `DASHSCOPE_API_KEY`
- `model_base_url`
- `sim_api_key`
- `SECRET_KEY` for production
- `mongo_host`, `mongo_db`, `mongo_port`
- `milvus_uri`, `milvus_db_name`

Optional hardening and reliability variables:

- `tool_allowed_domains`
- `tool_request_timeout`
- `tool_max_response_bytes`
- `task_timeout_seconds`
- `GUNICORN_WORKERS`, `GUNICORN_THREADS`, `GUNICORN_TIMEOUT`

For production, run behind a reverse proxy/load balancer and follow Gunicorn's deployment model: https://docs.gunicorn.org/en/stable/deploy.html

The app exposes `/health` for dependency checks and `/metrics` for basic Prometheus-style process counters.

Copliot 是一个基于 Flask 的智能 API 规划与工具管理系统。项目把大语言模型、工具/API 元数据管理、MongoDB、Milvus 向量检索和任务状态管理组合在一起，用于把用户的自然语言需求转换为可执行的 API 调用规划。

项目同时提供一个简单前端页面，启动后访问 `http://localhost:5001/` 即可登录、查看工具、上传工具 JSON、提交问答或 API 规划任务。

## 主要功能

- 用户注册与登录：使用 MongoDB 保存用户信息，登录后返回 JWT token。
- 工具管理：支持新增、上传、查询和删除工具/API 定义。
- 工具导入：可上传 OpenAPI JSON 文件，系统解析接口路径、方法、参数、描述等信息。
- 向量检索：工具导入后会生成文本向量并写入 Milvus，用于根据用户需求召回相关工具。
- 重排序：使用通义千问 `gte-rerank-v2` 对候选工具进行重排序。
- API 规划：根据用户自然语言需求，选择工具、提取参数、补全参数并生成调用链。
- 任务管理：API 规划异步执行，前端可通过任务 ID 查询任务状态和结果。
- 普通问答：当 `isCopilot=false` 时，可直接调用大模型进行普通对话。
- 简单前端：提供登录、工具列表、上传 JSON、提交任务、查询任务状态等基础操作。

## 技术栈

- 后端：Flask
- 接口文档：Flasgger / Swagger
- 数据库：MongoDB
- 向量数据库：Milvus
- 大模型接口：OpenAI-compatible API
- 嵌入模型：`text-embedding-v3`
- 重排序模型：`gte-rerank-v2`
- 认证：JWT
- 前端：原生 HTML / CSS / JavaScript

## 数据库存储说明

### MongoDB

MongoDB 存储结构化业务数据，默认数据库名为 `tools`。

主要集合：

| 集合 | 对应实体 | 存储内容 |
| --- | --- | --- |
| `user` | `entity/user_entity.py` 中的 `User` | 用户 ID、用户名、加密后的密码、用户权限列表 |
| `tool` | `entity/tool_entity.py` 中的 `Tool` | 工具 ID、接口名称、接口描述、API 地址、路径、HTTP 方法、参数列表等 |
| `task` | `entity/task_entity.py` 中的 `Task` | 异步任务 ID、任务状态、规划节点、边、是否成功、系统输出 |
| `counters` | 计数器 | 用户 ID、工具 ID 的自增计数 |

MongoDB 适合保存完整、可查询、可展示的业务对象。例如前端点击“刷新工具”时，读取的是 MongoDB 中的 `tool` 集合。

### Milvus

Milvus 存储工具的向量表示，默认数据库名为 `tool_db`，集合名为 `tools`。

`tools` 集合字段：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `tool_id` | `INT64` | 工具 ID，与 MongoDB 中的 `tool.tool_id` 对应 |
| `embedding` | `FLOAT_VECTOR(1024)` | 工具摘要文本的向量 |
| `operation_summary` | `VARCHAR` | 工具摘要，通常由 `operationId`、工具名、描述拼接而成 |

Milvus 只保存检索所需的向量和摘要信息，不保存完整工具详情。系统先在 Milvus 中根据用户问题召回相关 `tool_id`，再回到 MongoDB 查询完整工具信息。

## MongoDB 和 Milvus 同步机制

工具数据由 `ToolManager` 统一管理，避免业务代码分别操作 MongoDB 和 Milvus 导致不一致。

写入策略：

1. 先写 MongoDB，保存完整 `Tool` 文档并生成 `tool_id`。
2. 再写 Milvus，把同一批工具的 `tool_id`、摘要和向量写入 `tools` 集合。
3. 如果 Milvus 写入失败，会回滚刚刚写入 MongoDB 的工具文档，并清空本地缓存。

删除策略：

1. 先从 MongoDB 删除 Tool 文档。
2. 再从 Milvus 删除对应的向量索引。
3. 如果 Milvus 删除失败，会以 MongoDB 为准重建 Milvus 索引，保证最终一致。

一致性检查：

- 系统启动时会调用 `check_consistency(rebuild=True)`，对比 MongoDB 中的工具 ID 和 Milvus 中的工具 ID。
- 前端提供“同步检查”和“重建索引”按钮。
- 后端接口 `/sync_tools_index` 可手动检查一致性；传入 `{"rebuild": true}` 时会以 MongoDB 为准重建 Milvus。
- 每次同步检查都会清除工具缓存，强制后续请求重新从 MongoDB/Milvus 获取最新数据。

并发处理：

- 工具写入、删除、重建索引使用 `threading.RLock` 做进程内互斥，避免同一 Flask 进程内多个用户同时上传或删除工具造成交叉写入。
- 工具查询缓存使用独立锁保护。
- 当前项目是轻量 Flask 服务，默认线程池和本地会话缓存已经能覆盖单进程多用户体验场景。

是否需要 Redis：

- 当前阶段不强制引入 Redis。原因是工具元数据落在 MongoDB，向量落在 Milvus，本地缓存只是性能优化，丢失后可重建。
- 如果部署为多进程 Gunicorn、多台机器、多实例容器，或者需要跨进程共享登录态、任务状态、分布式锁、后台任务队列，则建议引入 Redis。
- 引入 Redis 后可用于：JWT/session 黑名单、任务状态缓存、上传/重建索引的分布式锁、异步任务队列。

## 核心流程

1. 用户上传 OpenAPI JSON。
2. `ToolManager` 解析接口定义，生成工具对象。
3. 工具详情写入 MongoDB 的 `tool` 集合。
4. 工具摘要调用 `text-embedding-v3` 生成向量。
5. 向量写入 Milvus 的 `tools` 集合。
6. 用户提交自然语言需求。
7. 系统在 Milvus 中召回相关工具 ID。
8. 系统从 MongoDB 中读取完整工具信息。
9. 使用 `gte-rerank-v2` 对候选工具重排序。
10. 大模型生成 API 调用规划、参数提取和最终结果。
11. 任务结果写入 MongoDB 的 `task` 集合，前端轮询查询。

## 目录结构

```text
.
├── app.py                         # Flask 入口，定义页面路由和 REST API
├── requirements.txt               # Python 依赖
├── .env.example                   # 环境变量示例
├── static/                        # 简单前端页面
│   ├── index.html
│   ├── styles.css
│   └── app.js
├── api_data/
│   └── dataset_apis_aliyun.json   # 示例 OpenAPI 数据集
├── apis/
│   ├── api_planning_hub.py        # API 规划主逻辑
│   └── api_selection_hub.py       # 工具/API 选择逻辑
├── customize_milvus_wrapper/
│   └── customize_milvus.py        # Milvus 封装
├── entity/
│   ├── tool_entity.py             # 工具实体
│   ├── task_entity.py             # 任务实体
│   └── user_entity.py             # 用户实体
├── models/
│   ├── llm.py                     # 大模型调用封装
│   ├── remote_embedding_model.py  # 远程嵌入模型
│   └── qwen_reranker_model.py     # 通义千问重排序模型
├── param_extraction/
│   └── param_extraction_hub.py    # 参数提取
├── prompt/                        # 提示词模板
├── tasks/
│   ├── generate_task_hub.py       # 任务生成
│   └── task_manager.py            # 任务创建、更新、查询
├── tools/
│   ├── tool_manager.py            # 工具增删改查、上传、检索
│   ├── tool_use_hub.py            # 工具调用
│   └── tool_summary_hub.py        # 工具调用结果摘要
├── use_manager/
│   └── user_manager.py            # 用户注册、登录、登出
└── utils/
    ├── config.py                  # 配置读取
    ├── const.py                   # 常量
    ├── function_util.py           # 工具函数
    └── logger_config.py           # 日志
```

## 环境准备

已知需要：

- Python 3.11
- MongoDB
- Milvus
- Qwen/DashScope API Key

安装依赖：

```powershell
pip install -r requirements.txt
```

建议使用项目虚拟环境：

```powershell
.venv\Scripts\python.exe app.py
```

## 配置说明

复制 `.env.example` 为 `.env`，根据本机情况修改：

```env
milvus_uri=http://localhost:19530
milvus_db_name=tool_db

mongo_host=127.0.0.1
mongo_db=tools
mongo_port=27017

model_name=qwen-max-0919
model_api_key=your_dashscope_or_qwen_api_key_here
model_base_url=https://dashscope.aliyuncs.com/compatible-mode/v1

sim_api_key=your_sim_api_key_here
local_mode=0
```

如果 MongoDB 开启了认证，可以把 `mongo_host` 写成 URI：

```env
mongo_host=mongodb://用户名:密码@127.0.0.1:27017/tools?authSource=admin
mongo_port=27017
local_mode=0
```

注意：如果 `local_mode=1`，代码会强制把 MongoDB 改为 `127.0.0.1:27112`，把 Milvus 改为 `http://localhost:19530`。如果 Docker 中 MongoDB 映射的是 `27017:27017`，建议设置 `local_mode=0`。

## 启动项目

```powershell
.venv\Scripts\python.exe app.py
```

访问：

- 前端页面：`http://localhost:5001/`
- 健康检查：`http://localhost:5001/health`
- Swagger 文档：`http://localhost:5001/apidocs`

默认服务端口在 `app.py` 中配置为 `5001`。

## 体验账号和示例数据

如果已经写入过体验数据，可以使用：

```text
用户名：demo
密码：123456
```

体验数据包含：

- 1 个默认用户
- 3 个示例工具
- Milvus 中的 `tools` 集合

也可以通过前端上传 `api_data/dataset_apis_aliyun.json`，导入更完整的 API 工具数据。

## 主要接口

| 路径 | 方法 | 说明 |
| --- | --- | --- |
| `/` | GET | 简单前端页面 |
| `/health` | GET | 检查应用、MongoDB、Milvus 和模型配置状态 |
| `/register_user` | POST | 注册用户 |
| `/login_user` | POST | 登录用户并返回 JWT |
| `/logout_user` | POST | 登出用户 |
| `/get_all_tools` | GET | 获取工具列表 |
| `/upload_tool` | POST | 上传 OpenAPI JSON 并导入工具 |
| `/insert_tool` | POST | 插入单个工具 |
| `/delete_tool_by_ids` | POST | 按 ID 删除工具 |
| `/delete_all_tool` | GET | 删除全部工具 |
| `/sync_tools_index` | POST | 检查或重建 MongoDB/Milvus 工具索引一致性 |
| `/api_planning` | POST | 提交普通问答或 API 规划任务 |
| `/api_task_status` | POST | 查询任务状态 |

除注册和登录外，多数接口需要在请求头中携带：

```text
Authorization: Bearer <access_token>
```

## 前端使用说明

启动后打开 `http://localhost:5001/`：

1. 输入账号和密码登录。
2. 点击“刷新”查看 MongoDB 中的工具列表。
3. 可上传 OpenAPI JSON，系统会导入 MongoDB 和 Milvus。
4. 在“请求”区域输入自然语言问题。
5. 选择“问答”会直接调用大模型。
6. 选择“规划”会走工具检索与 API planning 流程。
7. 提交后会得到任务 ID，可点击“查询任务”查看执行状态。

## 注意事项

- 项目完整规划流程依赖 Qwen/DashScope 能力，尤其是 `text-embedding-v3` 和 `gte-rerank-v2`。只配置 DeepSeek API 时，普通聊天可能可用，但工具向量导入和重排序流程可能无法正常工作。
- MongoDB 存储完整业务数据，Milvus 只存向量检索数据，两者通过 `tool_id` 关联。
- 首页 `/` 是后来补充的简单前端；原项目主要是后端接口。
- 如果修改了 `app.py` 或前端静态文件，正在运行的 Flask 服务需要重启。
- `api_data/dataset_apis_aliyun.json` 是项目自带的示例 OpenAPI 数据，可以用于初始化更完整的工具库。
- 前端上传入口只允许 `.json` 文件，后端会使用安全文件名保存到 `api_data/`。
- 仓库包含 `.gitignore`，默认忽略 `.env`、虚拟环境、日志、缓存和本地生成的大文件。

## 工程维护建议

- 启动前先访问 `/health`，确认 MongoDB、Milvus、模型 key 和模型 base URL 都可用。
- 不要把真实 `.env`、API Key、MongoDB 密码提交到仓库。
- 如果需要导入大量工具，建议优先使用项目自带 OpenAPI 数据格式，避免手工构造 MongoDB/Milvus 数据不一致。
- 修改核心规划逻辑前，先用前端“问答”和“规划”两种模式分别跑通一次，确认没有影响基础调用链。
 
