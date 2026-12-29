# ai-music-maker

![用內附範例算出來的畫面](docs/demo.jpg)

讓 AI 幫你**寫歌、用你自己的聲音唱、再做成 MV**。全部用免費的開源工具，不用訂閱、不用買點數。

跟平常一樣說話就好，例如「幫我寫一首下雨天的歌，用我的聲音唱，做成 3D MV」。

## 能做什麼

- **歌**：原創歌詞和曲，AI 歌手唱，或換成你本人的聲音
- **純音樂**：15 種風格，不用顯示卡，幾秒就好
- **你的聲音**：清唱 1 到 3 分鐘就能換聲；想更像，再錄 15 分鐘做完整訓練
- **MV**：先問你要 2D 還是 3D，再抓對應的免費程式來畫，附歌詞字幕
- **固定歌手**：放進一個 VRM 角色，之後每首歌都是同一張臉、同一個聲音
- **踩點**：自動抓節拍和段落，切鏡頭、燈光、運鏡都跟著音樂

## 安裝

- **Claude Code**

  ```
  git clone https://github.com/typeu910722-gife/ai-music-maker ~/.claude/skills/ai-music-maker
  ```

- **Codex、Cursor、OpenCode、Ollama、NVIDIA NIM 等其他 AI**：看 [references/connect.md](references/connect.md)

需要 Python 3.10 以上：

```
pip install numpy imageio-ffmpeg
```

其他大型工具（唱歌模型、Blender、ComfyUI）等你要用時，AI 會先說要下載多少，你同意才裝。

## 你的電腦能做到什麼程度

| 想做的 | 沒有顯示卡 | NVIDIA 顯示卡 |
|---|---|---|
| 純音樂 | 幾秒 | 幾秒 |
| 有人聲的歌 | 幾十分鐘 | 幾分鐘 |
| 換成你的聲音 | 3 分鐘的歌約 30 到 60 分鐘 | 快很多（未實測） |
| 高畫質 3D MV | 3 分鐘的片約 4 小時（兩核心 CPU） | 可以整格光線追蹤（未實測） |
| 2D 日系動畫 MV | 整支要幾小時 | 一張約 1 分鐘（RTX 3070 Laptop 實測） |

用比較弱的 AI 模型時，有些步驟會被閹割，例如看不懂圖片就沒辦法自己檢查畫面。完整對照在 [references/quality.md](references/quality.md)。

## 聲音的規矩

只能用**你本人的聲音**，或本人親自同意並錄音的聲音。沒有同意聲明，程式不會訓練。錄音、聲音模型和角色都留在你電腦的 `~/ai-music/`，不會進到 skill 資料夾。

## 自己動手試

```
python scripts/music_tools.py --call make_instrumental --args "{\"style\":\"citypop\",\"seconds\":24}"
python scripts/beats.py 歌曲.wav -o beats.json
python scripts/character.py sample --yes
python scripts/film3d.py check examples/今晚開拍/film.json
```

最後一行要用裝了 Blender 模組的 Python，安裝方式：`python scripts/engine.py install 3d-hq --yes`。

## 實測環境

- Linux、Python 3.11 到 3.13、Blender 5.3（Python 模組）、兩核心 CPU
- 2D 出圖另外在 Windows 的 ComfyUI、RTX 3070 Laptop 上跑過
- 高畫質 3D 還沒在 Windows、Mac 和顯示卡上測過，遇到問題歡迎開 Issue

## 授權

**這個專案的程式**：[MIT](LICENSE)。

**會另外下載的工具**各有自己的授權，沒有包在這裡：ACE-Step 1.5（MIT）、Seed-VC（GPL-3.0）、Applio（MIT）、Blender（GPL）、Animagine XL 4.0（Open RAIL++）。Demucs 的模型權重授權不明確，正式商業發行前請自行評估。細節在 [references/setup.md](references/setup.md)。

範例角色是 VRoid Studio 的 Sendagaya Shino（pixiv，CC0），使用時才下載。
