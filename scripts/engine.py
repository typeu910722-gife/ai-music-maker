"""MV 要 2D 還是 3D？問使用者、記住選擇、檢查電腦、去抓對應的免費程式、再用它來畫。
  python engine.py ask                     要轉述給使用者的問題和選項
  python engine.py choose 2d|3d            記住選擇，回報已經有什麼、還缺什麼、要下載多大（不會下載）
  python engine.py install 2d|3d|3d-hq --yes   使用者同意後才執行：抓程式和模型（3d-hq 是高畫質 3D 用的，約 1.4 GB）
  python engine.py draw 分鏡.json [--shots 3,4] [--still]   用選好的程式畫鏡頭，之後照常 mv.py render"""
import argparse, json, os, platform, shutil, subprocess, sys
from pathlib import Path
from common import HOME, MusicError, config, env_python, utf8

HERE = Path(__file__).resolve().parent
ASK = dict(question="這支 MV 你想要 2D 動畫還是 3D 動畫？", options=[
    dict(id="2d", label="2D 日系動畫", detail="像電視動畫的畫面，臉和情緒最細緻，適合劇情、病嬌、校園。用 Animagine XL 畫圖；有 NVIDIA 顯示卡一張約 1 分鐘，沒有就要好幾分鐘。", program="ComfyUI 或內建繪圖程式 + Animagine XL 4.0"),
    dict(id="3d", label="3D 動畫", detail="立體角色和場景，攝影機可以真的繞著人轉、穿過房間；有固定角色（VRM 檔）時是有骨架、表情、對嘴的日系 3D；沒有角色檔時用簡潔的公仔風。不需要大模型。", program="Blender")])


def run(*c, **k):
    try:
        return subprocess.run([str(x) for x in c], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=k.pop("timeout", 30), **k)
    except (OSError, subprocess.TimeoutExpired):
        return None


def gpu():
    r = run("nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits")
    if r and r.returncode == 0 and r.stdout.strip():
        n, m = r.stdout.strip().splitlines()[0].rsplit(",", 1)
        return dict(name=n.strip(), vram_gb=round(int(m) / 1024, 1))
    return dict(name="Apple 晶片（共用記憶體）", vram_gb=None) if platform.system() == "Darwin" and platform.machine() == "arm64" else None


def env3d():
    d = HOME / "engines" / "blender"
    return d / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def blender():
    """回傳啟動 Blender 的指令，找不到就 None"""
    c = [config().get("blender"), os.environ.get("BLENDER"), shutil.which("blender"), "/Applications/Blender.app/Contents/MacOS/Blender", "/snap/bin/blender"]
    if os.name == "nt":
        for k in ("ProgramFiles", "ProgramW6432", "LOCALAPPDATA"):
            b = Path(os.environ.get(k, "C:/none")) / "Blender Foundation"
            c += sorted((str(p) for p in b.glob("Blender */blender.exe")), reverse=True)
    for p in c:
        if p and Path(p).is_file():
            return [str(p), "-b", "--factory-startup", "-P"]
    if env3d().is_file():
        return [str(env3d())]
    return None


def paint_ready():
    import anime
    need = [k for k in anime.FILES if not (anime.models() / k).exists()]
    import importlib.util as u
    lib = [m for m in ("torch", "diffusers", "transformers", "cv2") if u.find_spec(m) is None]
    return need, [] if lib and env_ok("sing") else lib


REQ = HERE.parent / "requirements"
ENVS = dict(sing=("3.12", "sing.txt", "import torch, diffusers, transformers, cv2"), blender=("3.13", "blender.txt", "import bpy, cv2, OpenEXR, PIL"))


def env_ok(name):
    return env_python(name).is_file() and (env_python(name).parents[1] / "ok").exists()


def make_env(name):
    """獨立環境：版本照 requirements/ 鎖定，不碰使用者原本的 Python"""
    ver, req, test = ENVS[name]; d = env_python(name).parents[1]; py = env_python(name); uv = shutil.which("uv")
    if not uv and "%d.%d" % sys.version_info[:2] != ver:
        raise MusicError(f"這個功能的環境要用 Python {ver}。請先安裝 uv（https://docs.astral.sh/uv/ ，免費，會自動準備正確的 Python），或改用 Python {ver} 執行。")
    pip = [uv, "pip", "install", "--python", py] if uv else [py, "-m", "pip", "install"]; g = gpu()
    steps = [[uv, "venv", "--allow-existing", "--python", ver, d] if uv else [sys.executable, "-m", "venv", d]]
    if name == "sing":
        steps.append([*pip, "torch", *([] if sys.platform == "darwin" else ["--index-url", "https://download.pytorch.org/whl/" + ("cu128" if g and g["vram_gb"] else "cpu")])])
    steps += [[*pip, "-r", REQ / req], [py, "-c", test]]
    for c in steps:
        r = run(*c, timeout=7200)
        if not r or r.returncode:
            raise MusicError("安裝沒有成功：" + (r.stderr[-300:] if r else "逾時或找不到程式"))
    (d / "ok").write_text("ok")


def status(kind):
    g = gpu()
    if kind == "3d":
        b = blender()
        o = dict(engine="3d", program="Blender", license="GPL；做出來的影片是使用者自己的", ready=bool(b), found=b and b[0], gpu=g, speed="有 NVIDIA 顯示卡：一格約幾秒；沒有顯示卡：1080p 一格要半分鐘以上，整支要很多小時，建議先用 --size 960x540")
        if not b:
            o.update(download="Blender 安裝檔約 400 MB，裝好約 1.2 GB", next="跟使用者說大小，他同意後執行 engine.py install 3d --yes")
        else:
            o.update(next="engine.py draw 分鏡.json --still 先看每個鏡頭一張，再 draw 整段")
        return o
    import comfy
    c = comfy.info()
    need, lib = paint_ready()
    via = "ComfyUI" if c and c["checkpoint"] else "內建" if not need and not lib else None
    o = dict(engine="2d", program="ComfyUI" if c else "內建繪圖程式", ready=bool(via), via=via, comfyui=c, gpu=g, license="Animagine XL 4.0：CreativeML Open RAIL++-M，可商用，有使用限制條款；ComfyUI：GPL")
    if not via:
        o["missing"] = dict(python=lib, files=need, comfy_checkpoint=None if not c else "animagine-xl-4.0-opt.safetensors")
        o["download"] = "模型約 6.9 GB（放進已經在跑的 ComfyUI）" if c else f"模型約 7.5 GB" + ("，加上 PyTorch 約 3 GB" if lib else "")
        o["next"] = "跟使用者說大小，他同意後執行 engine.py install 2d --yes"
    else:
        o["next"] = "engine.py draw 分鏡.json 畫格，每張都要打開檢查"
    if not g:
        o["warn"] = "沒有找到 NVIDIA 顯示卡，2D 一張要好幾分鐘。先告訴使用者，或改用 3D／簡約動畫。"
    return o


def bpy_env():
    """獨立的 Python 環境，裡面有 Blender 模組和合成需要的套件"""
    try:
        make_env("blender"); return True, ""
    except MusicError as e:
        return False, str(e)


def install(kind, yes):
    if not yes:
        raise MusicError("要下載程式前，先把大小告訴使用者並取得同意，再加上 --yes。")
    if kind == "3d-hq":
        ok, why = bpy_env()
        if not ok:
            raise MusicError("高畫質 3D 的環境沒有裝成功：" + why)
        return dict(engine="3d-hq", ready=True, python=str(env3d()))
    if kind == "sing":                                                                      # AI 唱歌：獨立環境加 ACE-Step 模型
        import sing
        if not env_ok("sing"):
            make_env("sing")
        return dict(sing.setup(), python=str(env_python("sing")))
    if kind == "swap":
        import vc
        return vc.setup()
    if status(kind)["ready"]:
        return dict(status(kind), note="已經裝好，不用再下載")
    if kind == "2d":
        import anime, comfy
        c = comfy.info()
        if c:                                                                               # 使用者自己的 ComfyUI：只放模型，不改設定、不重開
            comfy.fetch_checkpoint()
        else:
            if not env_ok("sing"):
                make_env("sing")
            anime.setup()
        return status(kind)
    s = platform.system()
    tries = []
    if s == "Windows" and shutil.which("winget"):
        tries.append(["winget", "install", "-e", "--id", "BlenderFoundation.Blender", "--accept-source-agreements", "--accept-package-agreements"])
    if s == "Darwin" and shutil.which("brew"):
        tries.append(["brew", "install", "--cask", "blender"])
    log = []
    for t in tries:
        r = run(*t, timeout=3600)
        if blender():
            return status(kind)
        log.append(f"{t[0]}：{(r.stdout + r.stderr)[-200:].strip() if r else '沒有回應'}")
    ok, why = bpy_env()                                                                     # 沒有套件管理員：另開一個獨立環境裝 Blender 的 Python 版
    if not ok:
        shutil.rmtree(env3d().parents[1], ignore_errors=True)
        raise MusicError("Blender 自動安裝沒有成功，請使用者到 https://www.blender.org/download/ 下載安裝，再試一次。" + "；".join(log + [why]))
    return status(kind)


def draw(board, shots=None, still=False, extra=()):
    k = config().get("mv_engine")
    if k not in ("2d", "3d"):
        raise MusicError("還沒選 2D 或 3D。先用 engine.py ask 問使用者，再 engine.py choose。")
    s = status(k)
    if not s["ready"]:
        raise MusicError(f"{s['program']} 還沒準備好。{s['next']}")
    p, o = str(Path(board).resolve()), (["--shots", shots] if shots else [])
    if k == "3d" and json.loads(Path(p).read_text("utf-8")).get("actor"):                    # 有指定 VRM 角色＝高畫質版
        py = env3d()
        if not py.is_file():
            raise MusicError("高畫質 3D 需要 Blender 的 Python 版。跟使用者說約 1.4 GB，他同意後執行 engine.py install 3d-hq --yes。")
        S = str(HERE / "film3d.py"); fast = (gpu() or {}).get("vram_gb") and not still
        steps = [["shoot"]] if fast else [["plates"], ["draw"]]
        for q in steps:
            if subprocess.run([str(py), S, *q, p, *o, *(["--still"] if still and q != ["plates"] else []), *(["--size", "1600x900"] if q == ["plates"] else []), *extra]).returncode:
                raise MusicError("有鏡頭沒畫好，看上面最後幾行的原因。重跑同一行會從中斷的地方接著做。")
        return dict(engine="3d-hq", folder=str(Path(p).parent), next="打開檢查畫面，再 mv.py render")
    if k == "3d":
        b = blender()
        c = b + [str(HERE / "stage3d.py")] + (["--"] if "-P" in b else []) + [p, *o, *(["--still"] if still else []), *extra]
    elif s["via"] == "ComfyUI":
        c = [sys.executable, str(HERE / "comfy.py"), "paint", p, *o, *extra]
    else:
        c = [str(env_python("sing")) if env_ok("sing") else sys.executable, str(HERE / "anime.py"), "paint", p, *o, *extra]
    if subprocess.run(c).returncode:
        raise MusicError("有鏡頭沒畫好，看上面最後幾行的原因。")
    return dict(engine=k, folder=str(Path(p).parent), next="打開檢查畫面，再 mv.py sheet、mv.py render")


def main():
    utf8()
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("cmd", choices=["ask", "choose", "status", "install", "draw"]); a.add_argument("arg", nargs="?"); a.add_argument("--yes", action="store_true"); a.add_argument("--shots"); a.add_argument("--still", action="store_true")
    o, extra = a.parse_known_args()
    try:
        if o.cmd in ("choose", "install") and o.arg not in (("2d", "3d", "3d-hq", "sing", "swap") if o.cmd == "install" else ("2d", "3d")):
            raise MusicError("請寫 2d 或 3d（install 還可以寫 3d-hq、sing、swap）")
        if o.cmd == "choose":
            config(mv_engine=o.arg)
        r = ASK if o.cmd == "ask" else install(o.arg, o.yes) if o.cmd == "install" else draw(o.arg, o.shots, o.still, extra) if o.cmd == "draw" else status(o.arg or config().get("mv_engine") or "2d")
        print(json.dumps(r, ensure_ascii=False, indent=1))
    except MusicError as e:
        sys.exit(f"錯誤：{e}")


if __name__ == "__main__":
    main()
