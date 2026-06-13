from entity import Parameter, Tool


class OpenApiImportError(ValueError):
    def __init__(self, code, message, details=None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details if isinstance(details, dict) else {}


def parse_openapi_tools(data):
    if not isinstance(data, dict):
        raise OpenApiImportError(
            "OPENAPI_INVALID_SPEC",
            "OpenAPI document must be a JSON object.",
            {"field": "document"},
        )

    paths = data.get("paths")
    if not isinstance(paths, dict):
        raise OpenApiImportError(
            "OPENAPI_INVALID_SPEC",
            "OpenAPI document must contain a paths object.",
            {"field": "paths"},
        )

    schemas = data.get("components", {}).get("schemas", {})
    if not isinstance(schemas, dict):
        raise OpenApiImportError(
            "OPENAPI_INVALID_SPEC",
            "OpenAPI components.schemas must be an object when provided.",
            {"field": "components.schemas"},
        )

    tools = []
    url = _server_url(data)
    index = 0

    for path, path_item in paths.items():
        if not isinstance(path_item, dict):
            raise OpenApiImportError(
                "OPENAPI_INVALID_SPEC",
                "OpenAPI path item must be an object.",
                {"field": f"paths.{path}"},
            )
        for method, api_information in path_item.items():
            if not isinstance(api_information, dict):
                raise OpenApiImportError(
                    "OPENAPI_INVALID_SPEC",
                    "OpenAPI operation must be an object.",
                    {"field": f"paths.{path}.{method}"},
                )

            index += 1
            params = []

            for param in api_information.get("parameters", []):
                schema = _resolve_schema(param.get("schema", {}), schemas)
                params.append(Parameter(
                    name=param.get("name", ""),
                    type=_schema_type(schema),
                    description=schema.get("description", param.get("description", "")),
                    enum=schema.get("enum", []),
                    required=bool(param.get("required", param.get("in") == "path")),
                    format=_schema_format(schema),
                    in_=param.get("in", ""),
                ))

            if "requestBody" in api_information:
                request_body = api_information.get("requestBody") or {}
                request_schema = _request_body_schema(request_body, schemas)
                request_params = request_schema.get("properties", {})
                request_required = set(request_schema.get("required", []))
                for param_name, param_schema in request_params.items():
                    param_schema = _resolve_schema(param_schema, schemas)
                    param_type = _schema_type(param_schema)
                    enum = param_schema.get("enum", [])
                    params.append(Parameter(
                        name=param_name,
                        type=param_type,
                        description=param_schema.get("description", ""),
                        enum=enum,
                        required=param_name in request_required if request_required else bool(request_body.get("required", False)),
                        format="enum" if enum else param_schema.get("format", param_type),
                        in_="requestBody",
                    ))

            name_for_human = (
                api_information.get("summary")
                or api_information.get("operationId")
                or _operation_id_from_path(path)
            )
            tools.append(Tool(
                tool_id=index,
                operationId=_operation_id_from_path(path),
                name_for_human=name_for_human,
                name_for_model="tool" + str(index),
                description=api_information.get("description", ""),
                api_url=url,
                isValidate=not ("查询" in name_for_human or "获取" in name_for_human),
                path=path,
                method=method,
                request_body=params,
            ))

    return tools


def _operation_id_from_path(path):
    operation_parts = path.split("/")
    operation_id = operation_parts[-1]
    for index in range(len(operation_parts)):
        candidate = operation_parts[len(operation_parts) - 1 - index]
        if "{" in candidate and "}" in candidate:
            continue
        operation_id = candidate
        break
    return operation_id


def _server_url(data):
    servers = data.get("servers") or [{}]
    if not isinstance(servers, list) or not servers:
        return ""
    server = servers[0] if isinstance(servers[0], dict) else {}
    return server.get("url", "")


def _request_body_schema(request_body, schemas):
    content = request_body.get("content", {}) if isinstance(request_body, dict) else {}
    media = content.get("application/json") or next(iter(content.values()), {})
    schema = media.get("schema", {}) if isinstance(media, dict) else {}
    return _resolve_schema(schema, schemas)


def _resolve_schema(schema, schemas):
    if not isinstance(schema, dict):
        return {}

    ref = schema.get("$ref")
    if ref:
        name = ref.split("/")[-1]
        resolved = schemas.get(name)
        if not isinstance(resolved, dict):
            raise OpenApiImportError(
                "OPENAPI_INVALID_REF",
                f"OpenAPI schema reference could not be resolved: {ref}",
                {"ref": ref},
            )
        merged = dict(resolved)
        merged.update({key: value for key, value in schema.items() if key != "$ref"})
        return _resolve_schema(merged, schemas)

    for keyword in ("oneOf", "anyOf", "allOf"):
        candidates = schema.get(keyword)
        if isinstance(candidates, list) and candidates:
            resolved = _resolve_schema(candidates[0], schemas)
            merged = dict(schema)
            merged.pop(keyword, None)
            resolved.update({key: value for key, value in merged.items() if key not in resolved})
            return resolved

    if schema.get("type") == "array" and isinstance(schema.get("items"), dict):
        resolved = dict(schema)
        resolved["items"] = _resolve_schema(schema["items"], schemas)
        return resolved

    return schema


def _schema_format(schema):
    schema_type = _schema_type(schema)
    if schema_type == "array":
        item_type = _schema_type(schema.get("items", {}))
        return f"array[{item_type}]"
    return schema.get("format", schema_type)


def _schema_type(schema):
    schema = schema if isinstance(schema, dict) else {}
    if schema.get("type") in {"string", "array", "object"}:
        return schema.get("type")
    return schema.get("format", schema.get("type", "string"))
