"""聲音的同意檢查。訓練和換聲都要先過這一關；同意綁定「那一支錄音檔」，換檔案就要重新同意。
  python consent.py grant 錄音.m4a --name 暱稱 --said "我是本人，同意用我的聲音做這首歌"
  python consent.py grant 錄音.m4a --name 暱稱 --said "..." --proof 同意聲明.m4a      同意是另外錄的一段時
  python consent.py show 錄音.m4a
  python consent.py revoke 暱稱 --yes                                              本人收回同意：之後不能再用"""
import argparse, hashlib, json, re, subprocess, sys, time
from pathlib import Path

from common import HOME, MusicError, ffmpeg, utf8

BOOK = HOME / "consent" / "ledger.json"
WORDS = re.compile("同意|允許|授權|agree|consent|allow", re.I)


def sha(p):
    if not Path(p).is_file():
        raise MusicError(f"找不到 {p}")
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while (b := f.read(1 << 20)):
            h.update(b)
    return h.hexdigest()


def book():
    return json.loads(BOOK.read_text("utf-8")) if BOOK.exists() else {}


def write(b):
    BOOK.parent.mkdir(parents=True, exist_ok=True); t = BOOK.with_suffix(".tmp"); t.write_text(json.dumps(b, ensure_ascii=False, indent=1), "utf-8"); t.replace(BOOK)


def heard(p):
    """用語音辨識聽聽看錄音裡有沒有說同意。沒裝辨識工具就回傳 None"""
    try:
        import numpy as np
        from faster_whisper import WhisperModel
        r = subprocess.run([ffmpeg(), "-v", "error", "-i", str(p), "-t", "60", "-ac", "1", "-ar", "16000", "-f", "f32le", "-"], capture_output=True); x = np.frombuffer(r.stdout, np.float32)
        return "".join(s.text for s in WhisperModel("small", device="cpu", compute_type="int8").transcribe(x)[0])
    except Exception:
        return None


def grant(rec, name, said, proof=None, check=True):
    if not name:
        raise MusicError("要寫這是誰的聲音。")
    if not said or not WORDS.search(said):
        raise MusicError("請本人親口說同意（例如「我是本人，同意用我的聲音做這首歌」），再把他說的話填進 --said。不能替他填。")
    t = heard(proof or rec) if check else None
    if t is not None and not WORDS.search(t.replace("統一", "同意")):                          # 辨識常把「同意」聽成「統一」
        raise MusicError("錄音前 60 秒沒有聽到同意聲明。請本人在開頭說一句同意，或另外錄一段用 --proof 指定。")
    b = book(); k = sha(rec); b[k] = dict(name=name, said=said, file=Path(rec).name, when=time.strftime("%Y-%m-%d %H:%M"), heard=t is not None, **({"proof": sha(proof)} if proof else {})); write(b); return b[k]


def derive(new, old):
    """從同意過的錄音剪出來的樣本，沿用同一份同意"""
    b = book(); k = sha(old)
    if k in b:
        b[sha(new)] = dict(b[k], file=Path(new).name, source=k); write(b)
    return new


def need(p):
    r = book().get(sha(p))
    if not r:
        raise MusicError(f"「{Path(p).name}」沒有本人的同意紀錄，不能拿來換聲或訓練。請本人親口說同意，再執行 consent.py grant。換了錄音檔也要重新同意。只能用本人的聲音，不能用歌手、名人或別人的錄音。")
    if r.get("revoked"):
        raise MusicError(f"{r['name']} 已經收回同意，不能再使用這個聲音。")
    return r


def revoke(name):
    b = book(); n = 0
    for r in b.values():
        if r["name"] == name:
            r["revoked"] = time.strftime("%Y-%m-%d %H:%M"); n += 1
    if not n:
        raise MusicError(f"沒有「{name}」的同意紀錄。")
    write(b); return dict(name=name, revoked=n, note="檔案還在使用者電腦上，要刪掉請另外處理")


def main():
    utf8(); a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); a.add_argument("cmd", choices=["grant", "show", "revoke"]); a.add_argument("target"); a.add_argument("--name"); a.add_argument("--said"); a.add_argument("--proof"); a.add_argument("--yes", action="store_true"); o = a.parse_args()
    try:
        if o.cmd == "revoke" and not o.yes:
            raise MusicError("先跟本人確認要收回同意，再加 --yes。")
        r = grant(o.target, o.name, o.said, o.proof) if o.cmd == "grant" else revoke(o.target) if o.cmd == "revoke" else need(o.target)
        print(json.dumps(r, ensure_ascii=False, indent=1))
    except MusicError as e:
        sys.exit(f"錯誤：{e}")


if __name__ == "__main__":
    main()
