import os

from dotenv import load_dotenv

# 加载.env文件中的环境变量
load_dotenv()

CHAT_MODEL_NAME = "qwen3.6-plus-2026-04-02"
DEFAULT_DEV_SECRET_KEY = "zhipocopilot@zhipo.com"
MIN_PRODUCTION_SECRET_LENGTH = 32
WEAK_SECRET_KEYS = {
    "",
    "zhipocopilot@zhipo.com",
    "zhipo_copilot@zhipo.com",
    "secret",
    "changeme",
}


def resolve_chat_model_name():
    return CHAT_MODEL_NAME


def resolve_model_api_key():
    return (
        os.getenv("API_key")
        or os.getenv("model_api_key")
        or os.getenv("DASHSCOPE_API_KEY")
        or os.getenv("api_key")
    )


def parse_float_env(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


def parse_int_env(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


def is_production_environment():
    value = (
        os.getenv("APP_ENV")
        or os.getenv("FLASK_ENV")
        or os.getenv("ENV")
        or ""
    ).strip().lower()
    return value in {"prod", "production"}


def resolve_secret_key(secret_value=None, production=None):
    value = secret_value if secret_value is not None else os.getenv("SECRET_KEY")
    value = str(value or "").strip()
    is_production = is_production_environment() if production is None else bool(production)

    if is_production:
        if value in WEAK_SECRET_KEYS or len(value) < MIN_PRODUCTION_SECRET_LENGTH:
            raise RuntimeError(
                "SECRET_KEY must be explicitly configured with at least "
                f"{MIN_PRODUCTION_SECRET_LENGTH} characters in production."
            )
        return value

    return value or DEFAULT_DEV_SECRET_KEY


def validate_required_config(config_values=None):
    values = config_values or {
        "sim_api_key": sim_api_key,
        "model_api_key": model_api_key,
        "model_base_url": model_base_url,
    }
    missing = sorted(name for name, value in values.items() if not value)
    if missing:
        raise RuntimeError(
            "Missing required configuration: " + ", ".join(missing)
        )


# 从环境变量中读取配置，如果不存在则使用默认值
milvus_uri = os.getenv("milvus_uri", "http://localhost:19530")
def load_runtime_settings(validate=True):
    if validate:
        validate_required_config()

    return {
        "milvus_uri": milvus_uri,
        "milvus_db_name": milvus_db_name,
        "model_top_p": model_top_p,
        "mongo_host": mongo_host,
        "mongo_db": mongo_db,
        "mongo_port": mongo_port,
        "api_result_max_length": api_result_max_length,
        "api_result_max_threshold": api_result_max_threshold,
        "tool_allowed_domains": tool_allowed_domains,
        "tool_request_timeout": tool_request_timeout,
        "tool_max_response_bytes": tool_max_response_bytes,
        "task_timeout_seconds": task_timeout_seconds,
        "model_path": model_path,
        "model_name": model_name,
        "model_temperature": model_temperature,
        "topK": topK,
        "model_api_key": model_api_key,
        "model_base_url": model_base_url,
        "sim_api_key": sim_api_key,
        "SECRET_KEY": SECRET_KEY,
        "JWT_ALGORITHM": JWT_ALGORITHM,
        "local_mode": local_mode,
    }


milvus_uri = os.getenv("milvus_uri", "http://localhost:19530")
milvus_db_name = os.getenv("milvus_db_name", "tool_db")
model_top_p = float(os.getenv("model_top_p", "0.01"))
mongo_host = os.getenv("mongo_host", "127.0.0.1")
mongo_db = os.getenv("mongo_db", "tools")
mongo_port = int(os.getenv("mongo_port", "27017"))
api_result_max_length = int(os.getenv("api_result_max_length", "30000"))
api_result_max_threshold = float(os.getenv("api_result_max_threshold", "0.1"))
tool_allowed_domains = os.getenv("tool_allowed_domains", "")
tool_request_timeout = parse_float_env("tool_request_timeout", 10.0)
tool_max_response_bytes = parse_int_env("tool_max_response_bytes", 1_000_000)
task_timeout_seconds = parse_int_env("task_timeout_seconds", 300)
model_path = os.getenv("model_path", "model")
model_name = resolve_chat_model_name()
model_temperature = float(os.getenv("model_temperature", "0.01"))
topK = int(os.getenv("topK", "5"))
model_api_key = resolve_model_api_key()
model_base_url = os.getenv("model_base_url")
sim_api_key = os.getenv("sim_api_key")
SECRET_KEY = resolve_secret_key()
JWT_ALGORITHM = os.getenv('JWT_ALGORITHM', 'HS256')

local_mode = int(os.getenv("local_mode", "1"))
if local_mode:
    milvus_uri = "http://localhost:19530"
    mongo_host = "127.0.0.1"
    mongo_port = 27112
if  not model_base_url:
    model_base_url = "https://dashscope.aliyuncs.com/compatible-mode/v1"
