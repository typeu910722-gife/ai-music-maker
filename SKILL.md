---
name: ai-music-maker
description: 從零做一首原創歌曲、純音樂或 MV：寫詞曲、AI 演唱或換成使用者本人的聲音、混音成 demo，再做 2D 日系動畫（ComfyUI）或 3D 動畫（Blender）MV。工具全部免費開源，預設在使用者自己的電腦上跑。使用者說「幫我寫歌」「生成歌曲」「用我的聲音唱」「錄 demo」「做配樂」「遊戲音樂」「做 MV」「歌詞影片」時使用。不要用在：聊音樂或推薦歌單、樂理問答、單純剪接轉檔或調音量、找現成歌曲、模仿歌手或用別人的聲音。Use to create original songs, instrumentals, singing with the user's own consented voice, and 2D/3D anime music videos with free tools. Not for discussing or recommending music, plain audio editing or conversion, or imitating other singers.
license: MIT
compatibility: Python 3.10+；純音樂免顯示卡。大型功能各自裝在獨立環境，下載前會先列出大小。
metadata:
  version: 1.1.0
---

# AI 音樂與 MV 製作

用平常說話的方式跟使用者互動，不要丟指令和術語給他。指令都由你執行，他只需要：錄音、聽、看、說喜不喜歡。

**只有一個入口：`python scripts/ai_music.py 功能 …`**，下面簡寫成 `ai_music.py`。`ai_music.py --help` 列出全部功能，每個功能加 `--help` 看參數，結果都是 JSON。`scripts/` 裡其他檔案是內部零件，不用直接執行。需要 Python 3.10 以上，套件清單在 `requirements/`。成品放在使用者的 `~/ai-music/`，可用環境變數 `AI_MUSIC_HOME` 改位置。

## 三個一定要停下來的地方

1. **下載前**：先跑 `ai_music.py plan 功能`，把大小、位置、時間告訴使用者，他同意才 `install … --yes`。
2. **用聲音前**：只能用本人的聲音，要聽得到本人親口說同意。程式會檢查，沒有紀錄就不換聲、不訓練；同意綁定那一支錄音，換檔案要重新同意。`--said` 照他說的填，不能替他填。
3. **做整支 MV 前**：先給使用者聽 30 秒試聽和完整的歌，他說可以才往下做。歌不好聽，MV 做完也是白做。

## 先看使用者要什麼

全程只用免費工具，不要叫使用者訂閱或加值。成品等級看他的顯示卡和你自己的能力，先讀 `references/quality.md`，開始前就說清楚哪些會被閹割。

| 要的東西 | 做法 | 需要顯示卡 |
|---|---|---|
| 配樂、遊戲音樂、片頭（沒人聲） | 走 A | 不用 |
| 有人聲的歌，用 AI 歌手 | 走 C，不填 voice | 建議要，沒有也能慢慢跑 |
| 有人聲的歌，用**本人的聲音** | 走 B 再走 C | 訓練強烈建議要 |
| MV、歌詞影片 | 走 D，先問要 2D 還是 3D | 2D、3D 都建議要，沒有會很慢；簡約動畫不用 |

第一次使用先跑 `ai_music.py doctor`，它會列出這台電腦能做什麼、缺什麼。安裝方法在 `references/setup.md`。

**每首歌先建一份紀錄**：`ai_music.py project new 資料夾 --title 歌名`。每完成一步就 `project log 資料夾 步驟 --file 檔案 --note "用了什麼設定" --tools acestep,demucs`。工作中斷或換一個 AI 接手時，`project show 資料夾` 就知道做到哪。

## A. 純音樂

```
python scripts/ai_music.py music --call make_instrumental --args "{\"style\":\"lofi\",\"seconds\":60}"
```

15 種風格：lofi、pop、cinematic、chiptune、edm、ambient、rock、jazz、citypop、chinese、synthwave、trap、cute、suspense、piano。遊戲循環加 `"loop":true`，並交 WAV 或 OGG，因為 MP3 開頭會多一小段空白，循環時會頓一下。

想要指定旋律，或使用者說「副歌再抓耳一點」時，打開輸出的 `.json` 樂譜直接改，再用 `render_score` 重算。格式在 `references/score.md`。

## B. 錄下並訓練使用者的聲音

1. **說明並取得同意。** 告訴他：錄音和模型只留在他自己的電腦、隨時可以刪。只能錄他本人。錄音頁第一題是同意聲明，沒有這段，程式不會訓練。
   有人要用歌手、名人、朋友或網路上抓來的聲音時，婉拒並改用 AI 歌手。朋友想用自己的聲音，就請朋友本人來錄。
2. **錄音。** `python scripts/ai_music.py voice record --name 暱稱`，會打開只有本機看得到的錄音頁。一共 20 題，約 15 到 20 分鐘，可以分次錄。沒有麥克風就請他用手機錄好，再 `ai_music.py voice import --name 暱稱 檔案`；檔名含「唱」或「歌」的算唱歌，同意聲明的檔名要是「同意」。
3. **檢查。** `ai_music.py voice check --name 暱稱`。至少 5 分鐘有效錄音，10 分鐘以上明顯更像；唱歌至少 2 分鐘，否則高音不穩。`redo` 裡的段落請他重錄，並用白話說明原因。
4. **訓練。** `ai_music.py voice train --name 暱稱`，在背景跑，用 `status` 查。先說需要多久、期間不要關機。沒有 NVIDIA 顯示卡時，走 `references/setup.md` 的 Colab 做法，再 `add-model` 匯入。
5. **試聽。** 訓練好先轉一小段給他聽。不像就補錄唱歌的段落再訓練，這比調參數有效。

要刪掉聲音：`ai_music.py voice delete --name 暱稱 --yes`，先跟使用者確認，因為救不回來。

### 不想等訓練：免訓練換聲

`ai_music.py swap` 只要一小段清唱就能把導唱換成本人的聲音，沒有顯示卡也行：
1. `ai_music.py plan swap` 說明大小，同意後 `ai_music.py install swap --yes`
2. `ai_music.py consent grant 錄音 --name 暱稱 --said "他說的同意句"`，再 `ai_music.py swap ref 錄音 -o 樣本.wav` 挑出最好的一段
3. 用 demucs 把導唱分成人聲和伴奏，`ai_music.py swap convert 人聲.wav 樣本.wav -o 換聲.wav --backing 伴奏.wav`。`--backing` 不要省：它會先把音高鎖到調上再唱，不給的話句尾和轉音會飄
4. `ai_music.py tune polish 換聲.wav 伴奏.wav --like 原導唱人聲.wav -o 修好.wav` 把殘留的偏差收回來，旋律以導唱為準
5. `ai_music.py mix 修好.wav 伴奏.wav --like 原導唱人聲.wav --tempo 速度 -o 歌.wav`。`--like` 也不要省：它會補回換聲缺的 1 到 6 kHz，不然咬字會被伴奏蓋掉

假音很高又虛的地方，用 `--shift "[[開始秒,結束秒,-12]]"` 只把那幾秒降八度，改成真聲。咬字不清楚就換 `--cfg 1.0` 再跑一遍，逐句挑清楚的拼起來。像不像本人要請他自己聽；想更像，再走上面的完整訓練。

## C. 做一首歌

1. **聊故事。** 知道主題、情緒、想唱給誰聽就夠了，不用問一長串。故事已經給了就直接寫。
2. **寫原創歌詞。** 用 `[Verse]` `[Pre-Chorus]` `[Chorus]` `[Bridge]` `[Outro]` 分段。每句 7 到 14 個字、押韻、副歌要重複得起來。3 分鐘的歌約 26 到 32 句。不要改寫現有歌曲，也不要在曲風裡寫歌手名字，用形容的方式代替。
3. **寫曲風**（用英文，模型比較懂）：曲風、情緒、人聲性別與唱法、主要樂器、前奏到尾奏的變化、`polished modern studio production`。
4. **生成。** `python scripts/ai_music.py demo full --title 歌名 --style "..." --lyrics 歌詞.txt --seconds 180 --bpm 90 --key "E minor" --voice 暱稱`。它會生成歌曲、分離人聲、換成本人的聲音、對齊、混音、做母帶。沒有 `--voice` 就是 AI 歌手版。
5. **交件前檢查。** `ai_music.py check 歌.wav --vocal 人聲.wav --backing 伴奏.wav --lyrics lyrics.json`：量響度、破音、咬字、音準，`passed` 是 false 就不要交。同一個問題最多重做 3 次，還是沒過就給使用者聽目前最好的版本，並說清楚哪裡沒過。另外看歌詞有沒有唱錯或漏字（可用 `ai_music.py mv align` 看每句的 `match`，低於 0.5 的要特別聽）、長度、開頭結尾是否完整。不好就換 `--seed` 再生成；生成有運氣成分，做 2 到 4 版挑最好的是正常流程。
   **使用者說喜歡的版本先另存一份，不要在上面硬改。** 把不同版的人聲和伴奏拆開互接、把歌聲做成氣音，聽起來常會走音又怪；要改就整首重新生成一版給他比較。你聽不到聲音，辨識分數高不代表好聽，請使用者用耳朵決定。

6. **給他聽，等他點頭。** `project preview 資料夾 歌.wav` 剪出 30 秒最精彩的段落，連同整首給他。他說可以，才執行 `project approve 資料夾 song --file 歌.wav --words "他說的話"`。沒有這一步，整支 MV 不會開始算。之後歌有改，要再請他聽一次。

已經有一首歌、只想換成本人的聲音：`ai_music.py demo swap 歌曲.wav --title 歌名 --voice 暱稱`。歌曲必須是使用者自己有權利使用的。

交件給：WAV（24-bit，上架用）、MP3（傳給人聽）、`製作資訊.txt`，以及 `project credits` 產生的「出處與授權.md」。提醒他上架時標示使用了 AI。Demucs 的模型權重授權並不明確，要正式商業發行時請告訴他這一點，見 `references/setup.md`。

## 固定歌手（選用）

使用者想要一位每首歌都一樣的歌手時，幫他建一個角色。之後只要是這位歌手的歌，就用同一個模型和同一個聲音，不要重新設計。

1. **模型**：請使用者給一個 VRM 檔（VRoid Studio 可以免費做），先確認授權允許。`python scripts/ai_music.py character new 名字 --model 角色.vrm --look "造型說明"`。還沒有模型時，先告訴使用者要下載約 14 MB 的 CC0 範例角色，同意後 `ai_music.py character sample --yes`。
2. **聲音**：請使用者本人清唱 1 到 3 分鐘，開頭說「我是本人，同意用我的聲音」，再跑 `ai_music.py character voice 名字 錄音檔 --said "他說的同意句"`。
3. **每次開工前**先跑 `ai_music.py character show 名字`：`model_file` 給 MV 用，`voice_ready` 是 true 就直接拿 `voice_file` 換聲，不用再請他錄音。

角色和聲音都存在使用者自己的 `~/ai-music/characters/`。不要把它們複製進 skill 資料夾，不然分享或上傳 skill 時會一起流出去。

## D. 畫 MV

**第一步一定先問：要 2D 還是 3D？** 跑 `python scripts/ai_music.py engine ask`，把問題和兩個選項用白話講給使用者聽，等他選。能用選單就用選單。

- **2D 日系動畫** → 用 ComfyUI（他電腦上有開就直接用）或內建繪圖程式
- **3D 動畫** → 用 Blender。有固定角色或要高畫質時走 `references/film3d.md`（真的街景、有骨架和表情的日系角色）；只是快速看節奏時用 `stage3d.py` 的公仔風

他選完後跑 `ai_music.py engine choose 2d` 或 `choose 3d`：它會記住選擇，回報程式裝好了沒、缺什麼、多大。缺東西時先說要下載多少，他同意才 `ai_music.py engine install … --yes`。已經裝好就直接開始。

使用者想要新場景、舞蹈動作，或要跟開著的 Blender 一起工作時，讀 `references/blender-skills.md`，裡面有可以搭配的開源 skill。

角色設定只寫一次，每個鏡頭都套用同一份，所以主角從頭到尾是同一個人，2D 和 3D 也共用。步驟、格式、場景和表情清單在 `references/mv.md`，動手前先讀。`examples/今晚開拍/` 是一支 24 秒的短範例：`storyboard.json` 是 2D 和一般 3D 的分鏡（沒有畫格時會用程式繪製代替），`film.json` 加 `mv.json` 是高畫質 3D 的分鏡。

1. **對歌詞時間**：`python scripts/ai_music.py mv align 歌曲.wav 歌詞.txt -o lyrics.json`
2. **抓節拍**：`python scripts/ai_music.py beats 歌曲.wav -o beats.json --bpm 速度`。做歌時知道速度就填，慢歌不填有時會抓成兩倍。它會列出段落、重拍和建議切點，切在重拍上 MV 才踩得準。
3. **寫腳本**：一句話故事 → 起承轉合 → 每句歌詞配什麼畫面。畫面要「補充」歌詞，不是把歌詞再畫一遍。選一到兩個貫穿全片的物件（例如紅色蝴蝶結、糖果）。
4. **設計角色**：每個主角要有兩三個一眼認得的特徵，長大或換裝也保留其中一個。
5. **寫分鏡 JSON**：每個鏡頭 2 到 6 秒，遠景、中景、特寫交替；副歌切快一點、加 `pulse` 跟著鼓點；用 `"start":"L7-0.1"` 綁歌詞，換了歌也不用重排；沒有歌詞的地方用 `"start":"B9"` 綁第 9 小節。
6. **畫鏡頭**：`ai_music.py engine draw 分鏡.json` 會用選好的程式畫。每張打開檢查，不對就重畫。2D 再跑 `ai_music.py anime act` 補眨眼、對嘴和景深；3D 先加 `--still` 看構圖。
7. **先看再算**：`ai_music.py mv cast` 看角色，`ai_music.py mv sheet` 看每個鏡頭一格。把分鏡表打開來看：臉有沒有被切掉、字幕有沒有壓到重點、連續兩個鏡頭會不會太像。改好才進下一步，因為整支影片要算好幾分鐘。
8. **輸出**：`ai_music.py mv render 分鏡.json -o MV.mp4`。之後只改幾個鏡頭就加 `--shots 7,12`，其他鏡頭不會重算。

暴力、死亡、恐怖的故事用暗示：光影、關上的門、留下的物品。不畫血腥、傷口或自殘方式，也不把小孩畫進戀愛或性的情節。不畫現有的動漫角色或真實名人。

## 讓別的 AI 也能用

`ai_music.py music` 同時是 MCP 伺服器與函式呼叫的入口，Claude、Codex、OpenCode、Cursor、NVIDIA NIM、Ollama 都能接，設定方法在 `references/connect.md`。

**本機和雲端要分清楚。** 這個 skill 的程式都在使用者電腦上跑，錄音不會上傳。但是指揮它的 AI 如果是雲端服務（Claude、NVIDIA NIM 等），歌詞、故事和工具結果會傳到那家公司；`COMFYUI_URL` 指到別台主機時，分鏡描述和圖片也會傳過去，程式會先擋下來要求確認。使用者在意隱私時，開始前就告訴他。
