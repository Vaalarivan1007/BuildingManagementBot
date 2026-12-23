# Chakra Management Bot

- [Building Management Bot](BMS_bot/README.md)
- [BMS security and account setup](BMS_bot/SECURITY_WALKTHROUGH.md)
- [Railway Chatbot](RAILWAY_chatBot/README.md)

Run the Building Management dashboard from the repository root with these commands:

```powershell
cd BMS_bot
python -m streamlit run app.py
```

Configure accounts before starting the dashboard. If a hosted service uses this repository, set its working directory to `BMS_bot` and use `app.py` as the entry point.

On the BMS server, run these commands from your SSH login directory. Activate the virtual environment next to `BMS_bot` after changing directories.

```bash
cd -P bms
source ../venv/bin/activate
streamlit run app.py
```

For a fresh environment or a dependency error, run `python -m pip install -r requirements.txt` with that environment active before starting Streamlit. Press **Ctrl+C** in the same terminal to stop the app.
