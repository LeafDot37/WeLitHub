<p align="center">
  <img src="./welithub/static/logo.svg" width="56" alt="WeLitHub Logo" />
</p>

# WeLitHub — Chat-to-Paper Relay Hub & Local Literature Studio

[中文说明 (README_CN.md)](./README_CN.md)

**WeLitHub** is an open-source, self-hosted **Chat Relay Hub + Local MD/PDF Literature Manager** designed for researchers who receive paper recommendations in chat apps (such as WeChat) and want a unified hub to dispatch them to different AI tools (**Antigravity, Claude Code, Codex, DeepSeek, OpenAI, Ollama**), read PDFs with **highlights & margin notes**, co-read with AI, maintain **Markdown notes**, and optionally sync with **Zotero**.

> **Zero-Friction WeChat Direct Forward**: Right inside PC WeChat, select any chat messages, article links, or PDFs -> click **Forward (`转发`)** -> click **Other Apps (`其他应用`)** -> pick **`WeLitHub 文献中转站`**. No manual export or copy-pasting needed — forwarded items appear live in the WebUI Relay Hub!

---

## Screenshots

### 1. Direct WeChat Forward Workflow (`Forward -> Other Apps -> WeLitHub`)
![Direct WeChat Forward Workflow](./docs/images/wechat-share-flow.png)

### 2. Chat Relay Hub (Filter -> Parse -> Dispatch to AI & Vault/Zotero)
![WeLitHub Chat Relay Hub](./docs/images/relay-hub.png)

### 3. Local MD+PDF Literature Vault & 3-Pane HiDPI Reader
![WeLitHub Literature Vault & PDF Reader](./docs/images/vault-reader.png)

---

## Key Features

1. **Chat Relay Hub (中转站)**
   - Accepts **Windows Share Target** forwards directly from WeChat (`转发 -> 其他应用 -> WeLitHub 文献中转站`), drag-and-drop `.zip` / `.txt` / `.md` / `.pdf` files, or pasted chat logs.
   - Filters messages by sender (e.g., advisor name) and extracts arXiv IDs, DOIs, WeChat article paper hints, and attached PDFs.
   - Lets you choose **which AI tool** to forward each item to, attach **custom prompts**, and select **where to save** (`WeLitHub Vault`, `Zotero`, or `Both`), with optional automatic vault ingestion on incoming shares.

2. **Three-Way AI Integration (全能三通)**
   - **OpenAI-Compatible APIs**: DeepSeek, OpenAI, Gemini (OpenAI endpoint), local Ollama, etc.
   - **Local CLI Agents**: Execute local `claude`, `codex`, or custom CLI templates directly from the WebUI.
   - **IDE / Agent MCP + Prompt Queue**: Built-in stdio MCP Server (`python -m welithub.mcp_server`) + REST API (`/docs`) + one-click Prompt Packs for **Antigravity**, **Cursor**, **Claude Code**, etc.

3. **Zotero-Style Local MD+PDF Vault & Reader**
   - **Hierarchical Folder Tree**: Create root/sub-folders, rename, move, delete, and assign papers to multiple folders.
   - **Offline HiDPI PDF.js Reader**: Supersampled 2.25×–3.5× rendering with text selection -> multi-color highlights (`yellow`, `green`, `blue`, `pink`), **margin/side notes**, jump-to-page, and one-click export of highlights into Markdown.
   - **AI Companion Reading**: Chat with any configured AI grounded in the paper's full text, highlights, or selected excerpt, and append replies straight into your Markdown notes.

4. **Optional Zotero 7 Bridge**
   - Recursively import collections/subcollections, PDFs, and notes from a local Zotero data directory (`zotero.sqlite`), or push WeLitHub papers + PDFs + rich-text summary notes into Zotero.

---

## Quick Start & Deployment

### 1. Clone & Install

```bash
git clone https://github.com/LeafDot37/WeLitHub.git
cd WeLitHub
pip install -r requirements.txt
cp config.example.json config.json   # Windows PowerShell: Copy-Item config.example.json config.json
```

> **Tip (Keep Personal Vault Separate from Git)**: Set `"data_dir"` in `config.json` (gitignored) to any external folder on your machine (e.g., `D:\\MyLitVault`) so your personal PDFs and notes stay completely independent from the code repository.

### 2. Enable WeChat Direct Forwarding on Windows (`其他应用 -> WeLitHub 文献中转站`)

Cloning the repository alone does **not** automatically register a Windows Share Target. Complete this one-time Windows setup (takes ~5 seconds):

1. **Prerequisites**:
   - **Windows 10 / 11** with **Developer Mode** enabled (`Settings -> System -> For developers -> Developer Mode`).
   - **.NET 8+ SDK** installed (`dotnet --version` to verify).
2. **Register Share Target (choose either option)**:
   - **Option A (Automatic)**: Simply run `.\start.ps1` below — on first run it checks for `WeLitHub.RelayCollector` and automatically builds & registers it if `.NET 8+` is present.
   - **Option B (Manual)**:
     ```powershell
     powershell -ExecutionPolicy Bypass -File integrations\windows_share_target\register.ps1
     ```
     Confirm the output shows `WeLitHub.RelayCollector ... Status: Ok`.
3. **Use in WeChat PC**:
   - Select messages/links/PDFs -> right-click **Forward (`转发`)** -> click **Other Apps (`其他应用`)** in the top-right of the forward dialog -> pick **`WeLitHub 文献中转站`** (if not shown immediately, click **Choose an app on your PC (`选择电脑中的应用`)**).
   - If the WebUI is running, the payload is posted straight into the Relay Hub (auto-refreshed every 2.5s); otherwise it is queued in `<data_dir>/inbox/` and automatically loaded next time you open the WebUI.

### 3. Run the WebUI

- **Windows (PowerShell)**:
  ```powershell
  .\start.ps1
  ```
- **macOS / Linux**:
  ```bash
  ./start.sh
  ```
- Open `http://127.0.0.1:8765` in your browser. On first startup, WeLitHub seeds 2 public demo papers (*ReAct* & *AgentDojo*) and 1 sample relay task (*ToolEmu*) so you can test every feature immediately. (Set `WELITHUB_NO_DEMO=1` to start empty.)

---

## Connect Antigravity / Claude Code / Cursor via MCP

Add the following to your client's MCP server configuration:

```json
{
  "mcpServers": {
    "welithub": {
      "command": "python",
      "args": ["-m", "welithub.mcp_server"],
      "cwd": "/path/to/WeLitHub"
    }
  }
}
```

Available MCP tools:
- `list_relay_tasks` / `complete_relay_task`
- `list_folders` / `search_papers` / `get_paper_content`
- `add_highlight_note` / `update_markdown_note`

Interactive REST API docs are available at `http://127.0.0.1:8765/docs`.

---

## Running Tests

```bash
pytest -v
```
