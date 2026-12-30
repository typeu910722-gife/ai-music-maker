# 安裝

使用者不必懂這些，由你操作。順序固定：`ai_music.py doctor` 看缺什麼 → `ai_music.py plan 功能` 拿到大小、位置和時間 → 告訴使用者 → 他同意才 `ai_music.py install 功能 --yes`。

| 功能 | 裝什麼 | 套件清單 |
|---|---|---|
| 基本 | numpy、ffmpeg | `pip install -r requirements/base.txt` |
| 對歌詞、輸出 MV、檢查咬字和音準 | skia、faster-whisper 等。第一次使用會再下載約 500 MB 的辨識模型 | `pip install -r requirements/mv.txt` |
| `sing` AI 唱歌、分離人聲 | 獨立環境，Python 3.12 | `requirements/sing.txt` |
| `swap` 免訓練換聲 | 獨立環境，Python 3.11 | `requirements/voice-swap.txt` |
| `2d`、`3d`、`3d-hq` | 見下表 | `requirements/sing.txt`、`requirements/blender.txt` |

- **不會動到使用者原本的 Python**：大型功能都裝在 `~/ai-music/engines/` 裡各自的環境，刪掉資料夾就等於解除安裝。基本和 MV 那兩份請裝在 venv 裡。建議先裝 [uv](https://docs.astral.sh/uv/)，它會自動準備對的 Python 版本。
- **版本固定**：模型在 `scripts/models.lock.json` 釘住版本，下載後驗證檢查碼，不符就刪掉。Blender 用 winget 或 brew 裝時是當時的最新版，`3d-hq` 才是固定版本。PyTorch 依顯示卡選版本，沒有釘死。
- 畫 MV 需要繁體中文字型。Windows 和 Mac 內建就能用，Linux 請裝 Noto CJK；沒有桌面的 Linux 還要 `libegl1`、`libgl1`。

### 2D 或 3D 的程式
由 `ai_music.py engine` 處理，不用自己一個個裝：
```
python scripts/ai_music.py engine ask                 問使用者的問題與選項
python scripts/ai_music.py engine choose 2d           記住選擇，回報缺什麼、多大
python scripts/ai_music.py engine install 2d --yes    使用者同意後才執行
```
| | 抓什麼 | 大小 | 授權 |
|---|---|---|---|
| 2D，已經開著 ComfyUI | Animagine XL 4.0 放進它的 `models/checkpoints`（先設 `COMFYUI_DIR`） | 6.9 GB | Open RAIL++ |
| 2D，沒有 ComfyUI | PyTorch、diffusers、Animagine XL 4.0、SDXL-Lightning、Depth Anything V2 Small、Real-ESRGAN | 約 7.5 GB，加 PyTorch 約 3 GB | Open RAIL++、Apache 2.0、BSD |
| 3D | Blender。Windows 用 winget、Mac 用 brew，都不行就裝 Blender 的 Python 版到獨立資料夾 | 裝好約 1.2 GB | GPL，做出來的影片是使用者自己的 |

- Open RAIL++ 可商用但有使用限制，不能拿來做違法或傷害他人的內容。
- **使用者自己的 ComfyUI 只送工作，不重開、不改設定、不更新。** 它中途關掉時，先問是不是使用者關的。
- 2D 的對嘴和景深用內建繪圖程式補（`ai_music.py anime act`）。只用 ComfyUI、沒裝 PyTorch 時，仍然有眨眼、飄髮和運鏡。
- `ai_music.py comfy animate`（Wan 2.2 讓畫格整張動起來）是**實驗功能**。在 RTX 3070 Laptop 8 GB 上，2 秒的片段跑了 18 分鐘以上還沒完成，所以預設不用。12 GB 以上再試，而且先試一個鏡頭。

### 高畫質 3D（固定角色、`film3d.py`）
`python scripts/ai_music.py engine install 3d-hq --yes`：獨立的 Python 環境，裡面有 Blender 5 模組、OpenCV、OpenEXR，約 1.4 GB。沒有顯示卡時還需要 C 編譯器（Linux：gcc；Mac：`xcode-select --install`）。Windows 有 NVIDIA 顯示卡就不需要。

## 生成有人聲的歌：ACE-Step 1.5（MIT 授權，免費）

**A. 有 NVIDIA 顯示卡（建議）**。官方說明：https://github.com/ace-step/ACE-Step-1.5
- Windows 免安裝包：README 的 Portable Package 有下載連結，解壓縮後執行 `start_api_server.bat`。
- 自己裝：`git clone https://github.com/ACE-Step/ACE-Step-1.5.git`，進資料夾後 `uv sync`，再 `uv run acestep-api`。
- 顯示卡記憶體：最低 4 GB，6 GB 以上可開啟編曲規劃，12 GB 以上可用品質較好的 XL 模型。硬碟約 10 GB。
- 預設網址 `http://127.0.0.1:8001`。不同的話：`python scripts/ai_music.py voice config --song-server 網址`。

**B. 沒有 NVIDIA 顯示卡**：acestep.cpp，CPU、AMD、Mac 都能跑。https://github.com/ServeurpersoCom/acestep.cpp
- 照它的 README 編譯，並下載 4 個 GGUF 模型放進 `models/`：LM、文字編碼器、DiT、VAE。
- 設定環境變數 `ACESTEP_CPP` 指到它的資料夾，模型放別處再設 `ACESTEP_MODELS`。
- 只靠 CPU 時，一首 3 分鐘的歌要幾十分鐘，記憶體建議 16 GB 以上。
- 想要同一條旋律多唱幾版來挑：留著它第一步輸出的計畫檔，用 `ai_music.py sing make --plan 計畫.json --seed 1,2,3`。

## 換成本人的聲音

**人聲分離**：Demucs，跟著 `install sing` 一起裝。程式是 MIT 授權，但作者說明模型權重的授權不明確（訓練資料含研究用途的 MUSDB）。自己聽、試做 demo 沒問題；要正式商業發行，請使用者自行評估，或改用授權明確的分離服務，再用 `ai_music.py demo mix` 混音。

**免訓練換聲（最快，沒有顯示卡也能用）**：Seed-VC。https://github.com/Plachtaa/seed-vc
- `ai_music.py install swap --yes`：約 3 GB，裝在獨立環境。程式是 GPL-3.0，所以另外下載，沒有包進 skill。
- 清唱 1 到 3 分鐘就夠。沒有顯示卡時，3 分鐘的歌大約 20 到 60 分鐘。一句一句換、換完就存，中斷了重跑同一行會接著做。

**訓練與轉換**：Applio（MIT 授權）。https://github.com/IAHispano/Applio
- Windows：下載官方的 Compiled 版解壓縮，或 clone 後執行 `run-applio.bat`，第一次會自動安裝。
- Mac、Linux：執行 `run-applio.sh`。
- 裝好後：`python scripts/ai_music.py voice config --applio Applio資料夾`。放在 `~/Applio` 或 `C:\Applio` 會自動找到。
- 建議 NVIDIA 顯示卡 6 GB 以上。

**沒有顯示卡時的訓練**：Applio 官方 README 有 Google Colab 連結。
1. 先跑 `ai_music.py voice check`，再執行 `python -c "import sys;sys.path.insert(0,'scripts');import voice;print(voice.prepare('暱稱'))"` 取得整理好的資料夾。
2. 告訴使用者：這一步會把他的錄音上傳到他自己的 Google 帳號。他同意才做。
3. 在 Colab 用 40000 Hz、contentvec、rmvpe 訓練，下載 `.pth` 和 `.index`。
4. `python scripts/ai_music.py voice add-model --name 暱稱 --pth 檔案 --index 檔案`

設定要一致：本 skill 轉換時固定用 contentvec 與 rmvpe，在別處訓練時若用不同的 embedder，聲音會壞掉。

## 常見狀況
- **聲音沙啞或破音**：錄音有雜音或爆音。重錄那幾段，比加長訓練有效。
- **高音唱不上去**：唱歌的錄音太少。補錄唱歌 4 和唱歌 9。
- **整首高八度或低八度**：`ai_music.py demo swap ... --pitch 0`，或 12、-12。只用 12 的倍數，因為伴奏的調不會跟著變。
- **人聲太大或太小**：`--vocal-db 1.5` 或 `-1.5`。
- **顯示卡記憶體不足**：`ai_music.py voice train --batch 4`，並先關掉歌曲伺服器。
