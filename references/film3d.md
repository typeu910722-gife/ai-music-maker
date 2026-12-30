# 高畫質 3D MV（film3d.py）

範例分鏡在 `examples/今晚開拍/film.json`，主角用 `ai_music.py character sample --yes` 下載的 CC0 範例歌手。

## 三層做法
1. **底片**：Blender 用光線追蹤把場景算成幾張定點照片（顏色＋距離）。每個鏡頭 1 到 6 張。
2. **運鏡**：`toon.c` 依照距離把底片搬到每一格的攝影機位置，前後景會真的錯開。
3. **演員**：讀 VRM 角色，擺姿勢、對嘴、眨眼，用動畫上色器逐格畫，再加影子、濕地倒影、景深、雨和光暈。

所以沒有顯示卡也做得完：兩核心 CPU、1080p、3 分鐘的片大約 4 小時。有 NVIDIA 顯示卡時改用 `ai_music.py film shoot`，每一格都整張光線追蹤，畫面最真實。

## 需要
- 裝了這些的 Python：`pip install bpy numpy pillow opencv-python-headless OpenEXR`（bpy 要配合它支援的 Python 版本，`ai_music.py engine install 3d-hq` 會處理）
- C 編譯器（gcc 或 clang）。Windows 沒有的話用 `shoot`。
- 嘴型要 `pip install pypinyin`

## 步驟
1. `ai_music.py mv align 人聲.wav 歌詞.txt -o lyrics.json`。先用 demucs 分出人聲再對，準很多。逐句檢查，沒抓到的手動補。
2. 抓節拍：`ai_music.py beats song.wav -o beats.json --bpm 速度`。看它給的 `sections`（段落）和 `cuts`（建議切點），排出鏡頭表。
3. 寫 `film.json`，`ai_music.py film mouth film.json` 算嘴型。
4. **自動檢查構圖**：`ai_music.py film check film.json`，一支片約 1 到 3 分鐘，會列出臉被擋住、頭被切到、太靠邊的鏡頭。前景故意走過的可以不理，其他先改好再往下，省下重算底片的時間。
5. **先試拍**（同時只跑一個大工作，換聲和算圖一起跑會把記憶體吃光）：每個鏡頭 `plates` 設 `[0.6]`，`plates --size 640x360 --samples 4`，再 `draw --still --at .6 --size 960x540`，把全部畫面排成一張表檢查：頭有沒有切到、有沒有東西擋住臉、夠不夠亮。
6. 正式算：`plates --size 1600x900 --samples 6`，再 `draw --size 1920x1080`。中斷了重跑同一行會接著做。
7. **看動態**：每支 `clips/` 至少看開頭、中間、結尾三格。常見毛病：背景有半透明的重影（加底片）、道具擋住臉（移攝影機）、中途失焦。改完只重畫那幾個鏡頭：`plates --shots 11,24 --redo`，再 `draw --shots 11,24 --redo`。
8. 分鏡 JSON 交給 `ai_music.py mv render` 上字幕和音樂（每個鏡頭會自動用 `clips/鏡號.mp4`）。

## film.json
最外層：`title audio duration bpm lyrics actor（角色名字，或 VRM 檔路徑） actor_name（場記板上的名字，可不填） fonts（可不填，會自動找系統中文字型；要指定就寫 [粗體, 圓體]，ttc 用 [路徑, 編號]） exposure haze（遠景霧氣 0 到 1） grade（City Pop 色調 0 到 1） beats（節拍檔） react（跟拍強度） shots`

每個鏡頭：

| 欄位 | 說明 |
|---|---|
| `id`、`start` | 開始秒數；`"L7-.2"`＝第 7 句前 0.2 秒；`"B9"`＝第 9 小節第一拍（要有 `beats`） |
| `move` | 運鏡範本，不用自己算座標，見下面 |
| `cam` | 一個或多個攝影機位置，中間自動補間 |
| `plates` | 底片時間點 0~1，預設 `[0,1]`。繞拍、橫移超過 1 公尺、前景有椅子或燈架時給 5 張以上，不然會有殘影；燈切換的前後各放一張。運鏡的起點和終點一定要有，不然畫面邊緣會露黑 |
| `actor` | 見下表；`{"hide":true}` 代表沒有人 |
| `lights` | `key back fill seat`，數字或 `[[時間,值],…]` |
| `sky` | 0 深夜，1 清晨 |
| `neon` `street` `tl` | 招牌、路燈亮度；紅綠燈 `r y g` |
| `rain` | 0 到 1 |
| `local` | 離開片場時的主光：`{"pos":[x,y,z],"color":"#cfe8ff","k":.5}` |

### 運鏡範本
`"move":"arc"`，或 `{"name":"arc","size":"medium","angle":10,"side":-1,"amount":0.8}`。寫了 `cam` 就以 `cam` 為準。

| 名稱 | 效果 | 適合 |
|---|---|---|
| `push_in` `pull_out` | 慢慢靠近、退開 | 主歌、段落結尾 |
| `arc` | 繞著人轉 | 副歌 |
| `crane_up` `crane_down` | 升降，帶出整個場景 | 副歌第一句、結尾 |
| `truck` | 橫移 | 過門 |
| `dolly_zoom` | 人大小不變、背景壓過來 | 情緒轉折，一支片用一兩次就好 |
| `low` | 低角度仰拍 | 有氣勢的句子 |
| `static` | 幾乎不動 | 重要的歌詞特寫 |

`size`：close、medium、full。`angle` 是從哪個方向拍（0 正面），`side` 填 -1 就反方向，`amount` 是幅度。

### 跟著音樂動
最外層或單一鏡頭寫 `"react":{"light":.5,"neon":.5,"zoom":.5,"shake":.3}`，數字 0 到 1：
- `light` 燈光跟鼓點、`neon` 光暈跟人聲、`zoom` 每下鼓輕推一點、`shake` 重拍晃一下
- 主歌用 0 到 0.3，副歌 0.4 到 0.7。`light` 太強會閃爍，對光敏感的人不舒服，不要超過 0.8

攝影機也能自己寫，兩種寫法：
- 繞著人：`{"orbit":[水平角, 仰角, 距離],"look":"head","off":[0,0,-.1],"lens":55}`，水平角 0 是正面，180 是背面
- 固定點：`{"pos":[x,y,z],"look":[x,y,z] 或 "head","lens":30}`
- 都能加 `fstop`（越小越模糊）、`focus`（`"head"`、`"look"` 或座標）、`roll`

演員：

| 欄位 | 說明 |
|---|---|
| `pose` | 姿勢名稱，或 `[[0,"stand"],[1,"bow"]]`。清單在 `actor3d.py` 的 `POSES` |
| `face` | neutral smile joy sad tender act pain surprise closed half smile_closed |
| `sing` | true 會照歌詞對嘴 |
| `groove` | 跟著拍子搖，0 到 1.3 |
| `loc`、`yaw` | 位置（公尺）和轉向，都能寫成時間表 |
| `walk` | 每秒幾步；`walk_until`、`then` 走到一半停下換姿勢 |

世界座標：演員站原點、面向 -Y；攝影機和觀眾席在 -Y；店面在 +Y。

## 場景
`street3d.py` 是「深夜街角的露天片場」：咖啡店、壁畫鐵捲門、唱片行、霓虹、串燈、盆栽、腳踏車、販賣機、紅綠燈、濕地、燈架、軟燈、攝影機、導演椅、折疊椅、場記板。貼圖都由 `paint2d.py` 畫，沒有用照片，才會像動畫背景。

**背景要有內容**：一整片空牆和純色窗戶會讓畫面看起來敷衍。做新場景時，演員身後 2 到 6 公尺一定要有招牌、櫥窗、植物、燈這類東西，用 `paint2d` 的 `interior`、`window`、`mural`、`album`、`shopfront`、`poster` 畫貼圖最快。

要新場景就照 `corner()` 的寫法另寫一個，回傳同樣的 `S`（裡面要有 `lamps`、`sky` 等可以控制的燈）。

## 角色
任何 VRM 0.x 角色都能用（VRoid Studio 免費做的也可以），先確認授權允許。材質名字含 `METAL` 會畫成金屬，含 `GLASS` 會畫成透明鏡片，適合眼鏡和項鍊。

使用者想要「像自己」的角色時，請他給本人的照片，抓髮型、眼鏡、眉眼、穿著這些一眼認得的特徵，再畫成動畫的比例，不要硬做寫實臉。做好先給他看定裝照，他滿意了再算整支片。照片和模型只放在他自己的資料夾。用 `ai_music.py character new` 建好固定角色後，`film.json` 的 `actor` 直接寫角色名字。片名和角色名字會自動寫在場記板和海報上。
