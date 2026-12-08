# Security walkthrough and defensive vulnerability assessment

## What happens when someone uses the bot

1. **Sign-in comes first.** Streamlit verifies the user's OpenID Connect identity. The application checks the token's issuer, subject and expiration, then looks up the subject in the server's administrator and viewer allowlists. An account outside both lists is denied.
2. **A viewer can ask for voltage, current, temperature or energy.** For example, `Show voltage for device 2` selects the voltage projection and passes the integer device number as a bound database parameter. The server returns up to 50 readings from a curated MySQL view. Viewers share the device scope granted to that database account.
3. **An administrator gets the operational dashboard.** Schema downloads, SQL logs, saved memory, database controls, firewall inspection and the benchmark workbench are available to this role. The legacy knowledge-base dashboard also requires this role.
4. **The administrator's chat can ask the model to choose a tool.** The server checks the chosen tool against its allowlist. Model-generated SQL arguments are discarded. Shared memory writes are removed from both planner routing and the chat's phrase-triggered path. Existing numeric alias mappings can still be read by the administrator's telemetry tools.
5. **The SQL specialist receives structured data.** The question, schema, recent conversation and any rejected SQL are separate JSON fields under a server-owned instruction. The SQL parser checks the statement immediately before execution. It requires one read-only query, resolves table references including aliases and CTEs, restricts functions and caps the outer result to 500 rows. The bot builds its chat answer from executed tool results and uses a fixed message when there is no usable tool call.

The viewer route never calls Ollama, exposes administrative widgets or accepts arbitrary SQL. That is the main boundary for a user who tries to extract instructions or persuade the bot to expand their permissions. Users can still see and copy information their account is authorized to receive. Keep the repository, model services, internal MCP entry points, logs and deployment artifacts private to protect implementation details.

## Defensive assessment

| Finding | Change | Deployment follow-through |
| --- | --- | --- |
| Dashboard visitors could reach internal exports and administrative functions. | Added OIDC and issuer/subject authorization before rendering either dashboard. | Set the correct issuer and allowlists. Verify all public routes through the deployed reverse proxy. |
| Chat could create persistent shared preferences, and planner-generated prose could reach the browser. | Removed chat-driven memory actions and replaced free-form planner replies with application-owned responses. Viewer telemetry bypasses the model entirely. | Review existing memory and shared bookmarks before opening the admin portal to more operators. |
| Pattern-based SQL checks gave incomplete coverage of query structure. | Parse the MySQL syntax and validate statement type, table scope, functions and result limit. | Grant telemetry accounts only the required read permissions. Set a database-side execution timeout and connection limits. A result limit controls returned rows, while a timeout controls work done by MySQL. |
| Credentials were present in source, tracked Streamlit files and the packaged SQL generator. Database passwords were also written to a local history file. | Cleared the stored defaults and the packaged script, stopped writing DB connection history, and removed default password values from dashboard fields. | Rotate the old Streamlit, MySQL and OPNsense credentials, including any reused credentials. Review Git history, copies, CI logs and backups for exposure. Remove any old `db_history.json` securely after rotation. |
| The firewall API client disabled certificate verification for live requests. | Enabled certificate verification and required HTTPS for live requests. Dry-run remains the default. | Supply the private CA bundle on the server if the firewall certificate uses an internal CA. |

## Configure and start the dashboard

1. Use a supported Python runtime such as Python 3.11. Install the updated requirements with `python -m pip install -r requirements.txt`.
2. Register a single OIDC client with your identity provider. Register `http://localhost:8501/oauth2callback` only for local development and the matching HTTPS callback for deployment.
3. Configure the following with the hosting platform's secrets manager or an untracked Streamlit secrets file outside the repository. The repository's two tracked secrets files contain placeholders. Editing those files can still put secrets into a commit even though the path is now ignored.

   ```toml
   [auth]
   redirect_uri = "http://localhost:8501/oauth2callback"
   cookie_secret = "<unique random secret>"
   client_id = "<OIDC client ID>"
   client_secret = "<OIDC client secret>"
   server_metadata_url = "https://identity.example/.well-known/openid-configuration"
   ```

4. In deployment environment variables or the ignored local `.env`, set `BMS_OIDC_ISSUER` to the exact `iss` value from the provider. Set `BMS_ADMIN_SUBJECTS` and `BMS_VIEWER_SUBJECTS` to space-separated `sub` values from that OIDC client. These are identity-provider IDs. If a subject appears in both lists, administrator access takes precedence.
5. For viewers, create a separate MySQL account with SELECT access only to a curated view named `vinereadings`. Include only approved devices and the columns `vineid`, `vidatetime` (Unix seconds), `virv`, `viyv`, `vibv`, `viri`, `viyi`, `vibi`, `vitemp` and `vienergy`. Set the `BMS_VIEWER_DB_*` values from `.env.example`, including the path to the CA certificate. The configured database hostname must match its certificate. Hosts serving different customer datasets need separate account and data scopes before onboarding those customers.
6. Start the main dashboard with `python -m streamlit run app.py`. For administrator telemetry, configure the separate `DB_*` account and use **Connect to configured database**, or enter credentials in the admin-only connection panel. The OMCS workbench starts in offline mode and can be connected by an administrator as needed.

## What was verified

- Six local regression tests passed for identity authorization, bound telemetry parameters, planner response handling, tool authorization and SQL policy. Run them with `python -m unittest -v test_security_controls`.
- Streamlit UI checks with mocked identities confirmed the sign-in gate, viewer-only telemetry, denial of legacy dashboard access to viewers, and an administrator dashboard with blank password fields.
- Checked that the former firewall credential defaults were absent from changed files and that the packaged SQL generator had an empty password default.
- The changed Python modules passed compilation and the working diff passed whitespace checks.

The assessment covered local source and automated defensive checks. Live OIDC login, database grants, production network exposure and a dependency advisory scan remain unverified. Confirm the deployed role boundaries and validate credentials and grants in staging before exposing the dashboard. The separate railway chatbot retains its own authentication and deployment model. Its tracked credential defaults were sanitized as part of this change, and its login needs new deployment credentials if used.
