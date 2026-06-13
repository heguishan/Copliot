from utils.error_contract import build_error_payload


AUTH_ERROR_MESSAGES = {
    "AUTH_REQUIRED": "未提供认证令牌",
    "AUTH_MALFORMED_TOKEN": "无效的令牌格式",
    "AUTH_TOKEN_EXPIRED": "令牌已过期",
    "AUTH_TOKEN_REVOKED": "令牌无效或已过期",
    "AUTH_TOKEN_INVALID": "无效的令牌",
    "AUTH_PERMISSION_DENIED": "没有权限访问该接口",
    "AUTH_FAILED": "认证失败",
}


def build_auth_error_payload(
    code,
    status_code,
    message=None,
    request_id=None,
    details=None,
):
    payload = build_error_payload(
        code=code,
        message=message or AUTH_ERROR_MESSAGES.get(code, AUTH_ERROR_MESSAGES["AUTH_FAILED"]),
        request_id=request_id,
        details=details,
    )
    payload["status"] = status_code
    payload["data"] = None
    return payload
