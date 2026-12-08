# ⚡ Building Management System — MCP Multi-Agent Architecture

The Streamlit dashboard requires OpenID Connect and a server-side user allowlist. See the [security walkthrough and defensive assessment](SECURITY_WALKTHROUGH.md) for configuration and verification.

An AI-driven Building Management System (BMS) converted into a **Model Context Protocol (MCP)** multi-agent system. Decoupled agents communicate via standard **JSON-RPC stdio** transport to handle electrical telemetry analytics, thermal safety audits, and OPNsense firewall security.

---

## 🏛️ Architecture Overview


+-----------------------+
                    |   User Prompt (UI)    |
                    +-----------+-----------+
                                |
                                v
                    +-----------------------+
                    |  Master Orchestrator  |
                    |   (orchestrator.py)   |
                    +---+-------+-------+---+
                        |       |       |
     JSON-RPC (stdio)   |       |       |     JSON-RPC (stdio)
+------------------------+       |       +-------------------------+
|                                v                                 |
v                        JSON-RPC (stdio)                          v
+--------------------------+    +---------------------------+    +--------------------------+
|  Voltage Telemetry Agent |    | Current & Thermal Agent   |    | Security & Network Agent |
| (voltage_mcp_server.py)  |    |(current_energy_mcp_server)|    | (security_mcp_server.py) |
+--------------------------+    +---------------------------+    +--------------------------+
| - query_voltage_metrics  |    | - query_current_energy    |    | - inspect_network        |
| - phase_voltage_checks   |    | - thermal_imbalance_check |    | - check_port_risk        |
+--------------------------+    +---------------------------+    | - propose_firewall_rule  |
+--------------------------+

---

## 🤖 Specialized MCP Agents

1. **Security & Network Agent (`security_mcp_server.py`)**
   * Inspects OPNsense firewall configurations, checks risky ports (e.g., 3306, 22, 80), and generates dry-run rule proposals.

2. **Voltage Telemetry Agent (`voltage_mcp_server.py`)**
   * Translates natural language queries into SQL to audit $R/Y/B$ phase voltages (`virv`, `viyv`, `vibv`) and neutral voltage potential (`vinv`).

3. **Current & Thermal Telemetry Agent (`current_energy_mcp_server.py`)**
   * Monitors phase currents (`viri`, `viyi`, `vibi`), current imbalance percentages (`vicurrentimbalance`), panel enclosure thermal levels (`vitemp`), and cumulative energy usage (`vienergy`).

4. **Master Agent Orchestrator (`orchestrator.py`)**
   * Parses combined multi-agent prompts, dispatches RPC calls to the respective agent stdio processes, and aggregates their outputs into a unified response.

## Prompt and execution flow

1. The BMS master prompt in `agent_core.py` classifies the request and delegates only to relevant telemetry, hazard, security, or memory tools.
2. The voltage, current/thermal, and general telemetry specialists use separate role prompts in `llm_engine.py`; these narrow each SQL task while keeping the supplied database schema authoritative.
3. Qwen-generated SQL is validated as read-only and against known tables. If validation fails, Qwen gets one correction attempt; a second failure is reported rather than executed.
4. The response is grounded in tool/query results. Firewall actions are dry-run proposals, not applied changes.

---

## ⚙️ Prerequisites & Environment Setup

### 1. System Dependencies (Ubuntu / Linux)
Install Python 3, virtual environment tools, and system libraries required for local LLM orchestration and database connectivity:

The Building Management apps use both local models together: DeepSeek R1 classifies requests and makes native tool calls, then Qwen 2.5 Coder generates schema-grounded SQL for telemetry tools. The sidebar displays this fixed dual-agent setup instead of offering a single-model choice. Configure the models with `BMS_PLANNER_MODEL` and `BMS_SQL_MODEL`; defaults are `deepseek-r1:8b` and `qwen2.5-coder:7b`. This configuration is BMS-specific; `RAILWAY_chatBot` is unchanged.

```bash
sudo apt update && sudo apt install -y python3 python3-pip python3-venv git curl

# Install Ollama service
curl -fsSL [https://ollama.com/install.sh](https://ollama.com/install.sh) | sh

# Download both models used by the Building Management dual-agent workflow
ollama pull deepseek-r1:8b
ollama pull qwen2.5-coder:7b

# Verify active local models
ollama list
```

For headless BMS/MCP services, set `BMS_PLANNER_MODEL=deepseek-r1:8b` and `BMS_SQL_MODEL=qwen2.5-coder:7b` in the environment (or `.env`). The legacy `BMS_LLM_MODEL` setting is still accepted as a fallback for the SQL model.
