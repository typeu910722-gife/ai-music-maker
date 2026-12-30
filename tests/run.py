"""快速測試：不下載模型、不用顯示卡，幾十秒跑完。python tests/run.py"""
import json, os, re, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]; S = ROOT / "scripts"; T = Path(tempfile.mkdtemp())
os.environ.update(AI_MUSIC_HOME=str(T / "home"), PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8"); sys.path.insert(0, str(S)); sys.dont_write_bytecode = True
import numpy as np
import ai_music, consent, fetch, project, tune
from common import MusicError, save_wav, utf8

utf8()

N = []


def case(f):
    try:
        f(); print("通過", f.__doc__); N.append(1)
    except Exception as e:
        print("失敗", f.__doc__, "→", type(e).__name__, e); N.append(0)


def stops(f, word=""):
    try:
        f()
    except MusicError as e:
        assert word in str(e), e; return
    raise AssertionError("應該要擋下來")


def tone(p, hz=220.0, sec=2.0):
    t = np.arange(int(44100 * sec)) / 44100; x = .2 * np.sin(2 * np.pi * hz * t); save_wav(str(p), np.stack([x, x])); return p


def c1():
    "沒有同意紀錄不能換聲"
    import vc
    a = tone(T / "a.wav"); stops(lambda: vc.convert(a, a, T / "o.wav"), "同意"); stops(lambda: vc.sample(a, T / "s.wav"), "同意")


def c2():
    "同意綁定那一支錄音，換檔案就失效，也能收回"
    a, b = tone(T / "a.wav"), tone(T / "b.wav", 330); stops(lambda: consent.grant(a, "小明", "", check=False)); stops(lambda: consent.grant(a, "小明", "你好", check=False))
    consent.grant(a, "小明", "我是本人，同意用我的聲音", check=False); assert consent.need(a)["name"] == "小明"; stops(lambda: consent.need(b), "同意")
    c = tone(T / "c.wav", 440); consent.derive(c, a); consent.need(c); consent.revoke("小明"); stops(lambda: consent.need(a), "收回"); stops(lambda: consent.need(c), "收回")


def c3():
    "使用者沒點頭，整支 MV 不會開始；歌換過要重新點頭"
    d = T / "p"; project.new(d, "測試"); w = tone(d / "song.wav"); (d / "x.json").write_text("{}"); stops(lambda: project.gate(d / "x.json", w), "還沒說"); stops(lambda: project.approve(d, "song", w, ""))
    project.approve(d, "song", w, "可以"); project.gate(d / "x.json", w); tone(w, 300); stops(lambda: project.gate(d / "x.json", w), "換過"); project.gate(T / "home")
    project.log(d, "song", w, "seed 1", tools=["acestep", "demucs"]); assert "Demucs" in Path(project.credits(d)["file"]).read_text("utf-8")


def c4():
    "模型清單都有固定版本和檢查碼"
    import anime, comfy, sing, vc
    M = fetch.LOCK["models"]; assert all(re.fullmatch("[0-9a-f]{40}", r["revision"]) and all(f.get("sha256") or f.get("git") for f in r["files"].values()) for r in M.values())
    assert all(f in M[r]["files"] for r, f in vc.FILES.values()); assert comfy.CKPT in M["cagliostrolab/animagine-xl-4.0"]["files"]
    for u in anime.FILES.values():
        assert u in fetch.LOCK["urls"] or u.split("huggingface.co/")[1].split("/resolve/")[0] in M, u
    assert not [p.name for p in S.glob("*.py") if p.name != "fetch.py" and "/resolve/main/" in p.read_text("utf-8") and p.name != "anime.py"]


def c5():
    "檢查碼不符的檔案會被擋"
    p = T / "f.bin"; p.write_bytes(b"hello"); assert fetch.ok(p, dict(size=5, sha256="2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824")); assert not fetch.ok(p, dict(size=5, sha256="0" * 64)); assert fetch.ok(p, dict(git="b6fc4c620b67d95f953a5c1c1230aaab5db5a1b0"))


def c6():
    "飄掉的音會被拉回音符，抖音保留一點"
    dt = .01; t = np.arange(300) * dt; c = np.where(t < 1.5, 0, 300) + 35 * np.sin(t * 2.0) + 20 * np.sin(2 * np.pi * 5.5 * t); f = 440 * 2 ** (c / 1200); g = tune.tune_f0(f, [0, 2, 3, 5, 7, 8, 10], 0, dt); e = lambda f: np.abs(tune.smooth(1200 * np.log2(f / 440), 21) - np.where(t < 1.5, 0, 300))[np.r_[20:130, 170:280]].mean()
    assert e(g) < e(f) * .4, (e(f), e(g))


def c7():
    "正式入口的每個功能都打得開"
    for k in ai_music.MAP:
        if k in ("film", "music"):
            continue
        r = subprocess.run([sys.executable, str(S / "ai_music.py"), k, "--help"], capture_output=True, text=True, encoding="utf-8"); assert r.returncode == 0, (k, r.stderr.strip()[-160:])
    assert ai_music.doctor()["python_ok"]; assert ai_music.plans()["swap"]["download_gb"] > 1


def c8():
    "文件裡寫的功能、檔案都存在，沒有舊的寫法"
    for f in [ROOT / "SKILL.md", ROOT / "README.md", *(ROOT / "references").glob("*.md"), *(ROOT / "examples").rglob("*.md")]:
        t = f.read_text("utf-8")
        for k in re.findall(r"ai_music\.py ([a-z]+)", t):
            assert k in ai_music.MAP or k in ("doctor", "plan", "install"), (f.name, k)
        for k in re.findall(r"`((?:references|scripts|requirements|examples|docs)/[^`\s]+)`", t):
            assert (ROOT / k).exists(), (f.name, k)
        assert "--consent" not in t, f.name


def c9():
    "遠端 ComfyUI 會先擋下來"
    r = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(S)!r}); import comfy; comfy.req('/prompt', {{}})"], env={**os.environ, "COMFYUI_URL": "http://example.com:8188"}, capture_output=True, text=True, encoding="utf-8"); assert "遠端" in r.stderr, r.stderr[-300:]


def c10():
    "沒有顯示卡也能做出純音樂，而且過得了檢查"
    r = subprocess.run([sys.executable, str(S / "ai_music.py"), "music", "--call", "make_instrumental", "--args", json.dumps(dict(style="lofi", seconds=12))], capture_output=True, text=True, encoding="utf-8"); assert r.returncode == 0, r.stderr[-300:]
    import quality
    w = sorted((T / "home").rglob("*.wav"), key=lambda p: p.stat().st_mtime)[-1]; q = quality.check(w); assert not q["clipped"] > .0002, q


for f in (c1, c2, c3, c4, c5, c6, c7, c8, c9, c10):
    case(f)
print(f"{sum(N)}/{len(N)} 通過"); sys.exit(0 if all(N) else 1)
