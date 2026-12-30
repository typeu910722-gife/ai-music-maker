"""共用：資料夾、設定、讀寫音檔、找 ffmpeg。"""
import json, os, re, shutil, subprocess, sys, wave
from pathlib import Path
import numpy as np

VERSION = "1.1.0"
SR = 44100
HOME = Path(os.environ.get("AI_MUSIC_HOME") or Path.home() / "ai-music")
CONFIG = HOME / "config.json"


class MusicError(Exception):
    """給使用者看得懂的錯誤，訊息會直接轉達。"""


def env_python(name):
    """每個大功能各有一個獨立的 Python 環境，不動使用者原本的"""
    return HOME / "engines" / name / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def reexec(name, *mods):
    """這個 Python 缺套件、而獨立環境已經裝好時，換過去重跑同一行"""
    import importlib.util as u
    py = env_python(name)
    if all(u.find_spec(m) for m in mods) or not py.is_file() or os.environ.get("AI_MUSIC_ENV") == name:
        return
    sys.exit(subprocess.run([str(py), *sys.argv], env={**os.environ, "AI_MUSIC_ENV": name}).returncode)


def utf8():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:
            pass


def config(**new):
    c = json.loads(CONFIG.read_text("utf-8")) if CONFIG.exists() else {}
    if new:
        c.update({k: v for k, v in new.items() if v is not None})
        HOME.mkdir(parents=True, exist_ok=True)
        CONFIG.write_text(json.dumps(c, ensure_ascii=False, indent=2), "utf-8")
    return c


def safe(name, fallback="music"):
    """檔名只留文字、數字、空白與 _ -，避免路徑跑到別的地方。"""
    s = re.sub(r"[^\w\- ]+", "", str(name or ""), flags=re.UNICODE).strip()[:60]
    return s or fallback


def outdir(sub="songs"):
    p = HOME / sub
    p.mkdir(parents=True, exist_ok=True)
    return p


def fresh(folder, stem, ext):
    p, i = Path(folder) / f"{stem}{ext}", 2
    while p.exists():
        p, i = Path(folder) / f"{stem} {i}{ext}", i + 1
    return p


def ffmpeg(required=True):
    p = os.environ.get("FFMPEG") or shutil.which("ffmpeg")
    if not p:
        try:
            import imageio_ffmpeg
            p = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            p = None
    if not p and required:
        raise MusicError("缺少 ffmpeg（處理 MP3 與手機錄音用）。請執行：pip install imageio-ffmpeg")
    return p


def load(path, sr=SR, mono=False):
    """任何格式都讀成 float32，形狀 (聲道, 取樣點)。"""
    path = Path(path)
    if not path.is_file():
        raise MusicError(f"找不到音檔：{path}")
    r = subprocess.run([ffmpeg(), "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "2", "-ar", str(sr), "-"], capture_output=True)
    if r.returncode or not r.stdout:
        raise MusicError(f"讀不出這個音檔：{path.name}（{r.stderr.decode('utf-8', 'ignore')[-160:].strip()}）")
    x = np.frombuffer(r.stdout, "<f4").reshape(-1, 2).T.astype(np.float64)
    return x.mean(0, keepdims=True) if mono else x                                           # 自己平均：ffmpeg 併成單聲道會大 1.4 倍


def save_wav(path, x, sr=SR, bits=16):
    x = np.atleast_2d(x)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    if bits == 24:
        i = np.clip(x.T * 8388607, -8388608, 8388607).astype("<i4").reshape(-1, 1)
        data = i.view(np.uint8).reshape(-1, 4)[:, :3].tobytes()
    else:
        d = (np.random.default_rng(0).random(x.T.shape) - np.random.default_rng(1).random(x.T.shape))
        data = np.clip(np.round(x.T * 32767 + d * .5), -32768, 32767).astype("<i2").tobytes()
    with wave.open(str(path), "wb") as w:
        w.setnchannels(x.shape[0]); w.setsampwidth(bits // 8); w.setframerate(sr); w.writeframes(data)
    return Path(path)


def encode(wav, out, tags=None):
    """WAV 轉 mp3 / ogg / flac / m4a。"""
    out = Path(out)
    codec = {".mp3": ["-c:a", "libmp3lame", "-b:a", "320k", "-id3v2_version", "3"], ".ogg": ["-c:a", "libvorbis", "-q:a", "7"],
             ".flac": ["-c:a", "flac"], ".m4a": ["-c:a", "aac", "-b:a", "256k"]}[out.suffix]
    meta = [a for k, v in (tags or {}).items() if v for a in ("-metadata", f"{k}={v}")]
    r = subprocess.run([ffmpeg(), "-y", "-v", "error", "-i", str(wav), *meta, *codec, str(out)], capture_output=True)
    if r.returncode:
        raise MusicError(f"轉檔失敗：{r.stderr.decode('utf-8', 'ignore')[-200:]}")
    return out
