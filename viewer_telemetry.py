"""Read-only telemetry with fixed queries and a server-configured data source."""

import logging
import os
import re
from contextlib import closing

import mysql.connector
import pandas as pd
import streamlit as st

METRICS = {
    "voltage": ("virv AS 'Phase R (V)', viyv AS 'Phase Y (V)', vibv AS 'Phase B (V)'"),
    "current": ("viri AS 'Phase R (A)', viyi AS 'Phase Y (A)', vibi AS 'Phase B (A)'"),
    "temperature": "vitemp AS 'Temperature (°C)'",
    "energy": "vienergy AS 'Energy'",
}


def read_telemetry(metric, device):
    columns = METRICS[metric]
    with closing(mysql.connector.connect(
        host=os.environ["BMS_VIEWER_DB_HOST"],
        port=int(os.getenv("BMS_VIEWER_DB_PORT", "3306")),
        user=os.environ["BMS_VIEWER_DB_USER"],
        password=os.environ["BMS_VIEWER_DB_PASSWORD"],
        database=os.environ["BMS_VIEWER_DB_NAME"],
        ssl_ca=os.environ["BMS_VIEWER_DB_CA"],
        ssl_verify_cert=True,
        ssl_verify_identity=True,
        connection_timeout=5,
        read_timeout=10,
    )) as connection, closing(connection.cursor()) as cursor:
        cursor.execute(
            f"SELECT vidatetime AS 'Recorded at', {columns} FROM vinereadings "
            "WHERE vineid = %s ORDER BY vidatetime DESC LIMIT 50",
            (device,),
        )
        frame = pd.DataFrame(cursor.fetchall(), columns=cursor.column_names)
        frame["Recorded at"] = pd.to_datetime(frame["Recorded at"], unit="s", utc=True)
        return frame


def render_viewer():
    st.title("Building telemetry")
    st.caption("Ask for voltage, current, temperature, or energy. Include a device number if needed.")
    question = st.chat_input("Ask about building telemetry", max_chars=400)
    if question:
        metric = re.search(r"\b(voltage|current|temperature|energy)\b", question.lower())
        device = re.search(r"\b(?:device|unit)\s*#?\s*(\d{1,9})\b", question.lower())
        if not metric:
            st.info("Choose voltage, current, temperature, or energy.")
            return
        if not device and re.search(r"\b(?:device|unit)\b", question.lower()):
            st.info("Enter a device number, for example device 2.")
            return
        try:
            frame = read_telemetry(metric[1], int(device[1]) if device else 1)
        except Exception:
            logging.getLogger(__name__).exception("Viewer telemetry query failed")
            st.error("Telemetry is temporarily unavailable.")
            return
        if frame.empty:
            st.info("No readings are available.")
        else:
            st.dataframe(frame, hide_index=True)
