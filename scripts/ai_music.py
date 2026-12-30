"""唯一的正式入口。用法：python ai_music.py 功能 [參數…]，每個功能加 --help 看細節，結果都是 JSON。

  doctor              這台電腦能做什麼、缺什麼（不會下載）
  plan 功能           安裝前先看：要下載多少、放哪裡、大約多久（功能：sing swap 2d 3d 3d-hq）
  install 功能 --yes  使用者同意後才安裝，裝進獨立環境，不動原本的 Python

  project             一首歌一份紀錄：步驟、試聽、使用者點頭、授權清單
  music               純音樂和樂譜（--call make_instrumental …），也是 MCP 入口
  demo                寫好的歌詞變成歌；或把現有的歌換成本人的聲音
  consent             聲音的同意紀錄，沒有就不能換聲或訓練
  voice               錄音、檢查、訓練本人的聲音
  swap                免訓練換聲
  tune                檢查和修正歌聲音準
  mix                 人聲和伴奏混音、母帶
  check               交件前的客觀檢查：響度、破音、咬字、音準
  character           固定歌手

  engine              MV 要 2D 還是 3D、選程式、畫鏡頭
  beats               抓節拍和段落
  mv                  對歌詞、分鏡檢查、輸出影片
  film                高畫質 3D（有 VRM 角色時）
  anime / comfy       2D 出圖的細部操作"""
import json, os, platform, runpy, shutil, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from common import HOME, VERSION, MusicError, env_python, ffmpeg, utf8

MAP = dict(project="project", music="music_tools", demo="demo", consent="consent", voice="voice", swap="vc", tune="tune", mix="mix", check="quality", character="character", engine="engine", beats="beats", mv="mv", film="film3d", anime="anime", comfy="comfy", sing="sing")


def plans():
    import fetch
    S = fetch.size; e = HOME / "engines"
    return dict(sing=dict(what="AI 唱歌：PyTorch、ACE-Step 1.5、分離人聲工具", download_gb=round(S("ACE-Step/Ace-Step1.5") + 3, 1), where=str(HOME), license="MIT；Demucs 權重授權不明確", note="沒有顯示卡，一首 3 分鐘的歌約 4 到 7 分鐘（兩核心雲端 CPU 實測，要 8 GB 記憶體）"),
                swap=dict(what="免訓練換聲：PyTorch、Seed-VC", download_gb=round(S("Plachta/Seed-VC", "nvidia/bigvgan_v2_44khz_128band_512x", "openai/whisper-small", "lj1995/VoiceConversionWebUI", "funasr/campplus") + .6, 1), where=str(e), license="GPL-3.0", note="沒有顯示卡，一首歌約 20 到 60 分鐘"),
                **{"2d": dict(what="2D 出圖：Animagine XL 4.0 等", download_gb=round(S("cagliostrolab/animagine-xl-4.0", "ByteDance/SDXL-Lightning", "depth-anything/Depth-Anything-V2-Small-hf") + 3, 1), where=str(HOME), license="Open RAIL++、Apache 2.0、BSD", note="已經開著 ComfyUI 時只要約 6.9 GB"),
                   "3d": dict(what="Blender", download_gb=.4, where="系統程式", license="GPL", note="裝好約 1.2 GB"), "3d-hq": dict(what="Blender 的 Python 版，獨立環境", download_gb=.5, where=str(e), license="GPL", note="裝好約 1.4 GB；沒有顯示卡時另外需要 C 編譯器（gcc 或 clang）")})


def ram():
    try:
        return round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2 ** 30, 1)
    except (AttributeError, ValueError, OSError):
        try:
            import ctypes

            class M(ctypes.Structure):
                _fields_ = [("n", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(k, ctypes.c_ulonglong) for k in "abcdefg"]
            m = M(); m.n = ctypes.sizeof(M); ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)); return round(m.a / 2 ** 30, 1)
        except Exception:
            return None


def doctor():
    import importlib.util as u
    import engine, vc
    g = engine.gpu(); free = round(shutil.disk_usage(HOME if HOME.exists() else Path.home()).free / 1e9); cc = next((c for c in ("gcc", "clang", "cc") if shutil.which(c)), None); has = lambda *m: all(u.find_spec(x) for x in m); R = ram()
    r = dict(version=VERSION, system=platform.platform(), python=sys.version.split()[0], python_ok=sys.version_info >= (3, 10), ffmpeg=bool(ffmpeg(False)), gpu=g, ram_gb=R, free_disk_gb=free, c_compiler=cc, uv=bool(shutil.which("uv")),
             ready=dict(純音樂=has("numpy"), 對歌詞與品質檢查=has("faster_whisper", "pypinyin", "parselmouth"), MV輸出=has("skia"), AI唱歌=(HOME / "engines" / "sing" / "ok").exists() or has("torch", "diffusers"), 免訓練換聲=vc.env().is_file() and (vc.ROOT / "local/dit.pth").exists(), Blender=bool(engine.blender()), 高畫質3D=engine.env3d().is_file()))
    n = []
    if not r["python_ok"]:
        n.append("Python 太舊，要 3.10 以上")
    if not r["ffmpeg"]:
        n.append("pip install -r requirements/base.txt")
    if not r["ready"]["MV輸出"] or not r["ready"]["對歌詞與品質檢查"]:
        n.append("要做 MV 或檢查咬字、音準：pip install -r requirements/mv.txt（建議裝在 venv 裡）")
    if not r["uv"]:
        n.append("建議安裝 uv，獨立環境會自動用對的 Python 版本")
    if R and R < 7.5:
        n.append("記憶體不到 8 GB：換聲和 AI 唱歌可能會中途被系統關掉")
    if free < 20:
        n.append("硬碟空間不多，大型功能一次裝一個")
    if not g:
        n.append("沒有 NVIDIA 顯示卡：可以做，但會慢很多，開始前先告訴使用者時間")
    if not cc:
        n.append("沒有 C 編譯器：沒顯示卡時不能用高畫質 3D 的混合畫法")
    r["todo"] = n; return r


def main():
    utf8(); a = sys.argv[1:]
    if not a or a[0] in ("-h", "--help", "help"):
        print(__doc__); return
    k = a[0]
    try:
        if k == "doctor":
            print(json.dumps(doctor(), ensure_ascii=False, indent=1)); return
        if k == "plan":
            p = plans()
            if len(a) > 1 and a[1] not in p:
                raise MusicError("可以查：" + "、".join(p))
            print(json.dumps({**(p[a[1]] if len(a) > 1 else p), "next": "把大小、位置和時間告訴使用者，他同意後才執行 install … --yes"}, ensure_ascii=False, indent=1)); return
        if k == "install":
            k, a = "engine", ["engine", "install", *a[1:]]
        if k not in MAP:
            raise MusicError(f"沒有「{k}」這個功能。執行 ai_music.py --help 看清單。")
    except MusicError as e:
        sys.exit(f"錯誤：{e}")
    f = str(HERE / (MAP[k] + ".py"))
    if k == "film" and env_python("blender").is_file() and Path(sys.executable).resolve() != env_python("blender").resolve():
        import subprocess
        sys.exit(subprocess.run([str(env_python("blender")), f, *a[1:]]).returncode)
    sys.argv = [f, *a[1:]]; runpy.run_path(f, run_name="__main__")


if __name__ == "__main__":
    main()
