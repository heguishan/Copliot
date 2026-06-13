import traceback
from dataclasses import dataclass
from time import perf_counter

import requests
from requests import Response

from entity import Tool
from tools.tool_manager import ToolManager
from utils import (
    RESPONSE_STATUS_CODE_ERROR,
    logger,
    sim_api_key,
    tool_allowed_domains,
    tool_max_response_bytes,
    tool_request_timeout,
)
from utils.http_security import (
    ToolCallSecurityError,
    parse_allowed_domains,
    response_body_size,
    validate_tool_url,
)


@dataclass(frozen=True)
class ToolRequestSpec:
    method: str
    url: str
    params: dict
    json: dict
    audit: dict


def build_tool_request(
    tool: Tool,
    request_body: dict,
    allowed_domains=None,
    resolve_dns=False,
):
    body = dict(request_body or {})
    url = f"{tool.api_url}{tool.path}"
    params = {}

    for param in tool.request_body:
        if param.name not in body:
            continue
        if param.in_ == "path":
            url = url.replace("{" + param.name + "}", str(body.pop(param.name)))
        elif param.in_ == "query":
            params[param.name] = body.pop(param.name)

    url = validate_tool_url(
        url,
        allowed_domains=allowed_domains,
        resolve_dns=resolve_dns,
    )
    return ToolRequestSpec(
        method=tool.method.upper(),
        url=url,
        params=params,
        json=body,
        audit={
            "operationId": getattr(tool, "operationId", ""),
            "method": tool.method.upper(),
            "url": url,
            "blocked_reason": "",
        },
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
        response = self._error_response(RESPONSE_STATUS_CODE_ERROR, "Tool call failed.")
        audit = {
            "operationId": getattr(tool, "operationId", ""),
            "status_code": RESPONSE_STATUS_CODE_ERROR,
            "duration_ms": 0,
            "blocked_reason": "",
        }
        start_time = perf_counter()

        try:
            request_spec = build_tool_request(
                tool,
                requestBody,
                allowed_domains=self.allowed_domains,
                resolve_dns=self.resolve_dns,
            )
            audit.update(request_spec.audit)
            logger.info(f"准备调用工具[{request_spec.url}]....")

            headers = {"X-API-Key": sim_api_key}
            if request_spec.json:
                headers["content-type"] = "application/json"

            request_kwargs = {
                "headers": headers,
                "timeout": self.request_timeout,
            }
            if request_spec.params:
                request_kwargs["params"] = request_spec.params
            if request_spec.json:
                request_kwargs["json"] = request_spec.json

            response = requests.request(request_spec.method, request_spec.url, **request_kwargs)
            audit["status_code"] = response.status_code

            if response_body_size(response) > self.max_response_bytes:
                audit["status_code"] = 413
                return self._error_response(413, "Tool response exceeds configured limit.")

            remaining_calls = response.headers.get("X-Remaining-Calls", "N/A")
            logger.info(f"API 调用成功，剩余调用次数: {remaining_calls}")
            logger.info(f"API调用返回状态码: {response.status_code}")
        except ToolCallSecurityError as exc:
            audit["blocked_reason"] = str(exc)
            audit["status_code"] = 403
            logger.warning(f"工具调用被安全策略拦截: {exc}")
            return self._error_response(403, f"Tool call blocked: {exc}")
        except Exception as exc:
            logger.error(
                f"调用工具[{getattr(tool, 'operationId', '')}]失败: {exc}\n{traceback.format_exc()}"
            )
            return response
        finally:
            audit["duration_ms"] = int((perf_counter() - start_time) * 1000)
            logger.info(f"tool_call_audit={audit}")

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
    toolManager = ToolManager("localhost", "tools", 27017, "http://127.0.0.1:19530", "tool_db")
    tool = toolManager.get_tools_by_ids([15])[0]
    response = toolUseHub.tool_use(tool, {"productId": 2})
    logger.info(response)
