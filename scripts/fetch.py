"""下載：版本固定、下載後驗證檢查碼、斷線可接續。清單在 models.lock.json。"""
import hashlib, io, json, os, tarfile, time, urllib.error, urllib.request
from pathlib import Path

from common import MusicError

LOCK = json.loads((Path(__file__).resolve().parent / "models.lock.json").read_text("utf-8"))
MOVED = {"ACE-Step/Ace-Step1.5": "ACE-Music/Ace-Step1.5"}


def ok(p, m):
    p = Path(p)
    if m.get("size") and p.stat().st_size != m["size"]:
        return False
    if m.get("sha256"):
        h = hashlib.sha256()
    else:                                                                                   # 小檔案沒有 sha256，用 git 的檢查碼
        h = hashlib.sha1(b"blob %d\0" % p.stat().st_size)
    with open(p, "rb") as f:
        while (b := f.read(1 << 22)):
            h.update(b)
    return h.hexdigest() == (m.get("sha256") or m.get("git"))


def url(u, dst, m):
    dst = Path(dst)
    if dst.exists():
        return dst
    dst.parent.mkdir(parents=True, exist_ok=True); t = dst.with_name(dst.name + ".part")
    for i in range(8):
        have = t.stat().st_size if t.exists() else 0
        try:
            with urllib.request.urlopen(urllib.request.Request(u, headers={"Range": f"bytes={have}-"} if have else {}), timeout=120) as r, open(t, "ab" if have and r.status == 206 else "wb") as f:
                while (b := r.read(1 << 22)):
                    f.write(b)
            break
        except urllib.error.HTTPError as e:
            if e.code == 416:                                                               # 已經抓完
                break
            if e.code != 429 or i == 7:
                raise MusicError(f"下載 {dst.name} 失敗（{e.code}）")
            time.sleep(int(e.headers.get("Retry-After") or 35))                             # 網站請我們等，就照它說的等
        except OSError as e:
            if i == 7:
                raise MusicError(f"下載 {dst.name} 一直中斷：{e}")
            time.sleep(5)
    if not ok(t, m):
        t.unlink(missing_ok=True)
        raise MusicError(f"{dst.name} 的檢查碼不符，已經刪掉。請再試一次；還是不符就不要使用，可能是檔案被換過。")
    os.replace(t, dst); print("下載並驗證完成：", dst.name, flush=True); return dst


def hf(repo, file, dst):
    r = LOCK["models"].get(MOVED.get(repo, repo))
    if not r or file not in r["files"]:
        raise MusicError(f"{repo}/{file} 不在 models.lock.json 裡，沒有下載。")
    return url(f"https://huggingface.co/{MOVED.get(repo, repo)}/resolve/{r['revision']}/{file}", dst, r["files"][file])


def link(u, dst):
    """anime.py 那種直接寫網址的清單"""
    if "huggingface.co/" in u:
        repo, f = u.split("huggingface.co/")[1].split("/resolve/"); return hf(repo, f.split("/", 1)[1], dst)
    if u not in LOCK["urls"]:
        raise MusicError(f"{u} 不在 models.lock.json 裡，沒有下載。")
    return url(u, dst, LOCK["urls"][u])


def repo(name, folder):
    """GitHub 專案的固定版本"""
    b = urllib.request.urlopen(f"https://codeload.github.com/{name}/tar.gz/{LOCK['git'][name]}", timeout=120).read(); Path(folder).mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(b)) as t:
        for m in t.getmembers():
            m.name = "/".join(m.name.split("/")[1:])
            if m.name:
                t.extract(m, folder, filter="data")


def size(*repos):
    return round(sum(f.get("size") or 0 for r in repos for f in LOCK["models"][MOVED.get(r, r)]["files"].values()) / 1e9, 1)
