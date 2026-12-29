# 樂譜格式（純音樂）

最快的做法是先用 `make_instrumental` 產生一份，再改它輸出的 `.json`。

```json
{"title":"夜車","bpm":92,"key":"A minor","loop":false,"swing":0,"seed":1,
 "tracks":[
  {"name":"keys","instrument":"epiano","role":"chords","pattern":"lofi","volume":0.8,"reverb":0.25},
  {"name":"bass","instrument":"bass","role":"bass","pattern":"sync","volume":0.8},
  {"name":"lead","instrument":"flute","role":"melody","octave":5,"volume":0.6,"delay":0.2}],
 "sections":[
  {"name":"A","chords":["Am7","Fmaj7","C","G/B"],"energy":0.6,"drums":"lofi","play":["keys","bass"]},
  {"name":"B","chords":["F","G","Em7","Am"],"energy":0.9,"drums":"pop","fill":true,"repeat":2,
   "notes":{"lead":"C5:1 D5:0.5 E5:1.5 G5:1 | F5:2 E5:1 D5:1 | E5:3 R:1 | A5:4"}}]}
```

- **sections**：`chords` 一格是一小節，一小節兩個和弦寫 `"C G"`。`energy` 0 到 1 是力度。`play` 只用這些樂器，`mute` 靜音這些樂器。
- **notes**：`音高:拍數`，`R` 是休止，`C4+E4+G4:2` 是同時彈，`|` 只是方便閱讀。每小節加起來要 4 拍。
- **樂器**：piano epiano guitar pluck guzheng pipa erhu flute violin strings stacc pad choir brass supersaw synthlead square pulse25 triangle bell musicbox marimba organ bass synthbass sub distguitar
- **和弦型態**：hold quarter pulse8 offbeat stab charleston lofi strum city halves power arp8 arp16 broken fall8 ost16 wide
- **貝斯型態**：root half quarter eighth octave offbeat lofi city sync pulse16 walk long808
- **鼓**：lofi pop house synthwave trap rock jazz city chip epic cute soft tension；或自己排 16 格 `{"kit":"acoustic","kick":"x...x...","snare":"....X...","hat":"x.o.x.o."}`（X 重、x 一般、o 輕、. 空）
- **和弦**：m 7 maj7 m7 6 9 maj9 m9 add9 sus2 sus4 dim aug m7b5，加 `/低音`
- **音軌效果**：volume pan(-1~1) reverb delay lowpass(Hz) drive duck(0~1，跟著大鼓讓開)
- **整首**：`loudness` 預設 -14、`reverb_seconds`、`vinyl`、`tape`

好聽的訣竅：旋律先寫一小節動機，後面重複並改結尾；副歌比主歌高三到五度；每 4 或 8 小節加一樣或減一樣樂器；最後一個和弦回到主和弦。
