# 搭配其他開源 Blender skill

`film3d.py` 自己就能出片。使用者想要新場景、新道具、舞蹈動作，或想在開著的 Blender 裡一起改時，再搭配下面這些。先告訴使用者要裝什麼，他同意才裝。

| 專案 | 授權 | 拿來做什麼 |
|---|---|---|
| [EL4CTEO/blender-skills](https://github.com/EL4CTEO/blender-skills) | MIT | 28 項 skill。做新場景看 `blender-environment-kits`、`blender-pbr-materials`、`blender-lighting-lookdev`；構圖 `blender-camera-framing`；把 Mixamo 或 BVH 舞蹈動作搬到角色 `blender-animation`；霧和雨 `blender-weather-fx`。需要 Blender 5.2 以上 |
| [kevinbadi/blender-skills](https://github.com/kevinbadi/blender-skills) | 沒有附授權檔 | 產品展示的運鏡參考。沒有授權就不要複製它的程式，只看想法 |
| [composio-community/opencode-skills](https://github.com/composio-community/opencode-skills) 的 `blender-rigging-animation` | README 標示 MIT | 骨架綁定的入門步驟，以手動操作為主 |

分工：

1. 歌、節拍、分鏡、字幕、剪接：這個 skill
2. 做新場景：用上面的 skill 做好，照 `street3d.py` 的 `corner()` 寫成回傳 `S` 的函式，就能沿用底片、演員和跟拍效果
3. 改使用者開著的 Blender 檔：先另存一份再動，不要直接改原檔

這個 skill 沒有包含上面任何專案的程式碼。
