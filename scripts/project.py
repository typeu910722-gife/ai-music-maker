"""一首歌一個資料夾、一份 project.json：做了哪些步驟、用了什麼模型、使用者點頭了沒。中斷後看它就知道從哪裡接。
  python project.py new 資料夾 --title 歌名
  python project.py log 資料夾 song --file 歌.wav --note "seed 3，第二版" --seconds 400
  python project.py preview 資料夾 歌.wav                         剪出最精彩的 30 秒給使用者聽
  python project.py approve 資料夾 song --file 歌.wav --words "使用者說的話"   使用者說可以了才執行
  python project.py show 資料夾                                   目前做到哪、下一步
  python project.py credits 資料夾                                產生「出處與授權.md」"""
import argparse, json, sys, time
from pathlib import Path

from common import VERSION, MusicError, load, save_wav, utf8
from consent import sha

STEPS = ["lyrics", "song", "voice", "mix", "storyboard", "stills", "plates", "mv"]
NAME = dict(lyrics="歌詞", song="歌曲", voice="換聲", mix="混音", storyboard="分鏡", stills="試拍畫面", plates="背景", mv="MV")
CREDIT = dict(acestep=("ACE-Step 1.5", "MIT", "生成歌曲"), demucs=("Demucs htdemucs_ft", "程式 MIT；模型權重授權不明確，正式商業發行前請自行評估", "分離人聲"), seedvc=("Seed-VC", "GPL-3.0（程式）", "換成本人的聲音"), applio=("Applio", "MIT", "訓練本人的聲音"),
              animagine=("Animagine XL 4.0", "CreativeML Open RAIL++-M，可商用，有使用限制", "2D 出圖"), lightning=("SDXL-Lightning", "Open RAIL++", "2D 出圖加速"), wan=("Wan 2.2 TI2V 5B", "Apache 2.0", "讓畫格動起來（實驗功能）"), blender=("Blender", "GPL，做出來的影片屬於使用者", "3D 算圖"), whisper=("Whisper small", "MIT", "對歌詞、檢查咬字"), vrm=("角色模型", "依角色檔的授權", "3D 角色"))


def find(p):
    p = Path(p).resolve()
    for d in ([p] if p.is_dir() else []) + list(p.parents)[:3]:
        if (d / "project.json").exists():
            return d
    return None


def read(d):
    f = Path(d) / "project.json"
    if not f.exists():
        raise MusicError("這個資料夾還沒有 project.json，先執行 project.py new。")
    return json.loads(f.read_text("utf-8"))


def write(d, m):
    f = Path(d) / "project.json"; t = f.with_suffix(".tmp"); t.write_text(json.dumps(m, ensure_ascii=False, indent=1), "utf-8"); t.replace(f); return m


def new(d, title):
    d = Path(d); d.mkdir(parents=True, exist_ok=True)
    return read(d) if (d / "project.json").exists() else write(d, dict(title=title or d.name, created=time.strftime("%Y-%m-%d %H:%M"), skill_version=VERSION, steps={}, approved={}, tools=[]))


def log(d, step, file=None, note="", seconds=None, tools=()):
    m = read(d); m["steps"][step] = dict(when=time.strftime("%Y-%m-%d %H:%M"), **({"file": str(file), "sha256": sha(file)} if file else {}), **({"note": note} if note else {}), **({"seconds": round(seconds)} if seconds else {})); m["tools"] = sorted(set(m["tools"]) | set(tools)); return write(d, m)


def approve(d, step, file, words):
    if not words:
        raise MusicError("要填使用者說的話（--words）。他還沒聽或還沒說可以，就不能替他點頭。")
    m = read(d); m["approved"][step] = dict(when=time.strftime("%Y-%m-%d %H:%M"), words=words, sha256=sha(file) if file else None); return write(d, m)


def gate(path, audio=None):
    """長時間的 MV 工作開始前：有 project.json 的專案，歌要先經過使用者同意。沒有 project.json 就不擋"""
    d = find(path)
    if not d:
        return
    a = read(d)["approved"].get("song")
    if not a:
        raise MusicError("使用者還沒說這首歌可以。先用 project.py preview 給他聽 30 秒，他滿意後執行 project.py approve，再做整支 MV。歌不好聽時，MV 做完也是白做。")
    if audio and a.get("sha256") and Path(audio).exists() and sha(audio) != a["sha256"]:
        raise MusicError("歌在使用者點頭之後又換過了。請他聽新版，再執行一次 project.py approve。")


def preview(d, song, seconds=30):
    import numpy as np
    x = load(song); sr = 44100; h = sr // 2; e = np.array([np.sqrt((x[:, i:i + h] ** 2).mean()) for i in range(0, x.shape[1] - h, h)]); w = min(len(e), int(seconds * 2)); c = np.convolve(e, np.ones(w), "valid"); a = max(0, int(np.argmax(c)) - 6) * h
    y = x[:, a:a + int(seconds * sr)].copy(); f = int(.4 * sr); y[:, :f] *= np.linspace(0, 1, f); y[:, -f:] *= np.linspace(1, 0, f); o = Path(d) / "試聽 30 秒.wav"; save_wav(str(o), y, sr, 24); return dict(file=str(o), start=round(a / sr, 1))


def show(d):
    m = read(d); left = [NAME[s] for s in STEPS if s not in m["steps"]]; return dict(title=m["title"], done={NAME.get(k, k): v for k, v in m["steps"].items()}, approved=m["approved"], not_logged=left)


def credits(d):
    m = read(d); L = [f"# {m['title']}　出處與授權", "", f"用 ai-music-maker {m['skill_version']} 製作，過程使用了 AI。上架時請依平台規定標示。", "", "| 工具 | 用在 | 授權 |", "|---|---|---|"] + [f"| {CREDIT[t][0]} | {CREDIT[t][2]} | {CREDIT[t][1]} |" for t in m["tools"] if t in CREDIT] + ["", "這是整理好的清單，不是法律意見。"]
    p = Path(d) / "出處與授權.md"; p.write_text("\n".join(L) + "\n", "utf-8"); return dict(file=str(p), tools=m["tools"])


def main():
    utf8(); a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); a.add_argument("cmd", choices=["new", "log", "preview", "approve", "show", "credits"]); a.add_argument("folder"); a.add_argument("step", nargs="?"); a.add_argument("--title"); a.add_argument("--file"); a.add_argument("--note", default=""); a.add_argument("--seconds", type=float); a.add_argument("--words"); a.add_argument("--tools", default="", help="用到的工具，逗號隔開：" + ",".join(CREDIT)); o = a.parse_args()
    try:
        if o.cmd in ("log", "approve", "preview") and not o.step:
            raise MusicError("少了步驟名稱或檔案。")
        r = {"new": lambda: new(o.folder, o.title), "log": lambda: log(o.folder, o.step, o.file, o.note, o.seconds, [t for t in o.tools.split(",") if t]), "approve": lambda: approve(o.folder, o.step, o.file, o.words), "preview": lambda: preview(o.folder, o.step), "show": lambda: show(o.folder), "credits": lambda: credits(o.folder)}[o.cmd]()
        print(json.dumps(r, ensure_ascii=False, indent=1))
    except MusicError as e:
        sys.exit(f"錯誤：{e}")


if __name__ == "__main__":
    main()
