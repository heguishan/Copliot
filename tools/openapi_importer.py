from entity import Parameter, Tool


def parse_openapi_tools(data):
    schemas = data["components"]["schemas"]
    tools = []
    url = data["servers"][0]["url"]
    index = 0

    for path, path_item in data["paths"].items():
        for method, api_information in path_item.items():
            index += 1
            params = []

            for param in api_information.get("parameters", []):
                schema = param["schema"]
                params.append(Parameter(
                    name=param["name"],
                    type=_schema_type(schema),
                    description=param["description"],
                    enum=schema.get("enum", []),
                    required=True,
                    in_=param["in"],
                ))

            if "requestBody" in api_information:
                request_body = (
                    api_information["requestBody"]["content"]["application/json"]["schema"]["$ref"]
                    .split("/")[-1]
                )
                request_params = schemas[request_body]["properties"]
                for param_name, param_schema in request_params.items():
                    param_type = _schema_type(param_schema)
                    enum = param_schema.get("enum", [])
                    params.append(Parameter(
                        name=param_name,
                        type=param_type,
                        description=param_schema["description"],
                        enum=enum,
                        required=True,
                        format="enum" if enum else param_schema.get("format", param_type),
                        in_="requestBody",
                    ))

            name_for_human = api_information["summary"]
            tools.append(Tool(
                tool_id=index,
                operationId=_operation_id_from_path(path),
                name_for_human=name_for_human,
                name_for_model="tool" + str(index),
                description=api_information["description"],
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


def _schema_type(schema):
    if schema.get("type") in {"string", "array"}:
        return schema.get("type")
    return schema.get("format", schema.get("type", "string"))
