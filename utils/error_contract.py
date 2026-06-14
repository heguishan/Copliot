import uuid
from typing import Any, Dict, Optional


def new_request_id() -> str:
    return uuid.uuid4().hex


def build_error_payload(
    code: str,
    message: str,
    request_id: Optional[str] = None,
    details: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    error = build_task_error(
        code=code,
        message=message,
        request_id=request_id,
        details=details,
    )
    return {
        "error": error,
        # Legacy top-level fields keep old frontend and scripts working while
        # new clients depend on the nested `error` object.
        "code": error["code"],
        "message": error["message"],
        "request_id": error["request_id"],
        "details": error["details"],
    }


def build_task_error(
    code: str,
    message: str,
    request_id: Optional[str] = None,
    details: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    return {
        "code": str(code or "UNKNOWN_ERROR"),
        "message": str(message or "Request failed."),
        "request_id": request_id or new_request_id(),
        "details": details if isinstance(details, dict) else {},
    }
