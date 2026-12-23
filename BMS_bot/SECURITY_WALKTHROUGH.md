# Security walkthrough and defensive vulnerability assessment

## What happens when someone uses the bot

1. **Sign-in comes first.** Each new Streamlit session opens a username and password form. The server checks the password against the account's salted hash and loads its administrator or viewer role. Sign-out clears the session. Sessions expire after eight hours or when the account or password hash is removed or changed.
2. **A viewer can ask for voltage, current, temperature or energy.** For example, `Show voltage for device 2` selects the voltage projection and passes the integer device number as a bound database parameter. The server returns up to 50 readings from a curated MySQL view. Viewers share the device scope granted to that database account.
3. **An administrator gets the operational dashboard.** Schema downloads, SQL logs, saved memory, database controls, firewall inspection and the benchmark workbench are available to this role. The legacy knowledge-base dashboard also requires this role.
4. **The administrator's chat can ask the model to choose a tool.** The server checks the chosen tool against its allowlist. Model-generated SQL arguments are discarded. Shared memory writes are removed from both planner routing and the chat's phrase-triggered path. Existing numeric alias mappings can still be read by the administrator's telemetry tools.
5. **The SQL specialist receives structured data.** The question, schema, recent conversation and any rejected SQL are separate JSON fields under a server-owned instruction. The SQL parser checks the statement immediately before execution. It requires one read-only query, resolves table references including aliases and CTEs, restricts functions and caps the outer result to 500 rows. The bot builds its chat answer from executed tool results and uses a fixed message when there is no usable tool call.

The viewer route never calls Ollama, exposes administrative widgets or accepts arbitrary SQL. That is the main boundary for a user who tries to extract instructions or persuade the bot to expand their permissions. Users can still see and copy information their account is authorized to receive. Keep the repository, model services, internal MCP entry points, logs and deployment artifacts private to protect implementation details.

## Defensive assessment

| Finding | Change | Deployment follow-through |
| --- | --- | --- |
| Dashboard visitors could reach internal exports and administrative functions. | Added password verification and server-side roles before rendering either dashboard. | Set up the accounts in deployment secrets. Verify all public routes through the deployed reverse proxy. |
| Chat could create persistent shared preferences, and planner-generated prose could reach the browser. | Removed chat-driven memory actions and replaced free-form planner replies with application-owned responses. Viewer telemetry bypasses the model entirely. | Review existing memory and shared bookmarks before opening the admin portal to more operators. |
| Pattern-based SQL checks gave incomplete coverage of query structure. | Parse the MySQL syntax and validate statement type, table scope, functions and result limit. | Grant telemetry accounts only the required read permissions. Set a database-side execution timeout and connection limits. A result limit controls returned rows, while a timeout controls work done by MySQL. |
| Credentials were present in source, tracked Streamlit files and the packaged SQL generator. Database passwords were also written to a local history file. | Cleared the stored defaults and the packaged script, stopped writing DB connection history, and removed default password values from dashboard fields. | Rotate the old Streamlit, MySQL and OPNsense credentials, including any reused credentials. Review Git history, copies, CI logs and backups for exposure. Remove any old `db_history.json` securely after rotation. |
| The firewall API client disabled certificate verification for live requests. | Enabled certificate verification and required HTTPS for live requests. Dry-run remains the default. | Supply the private CA bundle on the server if the firewall certificate uses an internal CA. |

## Configure and start the dashboard

1. Change into `BMS_bot` from the repository root. Run the commands below from that folder so Streamlit uses the BMS configuration and the app finds its local data. Use a supported Python runtime such as Python 3.11 and install the requirements with `python -m pip install -r requirements.txt`.
2. Run `python access_control.py` once for each account. Enter a unique password at the hidden prompts and copy the printed hash. The hash uses PBKDF2-HMAC-SHA256 with a random salt and 600,000 iterations. [OWASP Password Storage Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html)
3. Add the accounts in your host's Streamlit secrets settings. For local development, use your user-level `.streamlit/secrets.toml` outside the repository. Keep the repository's tracked secrets files as placeholders.

   ```toml
   [bms_accounts.owner]
   role = "admin"
   password_hash = "<hash from python access_control.py>"

   [bms_accounts.operator]
   role = "viewer"
   password_hash = "<hash from a separate password>"
   ```

4. Restart the Streamlit service after configuring the accounts. Use HTTPS for deployed sign-in. The app limits sign-in submissions per server process. If the app is publicly exposed or uses multiple workers, also rate-limit requests at the hosting layer.
5. For viewers, create a separate MySQL account with SELECT access only to a curated view named `vinereadings`. Include only approved devices and the columns `vineid`, `vidatetime` (Unix seconds), `virv`, `viyv`, `vibv`, `viri`, `viyi`, `vibi`, `vitemp` and `vienergy`. Set the `BMS_VIEWER_DB_*` values from `.env.example`, including the path to the CA certificate. The configured database hostname must match its certificate. Hosts serving different customer datasets need separate account and data scopes before onboarding those customers.
6. Start the main dashboard with `python -m streamlit run app.py`. For administrator telemetry, configure the separate `DB_*` account and select its database name under **Frequently Used Databases**, or enter credentials in the admin-only connection panel. The OMCS workbench starts in offline mode and can be connected by an administrator as needed.

## What was verified

- Seven local regressions passed for the login form, password verification, bound telemetry parameters, planner response handling, tool authorization and SQL policy. Run them with `python -m unittest -v test_security_controls`.
- Streamlit UI checks with temporary test accounts confirmed the sign-in form, rejection of a wrong password, viewer-only telemetry, sign-out, and administrator dashboard access.
- Checked that the former firewall credential defaults were absent from changed files and that the packaged SQL generator had an empty password default.
- The changed Python modules passed compilation and the working diff passed whitespace checks.

The assessment covered local source and automated defensive checks. Production sign-in, database grants, network exposure and a dependency advisory scan remain unverified. Confirm the deployed role boundaries and validate credentials and grants in staging before exposing the dashboard. The separate railway chatbot retains its own authentication and deployment model. Its tracked credential defaults were sanitized as part of this change, and its login needs new deployment credentials if used.
