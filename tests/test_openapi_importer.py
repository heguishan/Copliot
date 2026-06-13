import unittest

from tools.openapi_importer import OpenApiImportError, parse_openapi_tools


class OpenApiImporterTest(unittest.TestCase):
    def test_parse_openapi_tools_builds_tools_from_parameters_and_request_body(self):
        spec = {
            "servers": [{"url": "https://api.example.com"}],
            "components": {
                "schemas": {
                    "CreatePaperRequest": {
                        "properties": {
                            "title": {
                                "type": "string",
                                "description": "Paper title",
                            },
                            "mode": {
                                "type": "string",
                                "description": "Search mode",
                                "enum": ["quick", "deep"],
                            },
                            "published_at": {
                                "type": "string",
                                "format": "date-time",
                                "description": "Publication time",
                            },
                        }
                    }
                }
            },
            "paths": {
                "/papers/{paper_id}/summaries": {
                    "post": {
                        "summary": "Create summary",
                        "description": "Create a summary for one paper",
                        "parameters": [
                            {
                                "name": "paper_id",
                                "in": "path",
                                "description": "Paper id",
                                "schema": {"type": "integer", "format": "int64"},
                            },
                            {
                                "name": "include_refs",
                                "in": "query",
                                "description": "Include references",
                                "schema": {"type": "boolean"},
                            },
                        ],
                        "requestBody": {
                            "content": {
                                "application/json": {
                                    "schema": {
                                        "$ref": "#/components/schemas/CreatePaperRequest"
                                    }
                                }
                            }
                        },
                    }
                }
            },
        }

        tools = parse_openapi_tools(spec)

        self.assertEqual(len(tools), 1)
        tool = tools[0]
        self.assertEqual(tool.tool_id, 1)
        self.assertEqual(tool.operationId, "summaries")
        self.assertEqual(tool.name_for_human, "Create summary")
        self.assertEqual(tool.name_for_model, "tool1")
        self.assertEqual(tool.description, "Create a summary for one paper")
        self.assertEqual(tool.api_url, "https://api.example.com")
        self.assertEqual(tool.path, "/papers/{paper_id}/summaries")
        self.assertEqual(tool.method, "post")
        self.assertTrue(tool.isValidate)

        params = {param.name: param for param in tool.request_body}
        self.assertEqual(params["paper_id"].type, "int64")
        self.assertEqual(params["paper_id"].in_, "path")
        self.assertTrue(params["paper_id"].required)
        self.assertEqual(params["include_refs"].type, "boolean")
        self.assertEqual(params["include_refs"].in_, "query")
        self.assertEqual(params["title"].type, "string")
        self.assertEqual(params["title"].format, "string")
        self.assertEqual(params["title"].in_, "requestBody")
        self.assertEqual(params["mode"].enum, ["quick", "deep"])
        self.assertEqual(params["mode"].format, "enum")
        self.assertEqual(params["published_at"].type, "string")
        self.assertEqual(params["published_at"].format, "date-time")

    def test_parse_openapi_tools_uses_nearest_non_parameter_path_segment(self):
        spec = {
            "servers": [{"url": "https://api.example.com"}],
            "components": {"schemas": {}},
            "paths": {
                "/datasets/{dataset_id}": {
                    "get": {
                        "summary": "获取数据集",
                        "description": "Return one dataset",
                    }
                }
            },
        }

        tools = parse_openapi_tools(spec)

        self.assertEqual(tools[0].operationId, "datasets")
        self.assertFalse(tools[0].isValidate)

    def test_parse_openapi_tools_handles_optional_fields_safely(self):
        spec = {
            "servers": [{"url": "https://api.example.com"}],
            "paths": {
                "/notes/{note_id}": {
                    "post": {
                        "summary": "Create note",
                        "parameters": [
                            {
                                "name": "note_id",
                                "in": "path",
                                "schema": {"type": "string"},
                            }
                        ],
                        "requestBody": {
                            "required": False,
                            "content": {
                                "application/json": {
                                    "schema": {
                                        "type": "object",
                                        "properties": {
                                            "title": {"type": "string"},
                                            "tags": {
                                                "type": "array",
                                                "items": {"type": "string"},
                                            },
                                        },
                                    }
                                }
                            },
                        },
                    }
                }
            },
        }

        tools = parse_openapi_tools(spec)

        self.assertEqual(tools[0].description, "")
        params = {param.name: param for param in tools[0].request_body}
        self.assertEqual(params["note_id"].description, "")
        self.assertFalse(params["title"].required)
        self.assertEqual(params["title"].description, "")
        self.assertEqual(params["tags"].type, "array")

    def test_parse_openapi_tools_handles_ref_and_composed_schemas(self):
        spec = {
            "servers": [{"url": "https://api.example.com"}],
            "components": {
                "schemas": {
                    "CreateItem": {
                        "required": ["title"],
                        "properties": {
                            "title": {
                                "$ref": "#/components/schemas/TitleValue",
                            },
                            "priority": {
                                "oneOf": [
                                    {"type": "integer", "format": "int32"},
                                    {"type": "string"},
                                ]
                            },
                            "metadata": {
                                "allOf": [
                                    {"type": "object"},
                                    {"type": "object"},
                                ]
                            },
                            "aliases": {
                                "anyOf": [
                                    {
                                        "type": "array",
                                        "items": {"type": "string"},
                                    }
                                ]
                            },
                        },
                    },
                    "TitleValue": {
                        "type": "string",
                        "description": "Resolved title",
                    },
                }
            },
            "paths": {
                "/items": {
                    "post": {
                        "summary": "Create item",
                        "description": "Create item",
                        "requestBody": {
                            "content": {
                                "application/json": {
                                    "schema": {"$ref": "#/components/schemas/CreateItem"}
                                }
                            }
                        },
                    }
                }
            },
        }

        tools = parse_openapi_tools(spec)

        params = {param.name: param for param in tools[0].request_body}
        self.assertEqual(params["title"].type, "string")
        self.assertEqual(params["title"].description, "Resolved title")
        self.assertTrue(params["title"].required)
        self.assertEqual(params["priority"].type, "int32")
        self.assertEqual(params["metadata"].type, "object")
        self.assertEqual(params["aliases"].type, "array")

    def test_parse_openapi_tools_invalid_spec_raises_structured_error(self):
        with self.assertRaises(OpenApiImportError) as caught:
            parse_openapi_tools({"servers": [{"url": "https://api.example.com"}]})

        self.assertEqual(caught.exception.code, "OPENAPI_INVALID_SPEC")
        self.assertIn("paths", caught.exception.message)
        self.assertEqual(caught.exception.details["field"], "paths")


if __name__ == "__main__":
    unittest.main()
