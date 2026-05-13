# Setup Instructions

This project needs an **OpenAI API key** to function. The key is not included in the repository — you must supply your own.

## 1. Get an OpenAI API key

1. Go to https://platform.openai.com/api-keys
2. Create a new secret key
3. Copy it (it begins with `sk-...`)

> The middleware uses the OpenAI API for all LLM calls. Usage will be billed against your OpenAI account.

## 2. Configure the middleware

```bash
cd revit-ai-copilot-middleware-api
cp .env.example .env
```

Open `.env` in a text editor and replace the placeholder with your key:

```
OPENAI_API_KEY=sk-your-real-key-here
```

`.env` is gitignored — it will never be committed.

## 3. Install middleware dependencies and run

```bash
# (Optional) create a virtual env
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

The API is now running at `http://127.0.0.1:8000`. You can hit `http://127.0.0.1:8000/docs` to see the OpenAPI UI.

## 4. Install the pyRevit extension

1. Install [pyRevit](https://github.com/eirannejad/pyRevit) if you don't already have it.
2. Copy the entire `revit-ai-copilot-extension/` folder into your pyRevit extensions directory, typically:
   ```
   %APPDATA%\pyRevit\Extensions\
   ```
   The folder should sit alongside any other `*.extension` folders pyRevit recognises.
3. Open Revit. Reload pyRevit (the "Reload" button in the pyRevit ribbon) so it picks up the new extension.
4. A new BIM Copilot button should appear in the pyRevit ribbon.

## 5. Configure the extension (optional)

The extension talks to the middleware at the URL configured in
[`revit-ai-copilot-extension/config.py`](revit-ai-copilot-extension/config.py):

```python
BASE_URL = "http://127.0.0.1:8000"
```

If you run the middleware on a different host or port, update this value before reloading the extension.

## 6. Verify

1. Make sure the middleware is running (`uvicorn ...`).
2. Open a Revit project.
3. Click the BIM Copilot button in the ribbon.
4. Type a simple prompt such as `Create a wall that is 2 meters long on Level 1.` and click "Create and Apply".

If everything is wired up correctly, you'll see the generated code in the log panel and the wall created in your active view.

## Troubleshooting

- **"Connection refused" / no response**: confirm the middleware is running and `BASE_URL` matches.
- **`OPENAI_API_KEY` errors**: double-check `.env` is in `revit-ai-copilot-middleware-api/`, not the project root, and that the value has no surrounding quotes.
- **Extension doesn't appear in Revit**: reload pyRevit and check that the folder structure under `Extensions/` follows the `*.extension/*.tab/*.panel/*.pushbutton/` convention.
- **"Starting a transaction from an external application…" errors**: this is handled automatically by the auto-repair loop; let it retry a few times.

## Notes on secrets

- Never commit `.env`, API keys, or any file containing real credentials.
- The repository's `.gitignore` already excludes `.env`, log directories, virtual envs, and other runtime artefacts.
- If you fork or clone this repo, run `git log -p` once to confirm no secrets were committed historically before pushing it anywhere public.
