<p align="center">
  <img src="./welithub/static/logo.svg" width="56" alt="WeLitHub Logo" />
</p>

# WeLitHub — 聊天论文中转站与本地文献精读工作台

[English README](./README.md)

**WeLitHub** 是一个开箱即用的开源本地文献中转与精读工具。你可以把微信群里导师/同学转发的论文、小程序链接、`.zip` 聊天记录包先统一转发到 **WeLitHub WebUI 中转站**，在中转站里自由选择要分发的 **AI 工具**（**Antigravity / Claude Code / Codex / DeepSeek / OpenAI / Ollama**）、附加自定义提示词，并选择保存到 **自建 MD+PDF 仓库** 或 **Zotero 本地库**。

同时，WeLitHub 内置了仿 Zotero 文件夹结构的 **MD+PDF 文献管理与精读工作台**，支持 **HiDPI 高清 PDF 划词多色高亮、旁侧批注（Margin Notes）、Markdown 笔记实时预览与编辑、AI 伴读**，并向各类 AI 工具开放标准 **REST API + MCP Server 接口**。

> **微信聊天直接一键转发（无需手动导出文件或复制链接）**：在 PC 端微信中选中聊天记录、小程序/公众号链接或 PDF 文件 -> 点击 **「转发」** -> 在转发弹窗点击 **「其他应用」** -> 选择 **「`WeLitHub 文献中转站`」**，即可直接将内容送入 WebUI 中转站并自动实时刷新显示！

---

## 界面与工作流实例

### 1. 微信聊天直接转发实例（转发 -> 其他应用 -> WeLitHub 文献中转站）
![微信聊天一键转发至 WeLitHub 工作流](./docs/images/wechat-share-flow.png)

### 2. 聊天文献中转站（实时入站 -> 过滤解析 -> 按条分发 AI 与保存目标）
![WeLitHub 中转站](./docs/images/relay-hub.png)

### 3. 自建 MD + PDF 文献库与三栏精读工作台（HiDPI PDF 渲染 + 高亮批注 + Markdown 笔记）
![WeLitHub 文献库与精读](./docs/images/vault-reader.png)

---

## 核心功能

1. **微信 / 聊天中转站（Chat Relay Hub）**
   - **一键直达**：配合内置 Windows Share Target 接收器，在微信点 **「转发」->「其他应用」->「WeLitHub 文献中转站」**，聊天记录 `.zip` 包、链接与 PDF 直接进入 WebUI 队列。
   - **智能解析与过滤**：支持按发送人（如导师姓名）过滤消息，自动提取 arXiv ID、DOI、微信公众号内嵌论文线索及群内直接发送的 PDF 文件。
   - **灵活分发与可选自动入库**：每条文献可单独选择目标 **AI 工具**、附加提示词、以及保存位置（**WeLitHub 仓库** / **Zotero** / **两者同时保存**）；支持在设置中开启「收到外部转发时自动存入默认文献库」。

2. **AI 工具「全能三通」接入**
   - **直连 API 通道**：支持 DeepSeek、OpenAI、Gemini 兼容接口、本地 Ollama 等任意 OpenAI 格式 API。
   - **本机 CLI 通道**：支持直接调用本机安装的 `claude`（Claude Code）、`codex` 或自定义 CLI 命令。
   - **IDE / Agent 开放接口（MCP + REST）**：内置标准 stdio MCP Server（`python -m welithub.mcp_server`）和 `/docs` OpenAPI 接口，Antigravity / Cursor / Claude Code 可直接拉取中转队列、读取 PDF 正文与高亮、写入 Markdown 笔记。

3. **自建 MD + PDF 文献库与精读空间**
   - **仿 Zotero 多级文件夹**：支持新建根/子文件夹、重命名、移动、删除、搜索以及一篇文献挂载多个文件夹。
   - **离线 HiDPI PDF 精读（内置 PDF.js）**：2.25×~3.5× 高分屏超采样渲染，支持**划词四色高亮、旁侧批注卡片、点击批注跳转对应页码**，并可一键将全部高亮与批注汇总插入 Markdown 笔记。
   - **AI 带着读论文（伴读面板）**：选择上下文范围（全文+高亮 / 仅高亮批注 / 当前选中片段）向 AI 提问，回答可一键插入右侧 Markdown 笔记。

4. **可选 Zotero 7 联动**
   - 在「配置与接口」填写本地 Zotero 数据目录（含 `zotero.sqlite` 的文件夹）后，可按集合递归导入文献、子文件夹、PDF 与笔记，也可将 WeLitHub 中的文献、PDF 与 Markdown 总结推送写入 Zotero（写入前自动检测 Zotero 是否关闭并备份数据库）。

---

## 快速开始与部署说明

### 1. 克隆项目并安装 Python 依赖

```powershell
git clone https://github.com/LeafDot37/WeLitHub.git
cd WeLitHub
pip install -r requirements.txt
Copy-Item config.example.json config.json   # macOS/Linux 用: cp config.example.json config.json
```

> **提示（个人文献库与代码仓库完全独立）**：在已 `.gitignore` 的 `config.json` 中将 `"data_dir"` 指向仓库外的独立目录（例如 `"D:\\MyLitVault"`），即可做到代码仓库干净开源、个人 PDF 与笔记完全本地独立保存。

### 2. 开启「微信转发 → 其他应用 → WeLitHub 文献中转站」（Windows 必看）

仅执行 `git clone` 不会自动向 Windows 系统注册分享接收器，需完成一次本机注册（仅 Windows 端需要，约 5 秒）：

1. **前置条件**：
   - **Windows 10 / 11** 开启 **「开发人员模式」**：打开系统 `设置 -> 系统 -> 开发者选项 -> 开启开发人员模式`。
   - 安装 **.NET 8+ SDK**（用于本地编译轻量转发接收器 `integrations\windows_share_target`；可通过 `dotnet --version` 检查）。
2. **注册接收器（二选一）**：
   - **方式 A（自动注册）**：直接运行下面的 `.\start.ps1`，启动脚本会自动检测并在首次运行时编译注册 `WeLitHub.RelayCollector`。
   - **方式 B（手动单独注册）**：
     ```powershell
     powershell -ExecutionPolicy Bypass -File integrations\windows_share_target\register.ps1
     ```
     看到输出 `WeLitHub.RelayCollector ... Status: Ok` 即表示注册成功。
3. **在 PC 端微信中使用**：
   - 选中群聊消息 / 公众号或小程序链接 / PDF 文件 -> 右键 **「转发」**。
   - 点击转发弹窗右上角的 **「其他应用」** -> 选择 **`WeLitHub 文献中转站`**（若首次未直接显示，点击下方的 **「选择电脑中的应用」** 即可看到）。
   - 若 WebUI 正在运行，数据会直达中转队列（页面每 2.5 秒自动轮询刷新）；若 WebUI 未启动，会自动暂存到 `<data_dir>/inbox/`，下次启动 WebUI 时自动导入。

### 3. 启动 WebUI

- **Windows (PowerShell)**：
  ```powershell
  .\start.ps1
  ```
- **macOS / Linux**：
  ```bash
  ./start.sh
  ```
- 浏览器会自动打开 `http://127.0.0.1:8765`。首次启动时会自动初始化 2 篇公开示例论文（*ReAct* 与 *AgentDojo*）及 1 条示例转发任务（*ToolEmu*），方便直接体验 PDF 高亮、旁侧批注和 AI 伴读。（如需完全空白启动，可设置环境变量 `WELITHUB_NO_DEMO=1`。）

---

## 接入 Antigravity / Claude Code / Cursor（MCP Server）

将以下配置添加到对应 AI 工具的 MCP 配置中（把 `cwd` 改为你的本地仓库路径）：

```json
{
  "mcpServers": {
    "welithub": {
      "command": "python",
      "args": ["-m", "welithub.mcp_server"],
      "cwd": "C:\\path\\to\\WeLitHub"
    }
  }
}
```

开放的 MCP 工具包括：
- `list_relay_tasks` / `complete_relay_task`（读取和回填中转站待办）
- `list_folders` / `search_papers` / `get_paper_content`（浏览文件夹与阅读全文/高亮）
- `add_highlight_note` / `update_markdown_note`（由 AI 直接添加旁侧批注与更新 Markdown 笔记）

完整 REST API 文档见启动后的 `http://127.0.0.1:8765/docs`。

---

## 运行测试

```bash
pytest -v
```
