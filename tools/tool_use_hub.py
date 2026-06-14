from entity import Tool
import requests
from requests import Response
from utils import (
    logger,
    RESPONSE_STATUS_CODE_ERROR,
    sim_api_key,
    tool_allowed_domains,
    tool_max_response_bytes,
    tool_request_timeout,
)
import traceback
from tools.tool_manager import ToolManager
from utils.http_security import (
    ToolCallSecurityError,
    parse_allowed_domains,
    response_body_size,
    validate_tool_url,
)


class ToolUseHub:
    def __init__(
        self,
        name,
        allowed_domains=None,
        request_timeout=None,
        max_response_bytes=None,
        resolve_dns=False,
    ):
        self.name = name
        self.retries = 3
        self.allowed_domains = parse_allowed_domains(
            tool_allowed_domains if allowed_domains is None else allowed_domains
        )
        self.request_timeout = request_timeout if request_timeout is not None else tool_request_timeout
        self.max_response_bytes = (
            max_response_bytes if max_response_bytes is not None else tool_max_response_bytes
        )
        self.resolve_dns = resolve_dns

    def tool_use(self, tool: Tool, requestBody: dict):
        """
        工具调用方法。该方法根据提供的工具对象和请求参数，调用工具的 API 接口。
        如果工具对象的 API 接口为空，则返回 None。
        参数:
            tool (Tool): 工具对象，包含工具的 API 接口、方法、路径等信息。
            requestBody (dict): 请求参数，以字典形式表示。
        返回:
            requests.Response: 工具 API 接口的响应对象。
            """
        # 初始化响应对象
        response = self._error_response(RESPONSE_STATUS_CODE_ERROR, "Tool call failed.")
        request_body = dict(requestBody or {})

        try:
            url = f"{tool.api_url}{tool.path}"
            url = validate_tool_url(
                url,
                allowed_domains=self.allowed_domains,
                resolve_dns=self.resolve_dns,
            )
            logger.info(f"准备调用工具[{url}]....")
            param_request = {}
            for param in tool.request_body:
                if param.name in request_body:
                    if param.in_ == "path":
                        url = url.replace("{"+param.name+"}", str(request_body[param.name]))
                        request_body.pop(param.name)
                    elif param.in_ == "query":
                        param_request[param.name] = request_body[param.name]
                        request_body.pop(param.name)

            # 创建包含 API 密钥的请求头
            headers = {"X-API-Key": sim_api_key}
            # 对于需要 JSON 请求体的请求，添加 content-type 头部
            if len(request_body.keys()) > 0:
                headers["content-type"] = "application/json"

            if len(request_body.keys()) == 0:
                if len(param_request.keys()) == 0:
                    response = requests.request(
                        tool.method.upper(),
                        url,
                        headers=headers,
                        timeout=self.request_timeout,
                    )
                else:
                    response = requests.request(
                        tool.method.upper(),
                        url,
                        params=param_request,
                        headers=headers,
                        timeout=self.request_timeout,
                    )
            else:
                if len(param_request.keys()) == 0:
                    response = requests.request(
                        tool.method.upper(),
                        url,
                        json=request_body,
                        headers=headers,
                        timeout=self.request_timeout,
                    )
                else:
                    response = requests.request(
                        tool.method.upper(),
                        url,
                        params=param_request,
                        json=request_body,
                        headers=headers,
                        timeout=self.request_timeout,
                    )

            if response_body_size(response) > self.max_response_bytes:
                return self._error_response(413, "Tool response exceeds configured limit.")

            # 获取并记录剩余调用次数
            remaining_calls = response.headers.get('X-Remaining-Calls', 'N/A')
            logger.info(f"API 调用成功，剩余调用次数: {remaining_calls}")

            # 记录响应状态码
            logger.info(f"API调用返回状态码: {response.status_code}")
        except ToolCallSecurityError as e:
            logger.warning(f"工具调用被安全策略拦截: {e}")
            return self._error_response(403, f"Tool call blocked: {e}")
        except Exception as e:
            logger.error(f"调用工具[{getattr(tool, 'operationId', '')}]失败: {e}\n{traceback.format_exc()}")
            return response

        return response

    @staticmethod
    def _error_response(status_code: int, message: str) -> Response:
        response = Response()
        response.status_code = status_code
        response._content = str(message).encode("utf-8")
        response.headers["content-type"] = "text/plain; charset=utf-8"
        return response


if __name__ == "__main__":
    toolUseHub = ToolUseHub("test")
    toolManager = ToolManager('localhost', "tools", 27017,"http://127.0.0.1:19530","tool_db")
    tool = toolManager.get_tools_by_ids([15])[0]
    response = toolUseHub.tool_use(tool, {"productId": 2})
    logger.info(response)
