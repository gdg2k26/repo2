# AgentLab

AgentLab is a lightweight agent harness with a terminal chat interface for configurable AI agents, built with Textual
and LangChain. It supports Google Gemini and OpenRouter. Chats are kept in RAM;
agent tools and prompts are configured in `agents/`.

## Requirements

- Python 3.10 or newer
- An API key for the provider used by the selected agent

Get a key from [Google AI Studio](https://aistudio.google.com/apikey) or
[OpenRouter](https://openrouter.ai/keys). Only configure the key for the
provider you plan to use.

## Install

Clone the repository and change into the `agentlab` project directory. Then
create and activate a virtual environment using the command for your OS.

**macOS / Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
```

**Windows PowerShell**

```powershell
py -3 -m venv .venv
.venv\Scripts\Activate.ps1
```

**Windows Command Prompt**

```bat
py -3 -m venv .venv
.venv\Scripts\activate.bat
```

If PowerShell blocks activation, run
`Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser`, then
activate again. Alternatively, use Command Prompt.

With the environment activated, install dependencies and create your local
configuration from the template:

```text
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Copy `.env.example` to `.env` (use `cp .env.example .env` on macOS/Linux,
`copy .env.example .env` in Command Prompt, or `Copy-Item .env.example .env`
in PowerShell). Edit `.env` and set the key for your provider:

```dotenv
GOOGLE_API_KEY=your_google_api_key
OPENROUTER_API_KEY=your_openrouter_api_key
```

Leave the unused key blank. Never commit `.env` or share your API keys.

## Configure and run

The included agents use Gemini by default. To choose another provider/model,
edit `PROVIDER` and `MODEL` in that agent's `agents/<agent>/agent.py`:

- Gemini: `PROVIDER = "gemini"`; set `GOOGLE_API_KEY` in `.env`.
- OpenRouter: `PROVIDER = "openrouter"`; set `OPENROUTER_API_KEY` in `.env`.

Run from the project directory with the environment activated:

```text
python main.py
```

Start a specific agent with `python main.py scout` (replace `scout` with an
agent folder name). Check provider/key setup with `python main.py --check`.
Press `Ctrl+Q` to quit.

## Add tools or agents

- Add a LangChain `@tool` function to an agent's `tools.py`; provide a clear
  docstring and type hints. Tools are discovered automatically.
- Copy `agents/_template/` to `agents/<name>/`, then edit `config.yaml` and
  `tools.py`. Set the provider/model in `agent.py` if needed.
- Switch agents in chat with `/agent <name>`; use `/agent` to list them.

Agent conversation history is temporary and cleared when the app exits or you
use `/clear`. Runtime files in `workspace/` and local environment files are
intentionally excluded from Git.
