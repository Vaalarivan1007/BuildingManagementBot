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
