# MV 分鏡格式

一個 JSON 檔就是整支 MV。`examples/今晚開拍/storyboard.json` 是短範例，先看它再寫。

```json
{"title":"歌名","synopsis":"一段話故事","duration":184,"audio":"song.wav","lyrics":"lyrics.json",
 "beat":{"bpm":80,"offset":0},
 "cast":{"her":{...}},
 "shots":[{"id":"1","start":0,"scene":"road","note":"畫面說明","cam_note":"鏡頭說明","cam":[{},{"zoom":1.3}],"actors":[]}]}
```
`audio` 和 `lyrics` 是相對於分鏡檔的路徑。`note`、`cam_note` 會印進腳本。第一個鏡頭從 0 開始，每個鏡頭到下一個鏡頭開始為止。

## 三種畫法

同一份分鏡三種都能用，角色設定也共用。`mv.py` 算每個鏡頭時依序找：`clips/鏡號.mp4`（會動的片段）→ `cels/鏡號.png`（2D 畫格）→ 都沒有就用程式畫。

| | 2D 日系動畫 | 3D 動畫 | 程式繪製（備用） |
|---|---|---|---|
| 看起來 | 日本動畫的畫格，人物、光影、背景一體 | 立體公仔風，真的攝影機 | 簡約的向量動畫 |
| 程式 | ComfyUI 或內建繪圖程式 | Blender | 不用裝 |
| 適合 | 臉、情緒、細節多的劇情 | 繞拍、穿過場景、走位多 | 先看節奏、電腦跑不動 |

**先問使用者要 2D 還是 3D**（`ai_music.py engine ask`），不要替他決定。選好後 `ai_music.py engine choose` 和 `install` 會抓對應的程式，`ai_music.py engine draw 分鏡.json` 就用那套來畫。先用程式繪製排好節奏和鏡頭再上正式畫面，最省時間。

### 3D 的步驟
1. `ai_music.py engine draw 分鏡.json --still` 每個鏡頭先出一張 `stills3d/鏡號.png`，打開看構圖。
2. 用分鏡原本的 `scene`、`actors`（姿勢、表情、位置）、`cam` 就會有畫面。只給 3D 用的欄位：
   - `cam3d`：`{"yaw":[-30,40],"pitch":[2,10],"fstop":2.8}`，攝影機繞著主角的水平角度、仰角、背景模糊
   - `opt3d` 場景選項、`scene3d` 換場景、`key_power` 臉部補光、演員的 `y3d` 前後距離（公尺，正的是遠）
3. 構圖對了再 `ai_music.py engine draw 分鏡.json` 算整段，輸出 `clips/`，然後 `ai_music.py mv render`。
4. 每個鏡頭只有一個姿勢和表情（取 `pose`、`face` 的最後一個），要變化就切成兩個鏡頭。要加場景，在 `stage3d.py` 照 `@stage` 的寫法加。

### 日系動畫的步驟
1. `ai_music.py engine install 2d --yes` 下載（先告訴使用者大小）。
2. 每個角色寫 `anime` 特徵，每個鏡頭寫 `anime` 描述，都用英文短詞、逗號分開：
```json
"cast":{"her":{"body":"f","anime":{"child":"black hair, long hair, hime cut, red hair ribbon, mole under eye","adult":"black hair, very long hair, hime cut, blunt bangs, red hair ribbon, mole under eye, dark red eyes, dark red dress, long sleeves"}}}
"shots":[{"id":"16","anime":"holding red umbrella, rain, night city, neon lights, bokeh, upper body, from side","anime_cast":[["her","adult"]],"face_box":[820,250,330,330],"acting":["blink","talk"],"fx":["rain","bloom"],"cel_cam":[{"zoom":1.05},{"zoom":1.2,"x":1000}]}]
```
   角色特徵只寫在 `cast`，程式會自動加進每個鏡頭，臉和造型才會一致。要有 3 個以上明顯特徵。`anime_cast` 寫空陣列就是沒有人的空景。
3. `ai_music.py engine draw 分鏡.json` 畫格。**每張都要打開看**：人數、手指、眼睛、服裝、有沒有多出文字。不對就 `--shots 鏡號 --redo --seed 別的數字`。兩個人同框最容易出錯，盡量用單人鏡頭、背影、剪影或物品特寫帶過。
4. 看著畫格把臉的位置寫進 `face_box`（1920x1080 的 [x,y,寬,高]，從額頭到下巴），眼睛寫進 `eyes`（`[[中心x,y,半寬,半高],[…]]`）。只有臉清楚、正面或微側面的鏡頭才寫。有 `eyes` 就由程式畫閉眼，又快又穩；沒寫會交給模型畫，常常閉不起來。
5. `python scripts/ai_music.py anime act 分鏡.json` 補眨眼、張嘴和景深。
6. **加剪特寫**：把長鏡頭切成兩個，第二個用同一張畫格的局部放大另存成新的 `cels/鏡號.png`（從 4 倍放大的圖裁切才清楚），眼睛、嘴、手、物品都很適合。實測一支 3 分鐘的片從 38 個鏡頭加剪到 53 個，節奏好很多。
7. `ai_music.py mv sheet` 檢查，再 `ai_music.py mv render`。

**讓它像動畫，不像貼圖**：人物、背景、光要畫在同一張裡，不要分開畫再疊。每個鏡頭都要有東西在動（頭髮、雨、光、花瓣）。鏡頭要短，副歌 2 秒左右就換。用 `bloom` 柔光、`speed` 集中線、`hearts` 愛心、`petals` 花瓣。`parallax`（景深強度，預設 0.16）太大邊緣會變形。`wind` 是飄髮強度。

**病嬌角色**：先溫柔再可怕，反差才有感覺。常用詞：`yandere, empty eyes, blush, smile, shaded face, head tilt, hand on own cheek, constricted pupils`。只用在成年角色。

**小孩的鏡頭**：程式會自動加上長袖長褲和健康向的描述，不要拿掉。鏡頭用背影、遠景、物品來帶，不畫戀愛或性感的內容。

## 角色 cast
共用特徵寫外層，`child` 和 `adult` 寫各自的衣服。只要設定不變，每個鏡頭都是同一個人。
```json
"her":{"name":"小晴","note":"設定說明","body":"f","skin":"#f8e4dc","hair":"#1d1626","hairstyle":"long","ribbon":"#d3203a","eyes":"#7a2338","mole":true,"lashes":true,
 "child":{"hair_len":0.75,"top":"#fbfbff","short_sleeve":true,"collar":"#2b3a6b","bow":"#d3203a","bottom":"#2b3a6b","skirt":0.42,"socks":"#ffffff","shoes":"#2a2026","bag":"#c02a3c"},
 "adult":{"hair_len":1.55,"top":"#7c1428","bottom":"#5e0f20","skirt":1.25,"collar":"#1a1420","belt":"#1a1420","legs":"#2a2230","shoes":"#1a1420"}}
```
- 髮型 `hairstyle`：long（齊瀏海長髮，長度用 `hair_len`）、short。`hair_light` 是頭髮反光色。
- 配件：`ribbon` 蝴蝶結、`glasses` 眼鏡、`hat` 帽子（毛帽；`hat_type:"school"` 是學校帽）、`mole` 痣、`bag` 書包（背面看得到）、`umbrella` 傘的顏色
- 衣服：`top` 上衣、`open` 外套裡的內搭色、`collar` 領子、`bow` 領結、`bottom` 下身、`skirt` 裙長（不寫就是褲子）、`legs` 褲子或褲襪色、`belt`、`socks`、`shoes`、`short_sleeve`

## 鏡頭 shots
- **時間** `start`：秒數，或綁歌詞 `"L3"`、`"L3-0.5"`、`"L3+2"`（第 3 句歌詞開始的時間），或綁節拍 `"B9"`（第 9 小節第一拍，要先跑 `beats.py` 並在最外層寫 `"beats":"beats.json"`）
- **運鏡** `cam`：`[起點, 終點]`。`{"x":960,"y":540,"zoom":1.2,"rot":3}`，或鎖定角色的臉 `{"on":"her","zoom":2.5,"dx":0,"dy":40}`。畫面座標是 1920x1080，(960,540) 是正中間。
  - zoom 1 到 1.3 遠景、1.5 到 2.2 中景、2.5 到 3.5 特寫、4.5 以上極近特寫。`dy` 加大，臉就往畫面上方移。
  - `ease`：smooth（預設）、linear、in（越來越快）、out、snap（急推）
  - `shake` 手持晃動（預設 0.35，緊張 1.4）、`dof` 背景模糊（特寫用 3 到 4）、`pulse` 跟著鼓點放大（副歌用 1）
- **進出場** `in`、`out`：fade、black、white、flash、red，或 `["fade",1.5]` 指定秒數
- **特效** `fx`（取代場景預設）、`fx_add`（加上去）：rain dust beams candy petals ash flicker lightning red glitch bloom speed hearts
- **大字** `text`：`[{"s":"片名","y":300,"size":190,"glow":"#d3142c","at":[0.2,1],"vertical":false}]`
- **字幕**：歌詞自動出現在下方，不要就 `"no_lyric":true`

## 演員 actors
```json
{"who":"her","age":"adult","x":960,"y":1000,"h":800,"pose":["stand","reach"],"face":["sad","cry"],"at":[0.3,0.6],"turn":-0.4}
```
- `x`、`y` 是腳的位置，`h` 是身高的像素（小孩約 560，大人約 800）。寫成 `[起,終]` 就會移動，走路加 `"walk":1.2`（跑步 2.5）。
- `pose`、`face` 寫兩個就會在 `at` 這段時間從第一個變成第二個。`at` 是這個鏡頭的 0 到 1。
- `turn`：-1 朝左、0 正面、1 朝右。`"view":"back"` 是背影。
- **姿勢**：stand shy offer（遞東西）phone cling（抱緊）reach back（嚇退）run knees（抱膝坐）sit umbrella desk chin shush（噓）door
- **表情**：neutral shy smile scared blank sad cry angry creepy closed cold shock sing empty
- **道具** `props`：candy、phone、umbrella（姿勢要配 umbrella）
- **其他**：`alpha` 透明度 `[1,0]`、`light` 改光線（`{"silhouette":"#120208"}` 剪影、`rim` 輪廓光、`dark` 壓暗）、`orbit` 繞圈、`noblink` 不眨眼

## 場景 scene 與 opt
| 場景 | 內容 | opt |
|---|---|---|
| classroom | 黃昏教室 | night、desks、desk_at、candy、board 黑板字 |
| corridor | 學校走廊 | horror 惡夢版 |
| road | 夕陽放學路 | |
| city | 雨夜霓虹街 | signs 招牌字、umbrella 地上掉的傘（顏色） |
| bedroom | 夜晚臥室 | lamp 開燈、photos 牆上照片數 |
| underbed | 床底特寫 | |
| door | 公寓門口 | open [0,1] 開門程度；門後的人加 `"layer":"behind"` |
| windows | 公寓外牆 | off [0,1] 熄燈程度 |
| phone | 手機聊天畫面 | title、avatar、msgs、typing、read、dark 深色、bg 背後的模糊畫格（例如 `cels/17.png`）、h、y |
| drawer | 抽屜裡的糖果 | n [1,16] |
| void | 抽象空間 | color：red white black blue |
| musicbox | 音樂盒轉盤 | |
| black | 全黑 | color |

故事需要別的場景（海邊、咖啡廳、舞台…）時，在 `scripts/scenes.py` 照現有寫法加一個 `@scene` 函式：先畫遠景（深度 0.2）、再中景（0.7 到 0.9）、演員、最後前景（1.0），並設定現場光線。角色會自動套用那個光線。

## 檢查清單
- 臉、頭頂沒有被切掉，字幕沒有壓在眼睛或重要物品上
- 相鄰鏡頭的景別不同（遠、中、近交替）
- 坐在桌子後面的人，`y` 要往下調，讓桌子遮住腰
- 每句副歌都有新的畫面，不是同一個鏡頭撐到底
- 最後一個鏡頭留 3 秒以上再淡出
