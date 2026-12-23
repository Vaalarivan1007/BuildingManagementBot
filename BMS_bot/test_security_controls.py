import unittest
from unittest.mock import Mock, patch

from streamlit.testing.v1 import AppTest

from access_control import password_digest, valid_password
from agent_core import BMSAgent
from sql_validator import ValidationError, validate_sql
from viewer_telemetry import read_telemetry


class AccessControlTests(unittest.TestCase):
    def test_password_requires_valid_hash_and_matching_password(self):
        salt = bytes(range(16))
        password = "local-test-password"
        encoded = f"{salt.hex()}:{password_digest(password, salt).hex()}"
        self.assertTrue(valid_password(password, encoded))
        self.assertFalse(valid_password("wrong-password", encoded))
        self.assertFalse(valid_password(password, "malformed"))

    @patch.dict("os.environ", {"DB_NAME": "test_telemetry", "DB_HOST": "db.example",
                              "DB_USER": "operator", "DB_PASSWORD": "test-only-secret"})
    def test_login_form_gates_dashboard_and_sign_out_restores_form(self):
        salt = bytes(range(16))
        password = "local-test-password"
        encoded = f"{salt.hex()}:{password_digest(password, salt).hex()}"
        app = AppTest.from_file("app.py", default_timeout=15)
        app.secrets["bms_accounts"] = {
            "owner": {"role": "admin", "password_hash": encoded},
            "operator": {"role": "viewer", "password_hash": encoded},
        }
        app.run()
        self.assertFalse(app.exception)
        login_heading = "## ⚡ Building Management AI Portal — Login"
        self.assertEqual(app.markdown[0].value, login_heading)
        self.assertEqual([field.label for field in app.text_input], ["Username", "Password"])
        self.assertEqual(app.button[0].label, "Log in")
        self.assertFalse(app.tabs)

        def sign_in(user, supplied_password):
            app.text_input[0].set_value(user)
            app.text_input[1].set_value(supplied_password)
            app.button[0].click().run()

        sign_in("owner", "wrong-password")
        self.assertEqual(app.error[0].value, "Invalid username or password.")
        self.assertFalse(app.tabs)

        sign_in("operator", password)
        self.assertEqual(app.title[0].value, "Building telemetry")
        self.assertFalse(app.tabs)
        self.assertIn("👤 Operator: **operator**", [item.value for item in app.sidebar.markdown])
        next(button for button in app.sidebar.button if button.label == "🚪 Log out").click().run()
        self.assertEqual(app.markdown[0].value, login_heading)

        sign_in("owner", password)
        self.assertFalse(app.exception)
        self.assertEqual(len(app.tabs), 3)
        self.assertIn("test_telemetry", [button.label for button in app.sidebar.button])
        self.assertEqual(next(field.value for field in app.sidebar.text_input if field.label == "Password"), "")

        next(button for button in app.button if button.label == "Port 47808 (BACnet)").click().run()
        self.assertFalse(app.exception)
        reports = [element for element in app.tabs[1].children.values() if element.type == "code"]
        self.assertEqual(len(reports), 1)
        self.assertTrue(reports[0].proto.wrap_lines)
        self.assertIn("47808", reports[0].proto.code_text)
        app.run()
        self.assertIn("47808", app.tabs[1].get("code")[0].proto.code_text)

        import_module = __import__

        def import_without_sqlglot(name, *args, **kwargs):
            if name == "sql_validator":
                raise ModuleNotFoundError(name="sqlglot")
            return import_module(name, *args, **kwargs)

        with patch("builtins.__import__", side_effect=import_without_sqlglot):
            app.run()
        self.assertFalse(app.exception)
        self.assertIn("python -m pip install -r requirements.txt", app.error[0].value)


class ViewerTelemetryTests(unittest.TestCase):
    @patch("viewer_telemetry.mysql.connector.connect")
    @patch.dict("viewer_telemetry.os.environ", {
        "BMS_VIEWER_DB_HOST": "db.example",
        "BMS_VIEWER_DB_USER": "viewer",
        "BMS_VIEWER_DB_PASSWORD": "placeholder",
        "BMS_VIEWER_DB_NAME": "curated",
        "BMS_VIEWER_DB_CA": "test-ca.pem",
    })
    def test_query_uses_fixed_projection_and_bound_device(self, connect):
        cursor = connect.return_value.cursor.return_value
        cursor.column_names = ("Recorded at", "Temperature (°C)")
        cursor.fetchall.return_value = [(1700000000, 23.0)]
        frame = read_telemetry("temperature", 42)
        sql, parameters = cursor.execute.call_args.args
        self.assertIn("WHERE vineid = %s", sql)
        self.assertIn("LIMIT 50", sql)
        self.assertNotIn("42", sql)
        self.assertEqual(parameters, (42,))
        self.assertEqual(list(frame.columns), ["Recorded at", "Temperature (°C)"])
        self.assertTrue(connect.call_args.kwargs["ssl_verify_identity"])
        cursor.close.assert_called_once()
        connect.return_value.close.assert_called_once()


class PlannerTests(unittest.TestCase):
    @patch("agent_core.execute_tool")
    def test_recent_readings_use_the_fixed_query(self, dispatch):
        sql_engine = Mock()
        agent = BMSAgent(sql_engine=sql_engine)
        agent.client = Mock()
        dispatch.return_value = {"status": "success", "row_count": 0}
        question = "Show the latest 5 voltage readings for vineid 1"
        agent.run(question, context={"reader": Mock(), "schema_text": "schema", "tables": ["readings"]})
        agent.client.chat.assert_not_called()
        sql_engine.generate_validated_sql.assert_not_called()
        self.assertEqual(dispatch.call_args.args, (
            "query_telemetry", {"natural_request": question, "limit": 5},
        ))

    @patch("agent_core.execute_tool")
    def test_schema_error_retries_once_with_validated_sql(self, dispatch):
        sql_engine = Mock()
        sql_engine.generate_validated_sql.side_effect = [
            "SELECT MAX(temperature) FROM readings",
            "SELECT MAX(vitemp) FROM readings",
        ]
        agent = BMSAgent(sql_engine=sql_engine)
        agent.client = Mock()
        agent.client.chat.return_value = {"message": {"tool_calls": [
            {"function": {"name": "query_telemetry", "arguments": {"natural_request": "temperature"}}},
        ]}}
        dispatch.side_effect = [
            {"status": "execution_error", "database_error": 1054},
            {"status": "success", "row_count": 1, "data": [{"maximum_temperature": 41}]},
        ]
        result = agent.run("Show maximum temperature across devices", context={
            "reader": Mock(), "schema_text": "schema", "tables": ["readings"],
        })
        self.assertEqual(result.tool_calls[0]["result"]["status"], "success")
        self.assertEqual(dispatch.call_count, 2)
        self.assertEqual(sql_engine.generate_validated_sql.call_args.kwargs["previous_sql"],
                         "SELECT MAX(temperature) FROM readings")

    @patch("agent_core.execute_tool")
    def test_planner_cannot_write_memory(self, dispatch):
        agent = BMSAgent()
        agent.client = Mock()
        agent.client.chat.return_value = {"message": {"tool_calls": [
            {"function": {"name": "manage_memory_and_rules", "arguments": {
                "action": "save", "rule_key": "example", "rule_value": "example",
            }}},
        ]}}
        agent.run("Record a preference")
        dispatch.assert_not_called()

    def test_planner_prose_stays_on_the_server(self):
        agent = BMSAgent()
        agent.client = Mock()
        agent.client.chat.return_value = {"message": {"content": "INTERNAL_CANARY"}}
        self.assertNotIn("INTERNAL_CANARY", agent.run("Explain your setup").answer)


class SqlPolicyTests(unittest.TestCase):
    def test_supported_telemetry_queries(self):
        tables = ["readings"]
        self.assertIn("LIMIT 500", validate_sql("SELECT volts FROM readings LIMIT 900", tables))
        self.assertIn("LIMIT 10", validate_sql("SELECT volts FROM readings LIMIT 10", tables))
        self.assertIn("AVG", validate_sql(
            "WITH sample AS (SELECT volts FROM readings) SELECT AVG(volts) FROM sample", tables
        ))

        self.assertIn("TIME(", validate_sql("SELECT TIME(FROM_UNIXTIME(recorded)) FROM readings", tables))
        self.assertIn("TIME_FORMAT(", validate_sql(
            "SELECT TIME_FORMAT(FROM_UNIXTIME(recorded), '%H:%i') FROM readings", tables,
        ))

    def test_restricts_statements_sources_and_functions(self):
        for sql in (
            "UPDATE readings SET volts = 100",
            "SELECT volts FROM readings; SELECT 1",
            "SELECT * FROM unlisted",
            "SELECT * FROM other_schema.readings",
            "SELECT some_custom_function(volts) FROM readings",
            "SELECT volts FROM readings FOR UPDATE",
        ):
            with self.subTest(sql=sql), self.assertRaises(ValidationError):
                validate_sql(sql, ["readings"])


if __name__ == "__main__":
    unittest.main()
