# coding = utf-8
import json
import time
from flask_cors import CORS
from flask import Flask, jsonify, request, g, send_from_directory, Response
from flasgger import Swagger
from apis.api_planning_hub import ApiPlanningHub
from entity import Parameter, Tool
from tasks import GenerateTaskHub
from models import LargeLanguageModel
from tools.tool_manager import ToolManager
from tools.openapi_importer import OpenApiImportError
from tasks import TaskManager
from tasks.chat_task_helpers import build_context_messages, model_failure_message
from use_manager.user_manager import UserManagerHub
from utils import RESPONSE_AUTH_CODE_ERROR, RESPONSE_ALLOW_CODE_ERROR, RESPONSE_STATUS_CODE_SUCCESS, DEFAULT_PERMISSIONS
from utils.auth import build_auth_error_payload
from utils.error_contract import build_error_payload
from utils.error_contract import build_task_error
from utils.logger_config import setup_logger,logger
from vibe_recommendation.external_skill_providers import default_external_providers
from vibe_recommendation.local_tool_provider import LocalToolProvider
from vibe_recommendation.mode_router import VibeModeRouter, normalize_mode
from vibe_recommendation.orchestrator import PlanningOrchestrator
from vibe_recommendation.query_rewriter import QueryRewriter
import traceback
import os
from concurrent.futures import ThreadPoolExecutor
from utils.config import (
    milvus_uri,
    model_path,
    milvus_db_name,
    model_name,
    model_temperature,
    model_top_p,
    mongo_host,
    mongo_db,
    mongo_port,
    topK,
    model_api_key,
    model_base_url, SECRET_KEY, JWT_ALGORITHM,
    task_timeout_seconds,
    load_runtime_settings,
)
import jwt
from datetime import datetime, timedelta
import uuid
from functools import wraps
from pathlib import Path
from threading import Timer
from werkzeug.utils import secure_filename
from utils.session_store import InMemorySessionStore

# JWT配置
JWT_EXPIRATION_DELTA = timedelta(hours=1)

session_store = InMemorySessionStore(maxsize=1000)
ENDPOINT_PERMISSION_ALIASES = {
    "sync_tools_index": {"sync_tools_index", "upload_file", "delete_tool_db"},
    "delete_tool_db_by_ids": {"delete_tool_db_by_ids", "delete_tools"},
    "clear_incomplete_tasks": {"clear_incomplete_tasks", "get_task_status", "mesh_query"},
    "api_planning_confirm": {"api_planning_confirm", "mesh_query"},
}

app = Flask(__name__)
UPLOAD_DIR = Path(app.root_path) / "api_data"
ALLOWED_UPLOAD_SUFFIXES = {".json"}

# 获取CPU核心数并计算线程池大小
cpu_count = os.cpu_count()
if cpu_count is None:
    # 无法获取CPU数量时的默认值
    max_workers = 8
else:
    max_workers = cpu_count * 2
executor = ThreadPoolExecutor(max_workers)
tasks = {}  # 用于存储任务状态
metrics_state = {
    "requests_total": 0,
    "errors_total": 0,
}

# app.logger = setup_logger('copilot')

CORS(app, resources={r"/login_user": {"origins": "http://localhost:3000"},
                        r"/register_user": {"origins": "http://localhost:3000"},
                        r"/get_all_tools": {"origins": "http://localhost:3000"},
                        r"/delete_all_tool": {"origins": "http://localhost:3000"},
                        r"/sync_tools_index": {"origins": "http://localhost:3000"},
                        r"/upload_tool": {"origins": "http://localhost:3000"},
                        r"/delete_tool_by_ids": {"origins": "http://localhost:3000"},
                        r"/test_llm": {"origins": "http://localhost:3000"},
                        r"/api_task_status": {"origins": "http://localhost:3000"},
                        r"/api_planning": {"origins": "http://localhost:3000"},
                        r"/api_planning/confirm": {"origins": "http://localhost:3000"},
                        r"/clear_incomplete_tasks": {"origins": "http://localhost:3000"}})
Swagger(app)


def create_app(settings=None, services=None):
    if settings:
        app.config.update(settings)
    if services:
        app.extensions["services"] = services
    return app


def error_response(code, message, status_code=400, details=None, request_id=None):
    return jsonify(build_error_payload(
        code=code,
        message=message,
        request_id=request_id,
        details=details,
    )), status_code


def auth_error_response(code, status_code, message=None, details=None):
    return jsonify(build_auth_error_payload(
        code=code,
        status_code=status_code,
        message=message,
        details=details,
    )), status_code


@app.before_request
def record_request_metric():
    metrics_state["requests_total"] += 1


@app.after_request
def record_error_metric(response):
    if response.status_code >= 500:
        metrics_state["errors_total"] += 1
    return response


@app.route('/', methods=['GET'])
def index():
    return send_from_directory('static', 'index.html')


@app.route('/metrics', methods=['GET'])
def metrics():
    body = "\n".join(
        [
            f"copliot_requests_total {metrics_state['requests_total']}",
            f"copliot_errors_total {metrics_state['errors_total']}",
            "",
        ]
    )
    return Response(body, mimetype="text/plain")


@app.route('/health', methods=['GET'])
def health_check():
    checks = {
        "app": True,
        "model_api_key": bool(model_api_key),
        "model_base_url": bool(model_base_url),
        "mongo": False,
        "milvus": False,
    }
    details = {
        "mongo_db": mongo_db,
        "milvus_db": milvus_db_name,
    }
    try:
        toolManager.mongoClient.admin.command("ping")
        checks["mongo"] = True
    except Exception as exc:
        details["mongo_error"] = str(exc)

    try:
        toolManager.milvus.list_collections()
        checks["milvus"] = True
    except Exception as exc:
        details["milvus_error"] = str(exc)

    status_code = 200 if all(checks.values()) else 503
    return jsonify({
        "status": "ok" if status_code == 200 else "degraded",
        "checks": checks,
        "details": details,
    }), status_code

# apiPlanningHub = ApiPlanningHub(uri, model_path, db_name, model, temperature, top_p, host, db, port, topK, base_url,
#                                 api_key)
toolManager = ToolManager(mongo_host, mongo_db, mongo_port, milvus_uri, milvus_db_name)
taskManager = TaskManager(mongo_host, mongo_db, mongo_port)

userManagerHub = UserManagerHub(mongo_host, mongo_db, mongo_port)

# 权限验证装饰器
def require_permission(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        # 检查是否是免验证的端点
        if f.__name__ in ['register', 'login']:
            return f(*args, **kwargs)
        
        # 检查Authorization头
        auth_header = request.headers.get('Authorization')
        if not auth_header:
            return auth_error_response("AUTH_REQUIRED", RESPONSE_AUTH_CODE_ERROR)
        
        try:
            # 验证Bearer令牌格式
            if not auth_header.startswith('Bearer '):
                return auth_error_response("AUTH_MALFORMED_TOKEN", RESPONSE_AUTH_CODE_ERROR)
            
            # 提取令牌
            token = auth_header.split(' ')[1]
            
            if session_store.is_revoked(token):
                return auth_error_response("AUTH_TOKEN_REVOKED", RESPONSE_AUTH_CODE_ERROR)
            
            # 解码JWT令牌（验证签名和有效期）
            try:
                payload = jwt.decode(token, SECRET_KEY, algorithms=[JWT_ALGORITHM])
            except jwt.ExpiredSignatureError:
                session_store.revoke(token)
                return auth_error_response("AUTH_TOKEN_EXPIRED", RESPONSE_AUTH_CODE_ERROR)
            except jwt.InvalidTokenError:
                return auth_error_response("AUTH_TOKEN_INVALID", RESPONSE_AUTH_CODE_ERROR)

            if session_store.is_revoked(payload.get("jti", "")):
                return auth_error_response("AUTH_TOKEN_REVOKED", RESPONSE_AUTH_CODE_ERROR)

            current_user = session_store.get(token)
            if current_user is None:
                return auth_error_response("AUTH_TOKEN_REVOKED", RESPONSE_AUTH_CODE_ERROR)
            
            # 将用户信息存储到g对象，供后续处理使用
            g.current_user = current_user
            
            # 检查用户是否有权限访问当前接口
            user_permissions = set(g.current_user['user_authority'])
            required_permissions = ENDPOINT_PERMISSION_ALIASES.get(f.__name__, {f.__name__})
            if user_permissions.isdisjoint(required_permissions):
                return auth_error_response(
                    "AUTH_PERMISSION_DENIED",
                    RESPONSE_ALLOW_CODE_ERROR,
                    message=f"没有权限访问 {f.__name__} 接口",
                    details={"endpoint": f.__name__},
                )
                
        except Exception as e:
            logger.error(f"认证失败: {str(e)}")
            return auth_error_response("AUTH_FAILED", RESPONSE_AUTH_CODE_ERROR)
        
        return f(*args, **kwargs)
    return decorated_function

@app.route('/delete_all_tool', methods=['GET'])
@require_permission
def delete_tool_db():
    """
            工具数据库删除
            ---
            tags:
              - Tool Delete
            description:
                上传文件到服务器
            responses:
              200:
                description: 数据库清空成功
              400:
                description: 数据库未清空成功
        """

    toolManager.delete_all_tools()
    return jsonify({'message': 'delete tool success! '}), RESPONSE_STATUS_CODE_SUCCESS


@app.route('/sync_tools_index', methods=['POST'])
@require_permission
def sync_tools_index():
    data = request.get_json(silent=True) or {}
    rebuild = bool(data.get("rebuild", False))
    result = toolManager.check_consistency(rebuild=rebuild)
    status_code = RESPONSE_STATUS_CODE_SUCCESS if result["consistent"] else 409
    return jsonify(result), status_code


@app.route('/insert_tool', methods=['POST'])
@require_permission
def insert_tool():
    """
    工具插入
    ---
    tags:
      - Tool Management
    description:
        插入一个新的工具到数据库中
    parameters:
      - name: body
        in: body
        required: true
        schema:
          id: Tool Insert Request
          required:
            - operationId
            - name_for_human
            - name_for_model
            - description
            - url
            - path
            - method
            - params
          properties:
            operationId:
              type: string
              description: 操作ID
            name_for_human:
              type: string
              description: 人类可读的工具名称
            name_for_model:
              type: string
              description: 模型使用的工具名称
            description:
              type: string
              description: 工具的描述
            url:
              type: string
              description: API 的 URL
            path:
              type: string
              description: API 的路径
            method:
              type: string
              description: HTTP 方法 (如 GET, POST 等)
            params:
              type: array
              items:
                type: object
                properties:
                  param_name:
                    type: string
                    description: 参数名称
                  paramType:
                    type: string
                    description: 参数类型
                  param_description:
                    type: string
                    description: 参数描述
                  enum:
                    type: array
                    items:
                      type: string
                    description: 参数的枚举值
                  in_:
                    type: string
                    description: 参数的位置 (如 query, body 等)
    responses:
      200:
        description: 工具插入成功
        schema:
          type: object
          properties:
            message:
              type: string
      400:
        description: 请求参数缺失或无效
        schema:
          type: object
          properties:
            error:
              type: string
    """

    data = request.get_json()
    if not data:
        return jsonify({'error': 'Missing query parameter'}), 400

    params = []
    for tmp in data["params"]:
        parameter = Parameter(
            name=tmp["param_name"],
            type=tmp["paramType"],
            description=tmp["param_description"],
            enum=tmp["enum"],
            required=True,
            in_=tmp["in_"]
        )
        params.append(parameter)

    tool = Tool(
        tool_id=0,
        operationId=data["operationId"],
        name_for_human=data["name_for_human"],
        name_for_model=data["name_for_model"],
        description=data["description"],
        api_url=data["url"],
        path=data["path"],
        method=data["method"],
        request_body=params
    )
    toolManager.insert_tools([tool])
    return jsonify({'message': 'delete tool success! '}), RESPONSE_STATUS_CODE_SUCCESS


@app.route('/register_user', methods=['POST'])
def register():
    """
    用户注册
    ---
    tags:
      - User Management
    description:
        注册新用户
    parameters:
      - name: body
        in: body
        required: true
        schema:
          id: User Registration Request
          required:
            - userName
            - password
            - confirm_password
          properties:
            userName:
              type: string
              description: 用户名
            password:
              type: string
              description: 密码
            confirm_password:
              type: string
              description: 确认密码
    responses:
      200:
        description: 用户注册成功
        schema:
          type: object
          properties:
            message:
              type: string
              example: "create user success!"
      400:
        description: 用户注册失败
        schema:
          type: object
          properties:
            message:
              type: string
              example: "create user failed!"
      409:
        description: 用户名已存在
        schema:
          type: object
          properties:
            message:
              type: string
              example: "该用户已注册"
    """
    data = request.get_json()
    if not data:
        return jsonify({'error': 'Missing query parameter'}), 400
    
    required_fields = ["username", "password", "confirm"]
    if not all(field in data for field in required_fields):
        return jsonify({'message': '缺少必要的字段: username, password, confirm'}), 400

    userName = data["username"]
    password = data["password"]
    confirm_password = data["confirm"]
    status_code, message = userManagerHub.create_user(userName, password, confirm_password, DEFAULT_PERMISSIONS)
    if status_code == RESPONSE_STATUS_CODE_SUCCESS:
        logger.info(f"成功创建用户")
        return jsonify({'message': 'create user success!'}), RESPONSE_STATUS_CODE_SUCCESS
    elif status_code == 409:
        logger.warning(f"尝试注册已存在的用户: {userName}")
        return jsonify({'message': '该用户已注册'}), 409
    else:
        logger.error(f"创建用户失败: {userName}, 原因: {message}")
        return jsonify({'message': message}), status_code


@app.route('/login_user', methods=['POST'])
def login():
    """
    用户登录
    ---
    tags:
      - User Management
    description:
        用户登录接口
    parameters:
      - name: body
        in: body
        required: true
        schema:
          id: User Login Request
          required:
            - userName
            - password
          properties:
            userName:
              type: string
              description: 用户名
            password:
              type: string
              description: 密码
    responses:
      200:
        description: 用户登录成功
        schema:
          type: object
          properties:
            status:
              type: integer
              example: 200
            message:
              type: string
              example: "登录成功"
            data:
              type: object
              properties:
                token:
                  type: object
                  properties:
                    access_token:
                      type: string
                      example: "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9"
                    expires_in:
                      type: integer
                      example: 3600
                    token_type:
                      type: string
                      example: "Bearer"
      400:
        description: 用户登录失败
        schema:
          type: object
          properties:
            message:
              type: string
              example: "登录失败！请检查用户名和密码"
    """
    data = request.get_json()
    if not data:
        return jsonify({'error': 'Missing query parameter'}), 400

    # 兼容两种参数名
    userName = data.get("username") or data.get("userName")
    password = data["password"]
    user = userManagerHub.login(userName, password)
    if user.user_id > 0:
        logger.info(f"登录成功")
        
        # 生成唯一访问令牌
        jti = str(uuid.uuid4())
        expires_at = datetime.utcnow() + JWT_EXPIRATION_DELTA
        access_token = jwt.encode({
            'jti': jti,  # JWT ID，确保唯一性
            'user_id': user.user_id,
            'username': user.userName,
            'user_authority': user.user_authority,
            'exp': expires_at
        }, SECRET_KEY, algorithm=JWT_ALGORITHM)

        logger.debug("已生成访问令牌")

        session_store.create(
            access_token,
            {
                'user_id': user.user_id,
                'username': user.userName,
                'user_authority': user.user_authority
            },
            expires_at=expires_at,
            jti=jti,
        )

        logger.debug("用户访问令牌已存入本地缓存")
        
        # 返回符合要求的响应结构
        return jsonify({
            "status": RESPONSE_STATUS_CODE_SUCCESS,
            "message": "登录成功",
            "auth_data": {
                "token": {
                    "access_token": access_token,
                    "expires_in": 3600,
                    "token_type": "Bearer"
                }
            }
        }), 200
    else:
        return jsonify({'message': '登录失败！请检查用户名和密码'}), 400


@app.route('/logout_user', methods=['POST'])
def logout():
    """
    登出用户
    ---
    tags:
      - user management
    description:
      用户登出接口，通过 POST 方法接收用户 ID 并执行登出操作。
    parameters:
      - name: body
        in: body
        required: true
        schema:
          id: logout_body
          required:
            - user_id
          properties:
            user_id:
              type: integer
              format: int32
              description: 需要登出的用户 ID。
    responses:
      200:
        description: 登出成功
        schema:
          type: object
          properties:
            message:
              type: string
              example: logout success!
      400:
        description: 登出失败或缺少参数
        schema:
          type: object
          properties:
            error:
              type: string
              example: logout failed! 或 Missing query parameter
    """
    # 从Authorization头获取令牌
    auth_header = request.headers.get('Authorization')
    if not auth_header or not auth_header.startswith('Bearer '):
        return jsonify({'error': 'Invalid token format'}), 400
    
    token = auth_header.split(' ')[1]
    
    session_store.revoke(token)
    
    return jsonify({'message': 'logout success!'}), RESPONSE_STATUS_CODE_SUCCESS


@app.route('/delete_tool_by_ids', methods=['POST'])
@require_permission
def delete_tool_db_by_ids():
    """
特定id工具数据库删除
---
tags:
  - Tool Delete By Ids
description:
    根据提供的ID列表删除工具
parameters:
  - name: body
    in: body
    required: true
    schema:
      id: Tool Delete Request
      required:
        - ids
      properties:
        ids:
          type: array
          items:
            type: integer
          description: 需要删除的工具ID列表
responses:
  200:
    description: 数据库删除成功
    schema:
      type: object
      properties:
        message:
          type: string
  400:
    description: 数据库未删除成功
    schema:
      type: object
      properties:
        error:
          type: string
"""
    data = request.get_json()
    if not data or 'ids' not in data:
        return jsonify({'error': 'Missing query parameter'}), 400

    ids = data['ids']
    toolManager.delete_tools(ids)
    logger.info(f"工具删除成功")
    return jsonify({'message': 'delete tool success! '}), RESPONSE_STATUS_CODE_SUCCESS


@app.route('/upload_tool', methods=['POST'])
@require_permission
def upload_file():
    """
        文件上传接口
        ---
        tags:
          - File Upload
        description:
            上传文件到服务器
        parameters:
          - name: file
            in: formData
            type: file
            required: true
            description: 要上传的文件
        responses:
          200:
            description: 文件上传成功，重定向到主页
          400:
            description: 未上传文件或文件名为空
    """
    if 'file' not in request.files:
        return jsonify({'error': '没有文件部分'}), 400

    uploaded_file = request.files['file']
    filename = secure_filename(uploaded_file.filename)
    suffix = Path(filename).suffix.lower()
    if uploaded_file.filename != '':
        if not filename or suffix not in ALLOWED_UPLOAD_SUFFIXES:
            return jsonify({'error': 'Only .json files are supported'}), 400

        UPLOAD_DIR.mkdir(exist_ok=True)
        upload_path = UPLOAD_DIR / filename
        uploaded_file.save(upload_path)

        time.sleep(5)

        try:
            toolManager.upload_file(str(upload_path))
        except OpenApiImportError as exc:
            return error_response(
                exc.code,
                exc.message,
                400,
                details=exc.details,
            )
        logger.info(f"文件上传成功")
        return jsonify({'message': 'upload file success!', 'filename': filename}), RESPONSE_STATUS_CODE_SUCCESS
    else:
        return jsonify({'error': 'No file uploaded or filename is empty'}), 400


@app.route('/get_all_tools', methods=['GET'])
@require_permission
def get_all_tools():
    """
            获取所有工具接口
            ---
            tags:
              - Tools
            description:
                获取服务器上所有工具的列表
            responses:
              200:
                description: 成功获取工具列表
              500:
                description: 服务器内部错误
        """
    datas = toolManager.get_all_tools()
    logger.debug(f"Output: {datas}")
    return jsonify({"results": datas}), RESPONSE_STATUS_CODE_SUCCESS


def build_vibe_mode_router(simple_handler):
    skillsmp_api_key = os.getenv("SKILLSMP_API_KEY") or os.getenv("skillsmp_api_key")
    local_provider = LocalToolProvider(toolManager)
    external_providers = default_external_providers(api_key=skillsmp_api_key)
    query_rewriter = QueryRewriter(
        local_api=LargeLanguageModel(model_base_url, model_api_key),
        model_name=model_name,
        temperature=model_temperature,
        top_p=model_top_p,
    )
    return VibeModeRouter(
        simple_handler=simple_handler,
        local_provider=local_provider,
        external_providers=external_providers,
        planning_orchestrator=PlanningOrchestrator(
            local_provider=local_provider,
            external_providers=external_providers,
            query_rewriter=query_rewriter,
        ),
    )


@app.route('/clear_incomplete_tasks', methods=['POST'])
@require_permission
def clear_incomplete_tasks():
    result = taskManager.clear_incomplete_tasks()
    return jsonify(result), RESPONSE_STATUS_CODE_SUCCESS


@app.route('/api_planning/confirm', methods=['POST'])
@require_permission
def api_planning_confirm():
    data = request.get_json(silent=True) or {}
    draft_plan = data.get("draft_plan")
    selections = data.get("selections") or []
    agents = data.get("agents") or ["codex", "claude-code"]

    if not isinstance(draft_plan, dict):
        return error_response(
            "VALIDATION_ERROR",
            "draft_plan must be an object",
            400,
            details={"field": "draft_plan"},
        )
    if not isinstance(selections, list):
        return error_response(
            "VALIDATION_ERROR",
            "selections must be a list",
            400,
            details={"field": "selections"},
        )
    if not isinstance(agents, list):
        return error_response(
            "VALIDATION_ERROR",
            "agents must be a list",
            400,
            details={"field": "agents"},
        )

    router = build_vibe_mode_router(lambda query, contexts, context_number: {})
    result = router.confirm_plan(draft_plan, selections, agents=agents)
    return jsonify(result), RESPONSE_STATUS_CODE_SUCCESS


@app.route('/api_planning', methods=['POST'])
@require_permission
def mesh_query():
    """
        Agent Planning
        ---
        tags:
            - Planning API
        description:
            Agent Planning接口，json格式
        parameters:
            - name: body
            in: body
            required: true
            schema:
                id: Planning Request body
                required:
                - query
            properties:
                modelName:
                    type: string
                    description: 模型名称
                    required: true
                temperature:
                    type: number
                    description: 温度参数
                    required: true
                api_key:
                    type: string
                    description: API 密钥
                    required: true
                api_url:
                    type: string
                    description: API 地址
                    required: true
                query:
                    type: string
                    description: 用户需求.
        responses:
            200:
                description: 转化成功
        """
    data = request.get_json()

    if not data:
        return error_response(
            "VALIDATION_ERROR",
            "Missing query parameter",
            400,
            details={"endpoint": "api_planning"},
        )
    else:
        task_id = taskManager.create_task()
        future = executor.submit(_process_task, task_id, data)  # 将任务提交到线程池
        timeout_timer = Timer(task_timeout_seconds, _mark_task_timeout_if_running, args=(task_id, future))
        timeout_timer.daemon = True
        timeout_timer.start()
        return jsonify({'task_id': task_id})


def _mark_task_timeout_if_running(task_id, future):
    if not future.done():
        taskManager.mark_task_timeout(task_id, task_timeout_seconds)


def _process_task(task_id, data):
    logger.info(f"准备处理任务{task_id}，任务数据：{data}，处理中......")
    try:
        query = data["query"]
        contexts = data.get("contexts", [])
        isCopilot = data.get("isCopilot", False)
        isContext = data.get("isContext", False)
        contextNumber = data.get("contextNumber", 6)
        mode = normalize_mode(data.get("mode") or ("planning" if isCopilot else "simple"))
        agents = data.get("agents") or ["codex", "claude-code"]
        if not isinstance(agents, list):
            agents = ["codex", "claude-code"]

        curr_model_name = model_name
        curr_temperature = model_temperature
        curr_api_key = model_api_key
        curr_api_url = model_base_url

        # # 历史遗留问题，曾经允许用户提供自己的模型参数，后关闭了该功能
        # if not(curr_api_key and curr_api_url and curr_model_name):
        #     curr_api_key = model_api_key
        #     curr_api_url = model_base_url
        #     curr_model_name = model_name
        # logger.info(f"准备处理任务{curr_api_key}，任务数据：{curr_api_url}，处理中......")
        # if not curr_temperature:
        #     curr_temperature = model_temperature
        # logger.info(f"准备处理任务{curr_temperature}，任务数据：{curr_model_name}，处理中......")

    except Exception as e:
        task_error = build_task_error(
            code="TASK_INPUT_INVALID",
            message="获取前端参数失败！",
            details={"task_id": task_id},
        )
        taskManager.update_task(task_id, [], [], task_error["message"], "任务处理失败", True, error=task_error)
        logger.error(f"任务[{task_id}]获取前端参数失败: {e}\n{traceback.format_exc()}")
        return {"error": task_error}

    def simple_handler(simple_query, simple_contexts, simple_context_number):
        llm = LargeLanguageModel(curr_api_url, curr_api_key)
        if isContext:
            chat_contexts = build_context_messages(simple_contexts, simple_query, simple_context_number)
            results = llm.context_chat_completions(
                chat_contexts,
                curr_model_name,
                curr_temperature,
                model_top_p,
                simple_context_number,
            )
        else:
            results = llm.chat_completions(simple_query, curr_model_name, curr_temperature, model_top_p)
        return {
            "mode": "simple",
            "systemOutput": results or "",
            "message": "简单问题模式：仅使用本地已配置能力回答。",
        }

    if mode in {"simple", "planning"}:
        try:
            router = build_vibe_mode_router(simple_handler)
            result = router.run(mode, query, contexts, contextNumber, agents=agents, limit=int(data.get("limit", 5)))
            system_output = result.get("systemOutput") if result.get("mode") == "simple" else json.dumps(result, ensure_ascii=False, indent=2)
            taskManager.update_task(task_id, [], [], system_output, "", True)
            return {"nodes": [], "edges": [], "systemOutput": system_output}
        except Exception as e:
            results = model_failure_message(e)
            task_error = build_task_error(
                code="MODEL_CALL_FAILED",
                message=results,
                details={"task_id": task_id, "mode": mode},
            )
            logger.error(f"任务[{task_id}]处理模式[{mode}]失败: {e}\n{traceback.format_exc()}")
            taskManager.update_task(task_id, [], [], results, "任务处理失败", True, error=task_error)
            return {"nodes": [], "edges": [], "systemOutput": results}

    logger.info(f"Task[{task_id}] started successfully, Go on ===>")
    try:
        api_planning_hub = ApiPlanningHub(milvus_uri, model_path, milvus_db_name, curr_model_name,
                                        curr_temperature,model_top_p, mongo_host, mongo_db, mongo_port, topK,
                                        curr_api_url, curr_api_key)
        generate_task_hub = GenerateTaskHub(curr_model_name, curr_temperature, model_top_p,
                                            curr_api_url, curr_api_key, mongo_host, mongo_db, mongo_port, milvus_uri, milvus_db_name)
        if isContext:
            if len(contexts) < contextNumber:
                target_contexts = contexts
            else:
                target_contexts = contexts[len(contexts) - contextNumber:len(contexts)]
            target_query = generate_task_hub.gen_context_request_task(target_contexts)
        else:
            target_query = query
        api_planning_hub.apis_planning(target_query, task_id)
    except Exception as e:
        task_error = build_task_error(
            code="TASK_EXECUTION_FAILED",
            message="任务处理失败，请联系你的系统管理员",
            details={"task_id": task_id},
        )
        logger.error(f"任务[{task_id}]处理失败: {e}\n{traceback.format_exc()}")
        taskManager.update_task(task_id, [], [], task_error["message"], "任务处理失败", True, error=task_error)
        return {"error": task_error}

@app.route('/api_task_status', methods=['POST'])
@require_permission
def get_task_status():
    """
        ---
        tags:
          - Task Management
        description:
          获取任务状态接口
        parameters:
          - name: body
            in: body
            required: true
            schema:
              id: Task Status Request Body
              required:
                - task_id
              properties:
                task_id:
                  type: string
                  description: 任务ID
                  required: true
        responses:
          200:
            description: 任务状态获取成功
            schema:
              id: Task Status Response
              properties:
                task:
                  type: object
                  description: 任务详情
                  properties:
                    task_id:
                      type: string
                      description: 任务ID
                    status:
                      type: integer
                      description: 任务状态
                    nodes:
                      type: array
                      items:
                        type: object
                      description: 节点列表
                    edges:
                      type: array
                      items:
                        type: object
                      description: 边列表
                    isSuccess:
                      type: string
                      description: 是否成功
                    systemOutput:
                      type: string
                      description: 系统输出
          400:
            description: 请求参数错误
            schema:
              id: Error Response
              properties:
                error:
                  type: string
                  description: 错误信息
          404:
            description: 任务未找到或仍在运行
            schema:
              id: Error Response
              properties:
                status:
                  type: string
                  description: 错误状态
        """
    data = request.get_json()
    if not data:
        return error_response(
            "VALIDATION_ERROR",
            "Missing query parameter",
            400,
            details={"endpoint": "api_task_status"},
        )
    task_id = data['task_id']
    task = taskManager.get_task_by_id(task_id)
    if task is not None:
        return jsonify({'task': task.to_dict()})
    else:
        return error_response(
            "TASK_NOT_FOUND",
            "Task not found or still running",
            404,
            details={"task_id": task_id},
        )

if __name__ == '__main__':
    load_runtime_settings()
    app.run(debug=False, host='0.0.0.0', port=5001)
