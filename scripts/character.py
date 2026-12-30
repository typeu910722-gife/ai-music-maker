"""固定角色：同一位歌手，每首歌、每支 MV 都用同一個模型和同一個聲音。
  python character.py list
  python character.py sample --yes                     下載一個 CC0 範例角色來試（約 14 MB）
  python character.py new 名字 --model 角色.vrm --look "造型說明"   新增自己的角色
  python character.py show 名字                         模型路徑、造型、聲音設定
  python character.py voice 名字 清唱.m4a --said "我是本人，同意用我的聲音做歌"      存下本人的聲音樣本
角色和聲音都存在使用者自己的 ~/ai-music/characters/，不在 skill 裡，更新或分享 skill 都不會動到。"""
import argparse, hashlib, json, shutil, sys, time, urllib.request
from pathlib import Path
from common import HOME, MusicError, safe, utf8

MINE = HOME / "characters"
SAMPLE = dict(name="範例歌手", file="Sendagaya_Shino.vrm", sha="1e177c1a7b14f783a9c48395831db8616260d3bddd4154cb2784b779adca49b5",
              url="https://raw.githubusercontent.com/madjin/vrm-samples/e16eb187100149a315ad92c3c9968f1d5baa6c7d/vroid/beta/Sendagaya_Shino.vrm",
              license="VRoid Studio 範例角色 Sendagaya Shino（pixiv），CC0 公眾領域，可以商用、修改、散布")


def folder(n):
    n = str(n or "").strip()
    if not n or safe(n) != n:
        raise MusicError("角色名字只能用文字、數字、空白和 _ -。")
    return MINE / n


def get(n):
    d = folder(n)
    if not (d / "character.json").exists():
        raise MusicError(f"沒有「{n}」這個角色。現有：{'、'.join(names()) or '（無）'}。用 character.py new 新增，或 character.py sample 下載範例。")
    c = json.loads((d / "character.json").read_text("utf-8")); m, v = d / c["model"], d / "voice.wav"
    return {**c, "model_file": str(m) if m.exists() else None, "voice_file": str(v) if v.exists() else None, "voice_ready": v.exists()}


def names():
    return sorted(p.parent.name for p in MINE.glob("*/character.json")) if MINE.exists() else []


def new(n, model, look="", license=""):
    if not model or not Path(model).is_file():
        raise MusicError("請用 --model 指定 VRM 檔，並先確認它的授權允許這樣使用。")
    d = folder(n); d.mkdir(parents=True, exist_ok=True); m = d / Path(model).name
    if Path(model).resolve() != m.resolve():
        shutil.copy(model, m)
    old = json.loads((d / "character.json").read_text("utf-8")) if (d / "character.json").exists() else {}
    (d / "character.json").write_text(json.dumps({**old, "name": n, "model": m.name, "look": look or old.get("look", ""), "license": license or old.get("license", "")}, ensure_ascii=False, indent=1), "utf-8")
    return get(n)


def sample():
    d = folder(SAMPLE["name"]); d.mkdir(parents=True, exist_ok=True); f = d / SAMPLE["file"]
    if not f.exists():
        try:
            with urllib.request.urlopen(SAMPLE["url"], timeout=120) as r:
                data = r.read()
        except OSError as e:
            raise MusicError(f"範例角色下載失敗：{e}")
        if hashlib.sha256(data).hexdigest() != SAMPLE["sha"]:
            raise MusicError("下載的範例角色和預期的檔案不同，沒有存檔。")
        f.write_bytes(data)
    return new(SAMPLE["name"], f, "skill 附的試用角色", SAMPLE["license"])


def voice(n, rec, said, proof=None):
    get(n); import consent, vc
    consent.grant(rec, n, said, proof)                                                       # 錄音裡要聽得到本人說同意
    d = folder(n); r = vc.pick(rec, d / "voice.wav")
    consent.derive(d / "voice.wav", rec); o = d / ("original" + Path(rec).suffix); shutil.copy(rec, o); consent.derive(o, rec); (d / "consent.json").write_text(json.dumps(dict(when=time.strftime("%Y-%m-%d %H:%M"), statement=said), ensure_ascii=False), "utf-8")
    return r


def main():
    utf8()
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("cmd", choices=["list", "show", "voice", "new", "sample"]); a.add_argument("name", nargs="?"); a.add_argument("file", nargs="?"); a.add_argument("--said", help="本人在錄音裡說的同意句"); a.add_argument("--proof", help="同意另外錄一段時的檔案"); a.add_argument("--model"); a.add_argument("--look", default=""); a.add_argument("--yes", action="store_true")
    o = a.parse_args()
    try:
        if o.cmd == "list":
            r = names()
        elif o.cmd == "show":
            r = get(o.name)
        elif o.cmd == "voice":
            r = voice(o.name, o.file, o.said, o.proof)
        elif o.cmd == "sample":
            if not o.yes:
                raise MusicError("範例角色約 14 MB，使用者同意下載後再加 --yes。")
            r = sample()
        else:
            r = new(o.name, o.model, o.look)
        print(json.dumps(r, ensure_ascii=False, indent=1))
    except MusicError as e:
        sys.exit(f"錯誤：{e}")


if __name__ == "__main__":
    main()
