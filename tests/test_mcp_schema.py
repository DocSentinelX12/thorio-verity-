import unittest

from verity_engine.mcp_schema import validate_tool_arguments


class MCPToolSchemaTests(unittest.TestCase):
    def test_validates_common_object_schema(self):
        schema = {
            "type": "object",
            "required": ["query", "limit"],
            "properties": {
                "query": {"type": "string", "minLength": 1, "maxLength": 40},
                "limit": {"type": "integer", "minimum": 1, "maximum": 10},
            },
            "additionalProperties": False,
        }
        result = validate_tool_arguments(schema, {"query": "status", "limit": 3})
        self.assertTrue(result["valid"])
        self.assertTrue(result["complete"])
        self.assertEqual(result["errors"], [])

    def test_rejects_missing_required_property(self):
        schema = {
            "type": "object",
            "required": ["query"],
            "properties": {"query": {"type": "string"}},
        }
        result = validate_tool_arguments(schema, {})
        self.assertFalse(result["valid"])
        self.assertIn("required", result["errors"][0]["keyword"])

    def test_rejects_wrong_type_and_extra_properties(self):
        schema = {
            "type": "object",
            "properties": {"count": {"type": "integer"}},
            "additionalProperties": False,
        }
        result = validate_tool_arguments(schema, {"count": True, "admin": True})
        self.assertFalse(result["valid"])
        self.assertGreaterEqual(len(result["errors"]), 2)

    def test_validates_nested_arrays_and_enums(self):
        schema = {
            "type": "object",
            "properties": {
                "mode": {"enum": ["safe", "dry-run"]},
                "items": {
                    "type": "array",
                    "minItems": 1,
                    "items": {"type": "string"},
                },
            },
        }
        good = validate_tool_arguments(schema, {"mode": "safe", "items": ["one"]})
        bad = validate_tool_arguments(schema, {"mode": "live", "items": [1]})
        self.assertTrue(good["valid"])
        self.assertFalse(bad["valid"])

    def test_reports_unsupported_constraints_as_indeterminate(self):
        schema = {
            "type": "object",
            "properties": {"name": {"type": "string", "pattern": "^[a-z]+$"}},
        }
        result = validate_tool_arguments(schema, {"name": "valid"})
        self.assertIsNone(result["valid"])
        self.assertFalse(result["complete"])
        self.assertIn("pattern", result["unsupported_keywords"])

    def test_rejects_malformed_schema(self):
        result = validate_tool_arguments({"type": "object", "required": "name"}, {})
        self.assertFalse(result["valid"])
        self.assertFalse(result["complete"])

    def test_enforces_depth_and_node_limits(self):
        schema = {"type": "string"}
        value = "x"
        for _ in range(40):
            schema = {"type": "object", "properties": {"a": schema}}
            value = {"a": value}
        result = validate_tool_arguments(schema, value)
        self.assertFalse(result["valid"])
        self.assertFalse(result["complete"])


if __name__ == "__main__":
    unittest.main()
