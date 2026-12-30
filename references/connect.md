# 接到各種 AI

把 `路徑` 換成 `scripts/music_tools.py` 的完整路徑。Windows 路徑的 `\` 在 JSON 裡要寫成 `\\`。

## 支援 MCP 的 AI
**Claude 桌面版、Cursor、多數 MCP 工具**
```json
{"mcpServers": {"music": {"command": "python", "args": ["路徑"]}}}
```
**Claude Code**：`claude mcp add music -- python 路徑`

**Codex**（`~/.codex/config.toml`）
```toml
[mcp_servers.music]
command = "python"
args = ["路徑"]
```
**OpenCode**（`opencode.json`）
```json
{"mcp": {"music": {"type": "local", "command": ["python", "路徑"], "enabled": true}}}
```

## 先分清楚：本機還是雲端
| AI | 歌詞、故事、工具結果會去哪裡 |
|---|---|
| Ollama 或其他在自己電腦跑的模型 | 不離開電腦 |
| Claude、Codex、Cursor、NVIDIA NIM 等雲端服務 | 傳到那家公司，依他們的隱私條款 |

不管用哪一種，**錄音檔和聲音模型都不會上傳**，AI 只看得到檔案路徑和檢查結果。`COMFYUI_URL` 設成別台主機時，分鏡描述和圖片會傳過去，程式會先擋下來，使用者同意後設定 `COMFYUI_REMOTE_OK=1` 才會送。接雲端服務前，先把這件事告訴使用者。

## 只支援函式呼叫的 AI（NVIDIA NIM、Ollama、其他 OpenAI 相容服務）
1. `python music_tools.py --schema` 印出 `tools`，放進聊天請求。
2. 模型回傳 `tool_calls` 時，把 arguments 存成檔案，執行 `python music_tools.py --call 工具名 --args-file 檔案.json`，再把印出的 JSON 當成 `role: tool` 的內容送回去。
3. 用這種方式呼叫時，長工作會等到做完才回傳，請把逾時設長一點。

## 自己的程式（例如自製的 AI 工作室）
Python 可以直接 `import music_tools`，然後 `music_tools.call("make_instrumental", {"style": "lofi"}, wait=True)`。其他語言用上面的 `--call`。

## 工具一覽
check_setup、make_instrumental、render_score、record_voice、check_voice、train_voice、make_song_demo、character、character_voice、swap_voice、find_beats、align_lyrics、mv_check、mv_render、job_status
