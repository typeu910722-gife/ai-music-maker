# 範例：今晚開拍（24 秒）

歌詞和分鏡都是為這個範例寫的，可以自由改用。先準備一段 24 秒的音樂。可以用下面的指令做一段，再把它回報的 WAV 複製成這個資料夾裡的 `song.wav`：

```
python ../../scripts/ai_music.py music --call make_instrumental --args "{\"style\":\"citypop\",\"seconds\":24}"
```

- `storyboard.json`：2D 或一般 3D。`python ../../scripts/ai_music.py mv render storyboard.json -o MV.mp4`
- `film.json` 和 `mv.json`：高畫質 3D。先告訴使用者要下載約 14 MB 的 CC0 範例角色，同意後 `ai_music.py character sample --yes`，再照 `references/film3d.md` 的步驟做
