"""免訓練換聲：用一小段清唱（20 秒以上）把導唱的人聲換成本人的聲音。使用 Seed-VC（GPL-3.0，另外下載，不包在 skill 裡）。
  python vc.py setup                                      下載程式、模型和獨立的 Python 環境（約 2.5 GB，有 NVIDIA 顯示卡再多約 3 GB）
  python vc.py ref 錄音.m4a -o 聲音樣本.wav                從錄音裡挑最乾淨、音域最完整的 24 秒
  python vc.py convert 導唱人聲.wav 聲音樣本.wav -o 換聲.wav [--steps 30] [--semi 0]
只能用使用者本人的聲音，而且要有本人的同意。沒有顯示卡也能跑，3 分鐘的歌大約要十幾分鐘到半小時。
套件裝在自己的環境裡，不會動到使用者原本的 Python；要指定別的 Python 就設環境變數 SEEDVC_PYTHON。"""
import argparse, json, os, shutil, subprocess, sys, time
from pathlib import Path
import numpy as np
from common import HOME, MusicError, load, save_wav, utf8

ROOT = Path(os.environ.get("SEEDVC_DIR") or HOME / "engines" / "seed-vc")
FILES = {"local/bigvgan/config.json": ("nvidia/bigvgan_v2_44khz_128band_512x", "config.json"), "local/bigvgan/bigvgan_generator.pt": ("nvidia/bigvgan_v2_44khz_128band_512x", "bigvgan_generator.pt"), "local/whisper/config.json": ("openai/whisper-small", "config.json"), "local/whisper/preprocessor_config.json": ("openai/whisper-small", "preprocessor_config.json"),
         "local/whisper/model.safetensors": ("openai/whisper-small", "model.safetensors"), "local/dit.pth": ("Plachta/Seed-VC", "DiT_seed_v2_uvit_whisper_base_f0_44k_bigvgan_pruned_ft_ema_v2.pth"), "local/dit.yml": ("Plachta/Seed-VC", "config_dit_mel_seed_uvit_whisper_base_f0_44k.yml"), "local/rmvpe.pt": ("lj1995/VoiceConversionWebUI", "rmvpe.pt"), "local/campplus.bin": ("funasr/campplus", "campplus_cn_common.bin")}


def env():
    d = ROOT.parent / "seed-vc-env"
    return Path(os.environ.get("SEEDVC_PYTHON") or d / ("Scripts/python.exe" if os.name == "nt" else "bin/python"))


def make_env():
    py = env()
    if py.is_file() and subprocess.run([str(py), "-c", "import torch, librosa, munch, transformers, soundfile"], capture_output=True).returncode == 0:
        return
    d = py.parents[1]; gpu = shutil.which("nvidia-smi"); ix = "https://download.pytorch.org/whl/" + ("cu128" if gpu else "cpu")
    uv = shutil.which("uv"); pip = [uv, "pip", "install", "--python", str(py)] if uv else [str(py), "-m", "pip", "install"]
    torch = ["torch", "torchaudio"] + ([] if sys.platform == "darwin" else ["--index-url", ix])
    for c in ([uv, "venv", "--allow-existing", "--python", "3.11", str(d)] if uv else [sys.executable, "-m", "venv", str(d)], [*pip, *torch],
              [*pip, "-r", str(Path(__file__).resolve().parent.parent / "requirements" / "voice-swap.txt")]):
        if subprocess.run(c).returncode:
            raise MusicError("換聲工具的套件沒有裝成功，看上面最後幾行的原因。")


def setup():
    make_env()
    ROOT.mkdir(parents=True, exist_ok=True)
    if not (ROOT / "inference.py").exists():
        import fetch
        fetch.repo("Plachtaa/seed-vc", ROOT)
    for k, (r, f) in FILES.items():
        import fetch
        fetch.hf(r, f, ROOT / k)
    return dict(folder=str(ROOT), ready=True)


def pick(rec, out, seconds=24):
    """去掉停頓，挑出音高涵蓋最廣、雜訊最少的連續段落"""
    sr = 44100; x = load(rec, sr, mono=True)[0].astype(np.float32); h = int(.02 * sr); n = len(x) // h
    e = np.sqrt((x[:n * h].reshape(n, h) ** 2).mean(1) + 1e-12); fl = np.percentile(e, 8); on = e > max(fl * 3, np.percentile(e, 95) * .06)
    k = np.convolve(on, np.ones(13), "same") > 0                                             # 前後各留一點，不切到子音和尾音
    ix = np.nonzero(k)[0]
    if len(ix) * h < 8 * sr:
        raise MusicError("能用的歌聲不到 8 秒，請使用者再錄一段清唱。")
    snr = 20 * np.log10(np.percentile(e, 90) / fl)
    y = np.concatenate([x[i * h:(i + 1) * h] for i in ix]); L = int(seconds * sr)
    if len(y) > L:
        try:
            import librosa
        except ImportError:                                                                 # 沒有 librosa 就跳過開頭說話的部分，直接取中間
            a = min(int(8 * sr), len(y) - L); y = y[a:a + L]; L = len(y)
    if len(y) > L:
        q = librosa.resample(y, orig_sr=sr, target_sr=16000); f0 = librosa.yin(q, fmin=70, fmax=800, sr=16000, frame_length=1024, hop_length=320); best = None
        for a in range(0, len(y) - L, sr):
            g = f0[int(a / sr * 50):int((a + L) / sr * 50)]; s = np.percentile(np.log2(g), 90) - np.percentile(np.log2(g), 10); s += .4 * (a > 5 * sr)   # 開頭常是說話，歌聲優先
            if best is None or s > best[0]:
                best = (s, a)
        y = y[best[1]:best[1] + L]
    y = y / np.abs(y).max() * .85
    save_wav(out, np.stack([y, y]), sr, 16); return dict(file=str(out), seconds=round(len(y) / sr, 1), noise_db=round(float(snr), 1), good=bool(snr > 25), note=None if snr > 25 else "背景有點吵，換出來可能會沙沙的，建議在安靜的地方重錄")


def best_ref(ref, out, sr=44100, want=11.0):
    """聲音樣本超過 12 秒時只取最飽滿的 11 秒。模型一次只能看 30 秒，樣本越長、留給歌的空間越少，要切更多段（實測短樣本快將近一倍，咬字和相似度差不多）"""
    x = load(ref, sr, mono=True)[0].astype(np.float32); x *= .12 / (np.abs(x).max() + 1e-9)       # 輸出音量跟著樣本走，樣本太大聲，換出來會破音
    if len(x) <= 12.5 * sr:
        save_wav(out, np.stack([x, x]), sr, 24); return out
    h = int(.05 * sr); n = len(x) // h; e = np.sqrt((x[:n * h].reshape(n, h) ** 2).mean(1) + 1e-12); on = (e > np.percentile(e, 90) * .12).astype(float); w = int(want / .05); c = np.convolve(on, np.ones(w), "valid")
    c = c / w - 3 * np.minimum(e[:len(c)], np.percentile(e, 90)) / np.percentile(e, 90) * .05; a = int(np.argmax(c)) * h; y = x[a:a + int(want * sr)].copy(); f = int(.02 * sr); y[:f] *= np.linspace(0, 1, f); y[-f:] *= np.linspace(1, 0, f)
    save_wav(out, np.stack([y, y]), sr, 24); return out


def split(x, sr, longest=16.0):
    """在停頓的地方切開；沒有聲音的地方不處理，省時間"""
    h = int(.02 * sr); n = len(x) // h; e = np.sqrt((x[:n * h].reshape(n, h) ** 2).mean(1) + 1e-12); on = e > np.percentile(e, 95) * .015; on = np.convolve(on, np.ones(15), "same") > 0
    d = np.diff(np.r_[0, on.astype(int), 0]); R = [[a, b] for a, b in zip(np.nonzero(d == 1)[0], np.nonzero(d == -1)[0])]; S = []
    for a, b in R:
        while (b - a) * .02 > longest:                                                      # 太長就在最安靜的地方再切
            k = a + int(longest * .5 / .02); m = a + int(longest / .02); c = k + int(np.argmin(np.convolve(e[k:m], np.ones(9) / 9, "same"))); S.append([a, c]); a = c
        if S and a - S[-1][1] < 25 and (b - S[-1][0]) * .02 < longest:
            S[-1][1] = b
        elif (b - a) * .02 > .25:
            S.append([a, b])
    return [(a * h, min(len(x), b * h)) for a, b in S]


def convert(src, ref, out, steps=30, semi=0, cfg=.7, backing=None, shift=None):
    """backing：伴奏，給了就先把音高線鎖到調內的音再唱。shift：[[開始秒, 結束秒, 半音], ...] 只移某一段"""
    import consent
    consent.need(ref)                                                                        # 沒有本人同意的聲音，一律不換
    if not (ROOT / "local/dit.pth").exists():
        raise MusicError("還沒下載換聲工具，先執行 vc.py setup。")
    try:
        import torch, munch, librosa                                                        # noqa: F401
    except ImportError:                                                                     # 這個 Python 沒有套件：換成專用環境再跑一次
        if not env().is_file() or Path(sys.executable).absolute() == env().absolute():
            raise MusicError("換聲工具的環境不完整，再執行一次 vc.py setup。")
        r = subprocess.run([str(env()), __file__, "convert", str(src), str(ref), "-o", str(out), "--steps", str(steps), f"--semi={semi}", "--cfg", str(cfg), *(["--backing", str(backing)] if backing else []), *(["--shift", json.dumps(shift)] if shift else [])])
        if r.returncode:
            raise MusicError("換聲沒有成功，看上面最後幾行的原因。")
        return dict(file=str(out))
    src, ref, out = (str(Path(p).resolve()) for p in (src, ref, out)); here = os.getcwd(); song_key = None
    if backing:
        import tune
        song_key = tune.key(load(backing, 44100, mono=True)[0]); print("伴奏的調：" + song_key["name"], flush=True)
    import torch, soundfile as sf
    sys.path.insert(0, str(ROOT)); os.chdir(ROOT)
    if not hasattr(torch.jit, "script"):                                                    # 新版 PyTorch 拿掉了這個加速功能，不影響結果
        torch.jit.script = lambda f=None, *a, **k: f
    import hf_utils
    m = {"rmvpe.pt": "local/rmvpe.pt", "campplus_cn_common.bin": "local/campplus.bin"}
    import yaml
    y = yaml.safe_load(open("local/dit.yml")); y["model_params"]["vocoder"]["name"] = str(ROOT / "local/bigvgan"); y["model_params"]["speech_tokenizer"]["name"] = str(ROOT / "local/whisper"); yaml.safe_dump(y, open("local/run.yml", "w"))
    hf_utils.load_custom_model_from_hf = lambda repo_id, model_filename="", config_filename=None: m[model_filename] if config_filename is None else ("local/dit.pth", "local/run.yml")
    if not torch.cuda.is_available():                                                       # 沒有顯示卡：新的 CPU 用 bf16 會快好幾倍；語音辨識模型改用一般精度
        import transformers
        fast = any(k in Path("/proc/cpuinfo").read_text() for k in ("amx_bf16", "avx512_bf16")) if Path("/proc/cpuinfo").exists() else False
        ac, wp = torch.autocast, transformers.WhisperModel.from_pretrained
        torch.autocast = lambda device_type="cpu", dtype=None, **k: ac(device_type, dtype=torch.bfloat16, enabled=fast)
        transformers.WhisperModel.from_pretrained = lambda n, **k: wp(n, **{**k, "torch_dtype": torch.float32})
    import inference
    got = {}
    inference.torchaudio.save = lambda p, w, sr, **k: got.update(w=w.numpy(), sr=sr)
    now = dict(t=0.0, n=0)

    def hook(m):
        m = list(m); f0 = m[2]

        def g(w, **k):                                                                      # 每段會叫兩次：先是樣本，再來才是要換的歌
            f = f0(w, **k); now["n"] += 1
            if now["n"] % 2 == 0:
                if song_key:
                    f = tune.tune_f0(f, song_key["scale"], song_key["offset"], .01).astype(np.float32)
                T = now["t"] + np.arange(len(f)) * .01
                for a_, b_, s_ in shift or []:
                    f = np.where((T >= a_) & (T < b_) & (f > 1), f * 2 ** (s_ / 12), f).astype(np.float32)
            return f
        m[2] = g; return tuple(m)
    lm, box = inference.load_models, {}                                                      # 模型只載入一次
    inference.load_models = lambda q: box.setdefault("m", None) or box.update(m=hook(lm(q))) or box["m"]
    a = argparse.Namespace(source=src, target=ref, output=str(ROOT / "local/out"), diffusion_steps=steps, length_adjust=1.0, inference_cfg_rate=cfg, f0_condition=True, auto_f0_adjust=False, semi_tone_shift=semi, checkpoint=None, config=None, fp16=torch.cuda.is_available())
    a.target = ref = best_ref(ref, str(Path(out + ".ref.wav")))
    t = time.time(); sr = 44100; x = load(src, sr, mono=True)[0].astype(np.float32); S = split(x, sr); pd = Path(out + ".parts"); key = f"{steps}_{semi}_{cfg}_{bool(backing)}_{shift}_{len(x)}_{len(S)}_{os.path.getsize(ref)}"
    if not (pd / "key.txt").exists() or (pd / "key.txt").read_text() != key:
        shutil.rmtree(pd, ignore_errors=True); pd.mkdir(parents=True); (pd / "key.txt").write_text(key)
    y = np.zeros(len(x), np.float32)
    for i, (p, q) in enumerate(S):                                                          # 一句一句換、換完就存，中斷了重跑會接著做
        f = pd / f"{i:03d}.npy"
        if not f.exists():
            s = str(pd / "in.wav"); save_wav(s, np.stack([x[p:q]] * 2), sr, 24); a.source = s; now.update(t=p / sr, n=0); got.clear(); inference.main(a); w = got["w"].reshape(-1)
            if got["sr"] != sr:
                import librosa
                w = librosa.resample(w, orig_sr=got["sr"], target_sr=sr)
            np.save(pd / "tmp.npy", w.astype(np.float32)); os.replace(pd / "tmp.npy", f)
        w = np.load(f)[:q - p]; n = int(.012 * sr); w[:n] *= np.linspace(0, 1, n); w[-n:] *= np.linspace(1, 0, n); y[p:p + len(w)] += w
        if (np.abs(w) > .99).mean() > .001:
            print(f"注意：第 {i + 1} 段有破音", flush=True)
        print(f"換聲 {i + 1}/{len(S)}，{time.time() - t:.0f} 秒", flush=True)
    os.chdir(here); save_wav(out, np.stack([y, y]), sr, 24); shutil.rmtree(pd, ignore_errors=True); Path(out + ".ref.wav").unlink(missing_ok=True)
    return dict(file=out, seconds=round(time.time() - t))


def sample(rec, out):
    import consent
    consent.need(rec); r = pick(rec, out); consent.derive(out, rec); return r


def main():
    utf8()
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("cmd", choices=["setup", "ref", "convert"]); a.add_argument("src", nargs="?"); a.add_argument("ref", nargs="?"); a.add_argument("-o", "--out", default="out.wav"); a.add_argument("--steps", type=int, default=30); a.add_argument("--backing", help="伴奏音檔：先把音高鎖準再唱"); a.add_argument("--shift", type=json.loads, help="只移某一段，例如 [[121,125,-12]]"); a.add_argument("--cfg", type=float, default=.7, help="越高咬字越清楚，太高會不自然"); a.add_argument("--semi", type=int, default=0)
    o = a.parse_args()
    try:
        r = setup() if o.cmd == "setup" else sample(o.src, o.out) if o.cmd == "ref" else convert(o.src, o.ref, o.out, o.steps, o.semi, o.cfg, o.backing, o.shift)
        print(json.dumps(r, ensure_ascii=False, indent=1))
    except MusicError as e:
        sys.exit(f"錯誤：{e}")


if __name__ == "__main__":
    main()
