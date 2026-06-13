import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from tools.tool_manager import ToolManager
from tools.openapi_importer import OpenApiImportError


class ToolManagerImportTest(unittest.TestCase):
    def test_upload_file_reads_openapi_json_parses_it_and_inserts_tools(self):
        spec = {
            "servers": [{"url": "https://api.example.com"}],
            "components": {"schemas": {}},
            "paths": {},
        }
        parsed_tools = [Mock(name="parsed-tool")]
        manager = ToolManager.__new__(ToolManager)
        manager.insert_tools = Mock(return_value=parsed_tools)

        with tempfile.TemporaryDirectory() as directory:
            openapi_path = Path(directory) / "openapi.json"
            openapi_path.write_text(json.dumps(spec), encoding="utf-8")

            with patch(
                "tools.tool_manager.parse_openapi_tools",
                return_value=parsed_tools,
            ) as parse_openapi_tools:
                result = manager.upload_file(str(openapi_path))

        parse_openapi_tools.assert_called_once_with(spec)
        manager.insert_tools.assert_called_once_with(parsed_tools)
        self.assertEqual(result, parsed_tools)

    def test_upload_file_invalid_json_raises_openapi_import_error(self):
        manager = ToolManager.__new__(ToolManager)

        with tempfile.TemporaryDirectory() as directory:
            openapi_path = Path(directory) / "openapi.json"
            openapi_path.write_text("{not-json", encoding="utf-8")

            with self.assertRaises(OpenApiImportError) as caught:
                manager.upload_file(str(openapi_path))

        self.assertEqual(caught.exception.code, "OPENAPI_INVALID_JSON")
        self.assertIn("filename", caught.exception.details)


if __name__ == "__main__":
    unittest.main()
