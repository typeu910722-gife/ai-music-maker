"""日系動畫畫格：用免費開源的動畫模型（Animagine XL 4.0 + SDXL-Lightning，都是 OpenRAIL++ 授權）在自己的電腦上畫。
  python anime.py setup                         下載模型（約 7.5 GB，只要一次）
  python anime.py test  "提示詞" -o 圖.png       試畫一張
  python anime.py paint 分鏡.json [--shots 4,7] [--redo] [--seed 5]    畫每個鏡頭的畫格，存在 cels/
  python anime.py act   分鏡.json [--shots 4,7]  補畫眨眼、張嘴，並算出景深，讓畫格可以動
畫好之後用 mv.py sheet / render，就會自動改用這些畫格。
需要：pip install torch diffusers transformers accelerate peft opencv-python-headless"""
import argparse, json, math, os, sys, time, urllib.request, zlib
from pathlib import Path
import numpy as np
from common import HOME, MusicError, utf8

HF = "https://huggingface.co/"
FILES = {"animagine.safetensors": HF + "cagliostrolab/animagine-xl-4.0/resolve/main/animagine-xl-4.0-opt.safetensors", "lightning8.safetensors": HF + "ByteDance/SDXL-Lightning/resolve/main/sdxl_lightning_8step_lora.safetensors",
         "depth/config.json": HF + "depth-anything/Depth-Anything-V2-Small-hf/resolve/main/config.json", "depth/model.safetensors": HF + "depth-anything/Depth-Anything-V2-Small-hf/resolve/main/model.safetensors",
         "depth/preprocessor_config.json": HF + "depth-anything/Depth-Anything-V2-Small-hf/resolve/main/preprocessor_config.json", "esr.pth": "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.5.0/realesr-animevideov3.pth"}
QUAL = "safe, official art, anime screencap, sharp lineart, cel shading, high contrast, vivid colors, masterpiece, high score, great score, absurdres"
KID = "fully clothed, long-sleeved school tracksuit, long pants, wholesome, elementary school"
SIZE = (1344, 768)
CONF = ["unet/config.json", "vae/config.json", "text_encoder/config.json", "text_encoder_2/config.json"] + [f"{t}/{f}" for t in ("tokenizer", "tokenizer_2") for f in ("merges.txt", "vocab.json", "special_tokens_map.json", "tokenizer_config.json")]
FILES.update({f"config/{c}": HF + "cagliostrolab/animagine-xl-4.0/resolve/main/" + c for c in CONF})
NEG = "nsfw, sensitive, lowres, bad anatomy, bad hands, extra digits, missing fingers, text, watermark, signature, worst quality, low quality, low score, bad score, average score, blurry, sketch, washed out, multiple views"
CFG, CFG_STEPS = 2.5, 8                                                                    # 聽話程度；趕時間可把第二個數字改成 4，一張快三成但線條較糊
_P = {}


def models():
    return Path(os.environ.get("AI_MUSIC_MODELS") or HOME / "models")


def setup():
    for k, u in FILES.items():
        p = models() / k
        if p.exists():
            continue
        p.parent.mkdir(parents=True, exist_ok=True)
        t = p.with_suffix(p.suffix + ".part")
        print(f"下載 {k} …", flush=True)
        with urllib.request.urlopen(u) as r, open(t, "wb") as f:
            while (b := r.read(1 << 22)):
                f.write(b)
        os.replace(t, p)
    return dict(folder=str(models()), ready=True)


def torch_():
    try:
        import torch
        return torch
    except ImportError:
        raise MusicError("要畫日系動畫，請先安裝：pip install torch diffusers transformers accelerate peft opencv-python-headless")


def has_torch():
    import importlib.util
    return importlib.util.find_spec("torch") is not None


def device():
    t = torch_()
    if t.cuda.is_available():
        return "cuda", t.float16
    if getattr(t.backends, "mps", None) and t.backends.mps.is_available():
        return "mps", t.float16
    return "cpu", t.bfloat16


def release(k):
    import gc
    _P.pop(k, None)
    gc.collect()
    if sys.platform.startswith("linux"):
        import ctypes
        ctypes.CDLL("libc.so.6").malloc_trim(0)                                            # 把空出來的記憶體真的還給系統


def st_open(f):
    """直接讀 safetensors 檔，一次只讀一個權重。"""
    import struct
    h = open(f, "rb")
    n = struct.unpack("<Q", h.read(8))[0]
    return h, {k: v for k, v in json.loads(h.read(n)).items() if k != "__metadata__"}, 8 + n


def st_get(h, meta, base, k):
    t = torch_()
    a, b = meta[k]["data_offsets"]
    h.seek(base + a)
    buf = bytearray(h.read(b - a))
    return t.frombuffer(buf, dtype=dict(F16=t.float16, F32=t.float32, BF16=t.bfloat16, F64=t.float64)[meta[k]["dtype"]]).reshape(meta[k]["shape"])


def unet_file(src, lora, out, base, dt):
    """邊讀、邊合併加速 LoRA、邊寫，記憶體只用幾百 MB。"""
    import struct
    t = torch_()
    from diffusers import StableDiffusionXLPipeline, UNet2DConditionModel
    from diffusers.loaders.single_file_utils import convert_ldm_unet_checkpoint
    cfg = UNet2DConditionModel.load_config(str(Path(base) / "unet"))
    h, meta, off = st_open(src)
    ks = [k for k in meta if k.startswith("model.diffusion_model.")]
    name = {int(v): k for k, v in convert_ldm_unet_checkpoint({k: t.tensor(i) for i, k in enumerate(ks)}, config=cfg).items()}
    lo, al = StableDiffusionXLPipeline.lora_state_dict(str(lora), unet_config=type("C", (), cfg)())[:2]
    al, pair = al or {}, {}
    for k, v in lo.items():
        for e, w in ((".lora_A.weight", 0), (".lora.down.weight", 0), (".lora_down.weight", 0), (".lora_B.weight", 1), (".lora.up.weight", 1), (".lora_up.weight", 1)):
            if k.endswith(e):
                pair.setdefault(k[: -len(e)].removeprefix("unet."), [None, None, 1.0])[w] = v
    for k, v in al.items():
        q = k.removeprefix("unet.").removesuffix(".alpha")
        if q in pair:
            pair[q][2] = float(v) / pair[q][0].shape[0]
    out.mkdir(parents=True, exist_ok=True)
    dn = {t.float16: "F16", t.bfloat16: "BF16"}[dt]
    hd, pos = {}, 0
    for i, k in enumerate(ks):
        n = 2 * int(np.prod(meta[k]["shape"]))
        hd[name[i]] = dict(dtype=dn, shape=meta[k]["shape"], data_offsets=[pos, pos + n]); pos += n
    j = json.dumps(hd).encode(); j += b" " * (-len(j) % 8)
    used, tmp = 0, out / "unet.part"
    with open(tmp, "wb") as w:
        w.write(struct.pack("<Q", len(j))); w.write(j)
        for i, k in enumerate(ks):
            x = st_get(h, meta, off, k).float()
            q = pair.get(name[i].removesuffix(".weight")) if name[i].endswith(".weight") else None
            if q:
                d, u, sc = q[0].float(), q[1].float(), q[2]
                x += (u.flatten(1) @ d.flatten(1)).reshape(x.shape) * sc; used += 1
            w.write(x.to(dt).view(t.uint8).numpy().tobytes())
    h.close()
    if used < len(pair) * .95:
        raise MusicError(f"加速 LoRA 只合併了 {used}/{len(pair)}，格式不合")
    os.replace(tmp, out / "diffusion_pytorch_model.safetensors")
    (out / "config.json").write_text(json.dumps(cfg))


def load_unet(out, dt):
    t = torch_()
    from diffusers import UNet2DConditionModel
    with t.device("meta"):
        u = UNet2DConditionModel.from_config(UNet2DConditionModel.load_config(str(out / "unet")))
    h, meta, off = st_open(out / "unet/diffusion_pytorch_model.safetensors")
    for k in meta:                                                                         # 逐個放進去，不會同時有兩份
        m, _, leaf = k.rpartition(".")
        setattr(u.get_submodule(m), leaf, t.nn.Parameter(st_get(h, meta, off, k).to(dt), requires_grad=False))
    h.close()
    return u.eval()


def prepare():
    """第一次使用：把模型拆成幾塊、合併加速用的 LoRA 存起來。之後每塊單獨載入，8 GB 記憶體也跑得動。"""
    import gc
    out, m = models() / "anime", models()
    if (out / "done").exists():
        return out
    if not (m / "animagine.safetensors").exists():
        raise MusicError("還沒下載動畫模型，請先執行 anime.py setup")
    t = torch_()
    from diffusers import AutoencoderKL
    from diffusers.loaders.single_file_utils import convert_open_clip_checkpoint, convert_ldm_clip_checkpoint
    from safetensors import safe_open
    from transformers import CLIPTextConfig, CLIPTextModel, CLIPTextModelWithProjection, CLIPTokenizer
    base, dt, f = str(m / "config"), device()[1], str(m / "animagine.safetensors")
    print("整理模型中，只有第一次需要，約幾分鐘…", flush=True)
    for sub in ("tokenizer", "tokenizer_2"):
        CLIPTokenizer.from_pretrained(base, subfolder=sub).save_pretrained(out / sub)
    with safe_open(f, "pt") as h:
        ks = list(h.keys())
        sd = {k: h.get_tensor(k) for k in ks if k.startswith("conditioner.")}
    for sub, cls, conv in (("text_encoder", CLIPTextModel, lambda c: convert_ldm_clip_checkpoint(dict(sd), remove_prefix="conditioner.embedders.0.transformer.")), ("text_encoder_2", CLIPTextModelWithProjection, None)):
        cfg = CLIPTextConfig.from_pretrained(base, subfolder=sub)
        md = cls(cfg)
        w = conv(cfg) if conv else convert_open_clip_checkpoint(md, dict(sd), prefix="conditioner.embedders.1.model.")
        want = md.state_dict()
        fix = {k: v for k, v in w.items() if k in want} or {k.removeprefix("text_model."): v for k, v in w.items()}
        miss, extra = md.load_state_dict(fix, strict=False)
        miss = [k for k in miss if "position_ids" not in k]
        if miss:
            raise MusicError(f"模型格式不合，缺少 {len(miss)} 個權重，請更新 diffusers 與 transformers")
        md.to(dt).save_pretrained(out / sub); del md, w; gc.collect()
    del sd; gc.collect()
    if not (out / "vae/config.json").exists():
        v = AutoencoderKL.from_single_file(f, config=base, subfolder="vae", torch_dtype=t.float32)
        v.save_pretrained(out / "vae"); del v; gc.collect()
    unet_file(f, m / "lightning8.safetensors", out / "unet", base, dt)
    (out / "done").write_text("ok")
    return out


def part(name):
    """需要哪一塊才載入哪一塊；文字編碼器和繪圖模型不同時留在記憶體。"""
    import gc
    t = torch_()
    out, (d, dt) = prepare(), device()
    if name == "text":
        if "text" not in _P:
            from transformers import CLIPTextModel, CLIPTextModelWithProjection, CLIPTokenizer
            _P["text"] = [(CLIPTokenizer.from_pretrained(out / f"tokenizer{x}"), c.from_pretrained(out / f"text_encoder{x}", torch_dtype=dt).eval().to(d)) for x, c in (("", CLIPTextModel), ("_2", CLIPTextModelWithProjection))]
        return _P["text"]
    _P.pop("text", None); gc.collect()
    if name not in _P:
        from diffusers import AutoencoderKL
        if name == "unet":
            _P["unet"] = load_unet(out, dt).to(d)
        else:
            vt = t.bfloat16 if d == "cpu" else t.float32
            _P["vae"] = AutoencoderKL.from_pretrained(out / "vae", torch_dtype=vt).eval().to(d)
            _P["vae"].enable_tiling()
    return _P[name]


def encode(prompts):
    """提示詞可以很長：每 75 個詞切一段再接起來，後面的品質詞才不會被切掉。"""
    c = _P.setdefault("enc", {})
    todo = [q for q in dict.fromkeys(prompts) if q not in c]
    if todo:
        t = torch_()
        te = part("text")
        for q in todo:
            hs, pooled = [], None
            for tok, enc in te:
                ids = tok(q, add_special_tokens=False, truncation=False, verbose=False).input_ids
                ch = [ids[i:i + 75] for i in range(0, max(1, len(ids)), 75)]
                n = max(len(ch), len(hs) and hs[0].shape[1] // 77)
                pad = tok.pad_token_id if tok.pad_token_id is not None else tok.eos_token_id
                x = t.tensor([[tok.bos_token_id, *k, tok.eos_token_id, *[pad] * (75 - len(k))] for k in ch + [[]] * (n - len(ch))], device=enc.device)
                with t.inference_mode():
                    o = enc(x, output_hidden_states=True)
                hs.append(o.hidden_states[-2].reshape(1, -1, o.hidden_states[-2].shape[-1]))
                pooled = o[0][:1]
            L = min(h.shape[1] for h in hs)
            c[q] = (t.cat([h[:, :L] for h in hs], -1), pooled)
    return [c[q] for q in prompts]


def to_latent(im):
    """0~255 的 RGB 陣列 → 半成品（給 draw 的 init 用）"""
    t = torch_()
    v = part("vae")
    x = t.from_numpy(im.astype(np.float32) / 127.5 - 1).permute(2, 0, 1)[None]
    with t.inference_mode():
        return v.encode(x.to(v.device, v.dtype)).latent_dist.mode().float().cpu() * v.config.scaling_factor


def draw(prompt, seed, size=SIZE, steps=8, init=None, strength=.5, latent=False, cfg=None, cfg_steps=None):
    """init = 0~255 的 RGB 陣列（或 to_latent 的結果）時，照著它改畫；latent=True 只回傳還沒上色成圖的半成品"""
    t = torch_()
    from diffusers import EulerDiscreteScheduler
    (e, pe), (ne, npe) = encode([prompt, NEG])
    z = None if init is None else to_latent(init) if isinstance(init, np.ndarray) else init
    cfg, cfg_steps = CFG if cfg is None else cfg, CFG_STEPS if cfg_steps is None else cfg_steps
    u, (d, dt) = part("unet"), device()
    sc = EulerDiscreteScheduler(beta_start=.00085, beta_end=.012, beta_schedule="scaled_linear", timestep_spacing="trailing", prediction_type="epsilon", steps_offset=1)
    sc.set_timesteps(steps, device="cpu")
    w, h = size
    g = t.Generator("cpu").manual_seed(int(seed))
    nz = t.randn(1, 4, h // 8, w // 8, generator=g)
    ts = sc.timesteps
    if init is None:
        x = nz * sc.init_noise_sigma
    else:
        k = max(1, round(steps * strength))
        ts = ts[-k:]
        sc.set_begin_index(steps - k)
        x = sc.add_noise(z, nz, ts[:1])
    ids = t.tensor([[h, w, 0, 0, h, w]], dtype=dt, device=d)
    with t.inference_mode():
        for i, q in enumerate(ts):
            f = lambda a, b: u(sc.scale_model_input(x, q).to(d, dt), q.to(d), encoder_hidden_states=a.to(d, dt), added_cond_kwargs=dict(text_embeds=b.to(d, dt), time_ids=ids)).sample.float().cpu()
            n = f(e, pe)
            if cfg > 1 and i < cfg_steps:
                m = f(ne, npe)
                n = m + cfg * (n - m)
            x = sc.step(n, q, x).prev_sample
    return x if latent else develop(x)


def develop(x):
    t = torch_()
    v = part("vae")
    with t.inference_mode():
        y = v.decode(x.to(v.device, v.dtype) / v.config.scaling_factor).sample[0]
    return (y.float().clamp(-1, 1).permute(1, 2, 0).cpu().numpy() * 127.5 + 127.5).round().astype(np.uint8)


def upscale(a, w=1920, h=1080):
    """動畫專用放大（Real-ESRGAN animevideo-v3），線條會更銳利。"""
    import cv2
    f = models() / "esr.pth"
    if f.exists() and has_torch():                                                          # 沒裝 PyTorch（只用 ComfyUI 畫）就用一般放大
        t = torch_()
        from torch import nn
        if "esr" not in _P:
            sd = t.load(f, map_location="cpu", weights_only=True)["params"]
            L = [nn.Conv2d(3, 64, 3, 1, 1), nn.PReLU(64)]
            for _ in range(16):
                L += [nn.Conv2d(64, 64, 3, 1, 1), nn.PReLU(64)]
            net = nn.ModuleDict(dict(body=nn.ModuleList(L + [nn.Conv2d(64, 48, 3, 1, 1)])))
            net.load_state_dict(sd); _P["esr"] = net.eval()
        x = t.from_numpy(a.astype(np.float32) / 255).permute(2, 0, 1)[None]
        with t.inference_mode():
            y = x
            for q in _P["esr"]["body"]:
                y = q(y)
            y = nn.functional.pixel_shuffle(y, 4) + nn.functional.interpolate(x, scale_factor=4, mode="nearest")
        a = (y[0].clamp(0, 1).permute(1, 2, 0).numpy() * 255).round().astype(np.uint8)
    H, W = a.shape[:2]
    k = max(w / W, h / H)
    a = cv2.resize(a, (round(W * k), round(H * k)), interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC)
    y0, x0 = (a.shape[0] - h) // 2, (a.shape[1] - w) // 2
    return a[y0:y0 + h, x0:x0 + w]


# ---------- 分鏡 ----------
def prompt_of(b, s):
    """人物數量放最前面，再來是角色固定特徵、這個鏡頭的動作與場景。角色特徵每次都一樣，所以人會一致。"""
    if s.get("anime_full"):
        return s["anime_full"]
    A = s.get("anime_cast", [[a["who"], a.get("age", "adult")] for a in s.get("actors", [])])
    look, kid = [], False
    for w, age in A:
        d = b["cast"][w].get("anime", {})
        look.append(d[age] if isinstance(d, dict) else d); kid |= age == "child"
    n = {"f": 0, "m": 0}
    for w, _ in A:
        n[b["cast"][w].get("body", "f")] += 1
    cnt = ", ".join(x for x in (f"{n['f']}girl{'s' if n['f'] > 1 else ''}" if n["f"] else "", f"{n['m']}boy{'s' if n['m'] > 1 else ''}" if n["m"] else "", "solo" if len(A) == 1 else "") if x) or "no humans, scenery"
    return ", ".join(x for x in (cnt, s.get("anime", ""), *look, KID if kid else "", b.get("anime_look", ""), QUAL) if x)


def cel(b, s, k=""):
    return Path(b["_dir"]) / "cels" / f"{s['id']}{k}.png"


def paint(fn, only=None, redo=False, seed=None, steps=8):
    import cv2
    import mv
    b = mv.load_board(fn)
    done = []
    todo = [s for s in b["shots"] if (not only or s["id"] in only) and (s.get("anime") or s.get("anime_full")) and not s.get("cel") and (redo or not cel(b, s).exists())]
    encode([NEG] + [prompt_of(b, s) for s in todo])                                                # 先把全部提示詞編碼完，再載入繪圖模型
    small = device()[0] == "cpu"                                                           # 一般電腦：先畫 6 張半成品，再一起完稿，兩個大模型不會同時佔記憶體
    n = 6 if small else 1
    for i in range(0, len(todo), n):
        part_, t0 = [], time.time()
        for s in todo[i:i + n]:
            sd = seed if seed is not None else s.get("seed", zlib.crc32(s["id"].encode()) % 100000)
            part_.append((s, sd, draw(prompt_of(b, s), sd, steps=steps, latent=True)))
        if small:
            release("unet")
        for s, sd, x in part_:
            f = cel(b, s)
            f.parent.mkdir(exist_ok=True)
            cv2.imwrite(str(f), upscale(develop(x))[:, :, ::-1])
            for k in ("_blink", "_talk", "_depth"):
                cel(b, s, k).unlink(missing_ok=True)
            done.append(s["id"]); print(f"鏡頭 {s['id']} 畫好了（seed {sd}）", flush=True)
        if small:
            release("vae")
        print(f"進度 {len(done)}/{len(todo)}，這批平均一張 {(time.time() - t0) / len(part_):.0f} 秒", flush=True)
    return dict(painted=done, folder=str(Path(b["_dir"]) / "cels"), next="把每張打開來看：人數、手、臉、服裝對不對。不對的用 --shots 鏡號 --redo --seed 別的數字重畫")


def depth(a):
    import cv2
    t = torch_()
    if "dep" not in _P:
        from transformers import AutoModelForDepthEstimation
        _P["dep"] = AutoModelForDepthEstimation.from_pretrained(str(models() / "depth")).eval()
    x = cv2.resize(a, (924, 518), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
    x = (x - [.485, .456, .406]) / [.229, .224, .225]
    with t.inference_mode():
        d = _P["dep"](t.from_numpy(x.astype(np.float32)).permute(2, 0, 1)[None]).predicted_depth[0].numpy()
    d = (d - np.percentile(d, 1)) / max(1e-6, np.percentile(d, 99) - np.percentile(d, 1))
    d = cv2.dilate(np.clip(d, 0, 1), np.ones((9, 9)))                                      # 近的物體邊緣外擴一點，移動時才不會撕裂
    return cv2.resize(cv2.GaussianBlur(d, (0, 0), 4), (a.shape[1], a.shape[0]))


def shut(a, eyes):
    """把眼睛閉起來：用旁邊的膚色蓋掉眼睛，再畫一條睫毛弧線。eyes = [[中心x,y,半寬,半高],[...]]，1920x1080 座標。"""
    import cv2
    ang = 0
    if len(eyes) == 2:
        (l, r) = sorted(eyes)
        ang = math.atan2(r[1] - l[1], r[0] - l[0])
    o = a.astype(np.float32)
    for i, (x, y, w, h) in enumerate(sorted(eyes)):
        W, H = int(w * 2.2), int(h * 2.6)
        x0, y0, x1, y1 = max(0, int(x - W)), max(0, int(y - H)), min(a.shape[1], int(x + W)), min(a.shape[0], int(y + H))
        c = a[y0:y1, x0:x1].astype(np.float32)
        yy, xx = np.mgrid[y0:y1, x0:x1].astype(np.float32)
        u = ((xx - x) * math.cos(ang) + (yy - y) * math.sin(ang)) / w; v = (-(xx - x) * math.sin(ang) + (yy - y) * math.cos(ang)) / h
        side = 1 if len(eyes) == 1 or i else -1
        lum = c.mean(-1)
        ring = (u * side < -1.22) & (u * side > -1.85) & (np.abs(v) < .55)                  # 眼皮的顏色取鼻樑旁邊，陰影裡的臉才不會補錯色
        k = np.median(c[ring][lum[ring] >= np.percentile(lum[ring], 40)], axis=0)
        m = np.clip((1.20 - np.sqrt(u * u + v * v * np.where(v < 0, .90, .80))) / .10, 0, 1)
        keep = (lum < k.mean() * .5) & ((v < -.70) | (u * side > .92))                       # 瀏海和鬢角不要蓋掉
        keep = cv2.dilate(keep.astype(np.uint8), np.ones((3, 3))) > 0
        m = cv2.GaussianBlur((m * ~keep).astype(np.float32), (0, 0), max(.8, w * .015))[..., None]
        c = c * (1 - m) + k * m
        S = 4                                                                               # 睫毛線放大四倍畫再縮小，邊緣才平滑
        L = np.zeros(((y1 - y0) * S, (x1 - x0) * S), np.uint8)
        T = np.linspace(-1.08, 1.12, 40)
        up = [(t * side, .42 + .34 * (1 - t * t) - .05 * t) for t in T]; dn = [(t * side, .42 + .34 * (1 - t * t) - .05 * t + .06 + .20 * max(0, 1 - ((t - .35) / 1.1) ** 2)) for t in T]
        q = [(X * w * math.cos(ang) - Y * h * math.sin(ang) + x - x0, X * w * math.sin(ang) + Y * h * math.cos(ang) + y - y0) for X, Y in up + dn[::-1]]
        cv2.fillPoly(L, [np.int32(np.array(q) * S)], 255)
        for t0 in (.62, .86, 1.06):                                                         # 眼尾兩三根睫毛
            X, Y = t0 * side, .50 + .30 * (1 - t0 * t0)
            f = lambda X, Y: (int((X * w * math.cos(ang) - Y * h * math.sin(ang) + x - x0) * S), int((X * w * math.sin(ang) + Y * h * math.cos(ang) + y - y0) * S))
            cv2.line(L, f(X, Y), f(X + .17 * side, Y + .30), 255, max(2, int(w * .05 * S)), cv2.LINE_AA)
        L = cv2.resize(L, (x1 - x0, y1 - y0), interpolation=cv2.INTER_AREA).astype(np.float32)[..., None] / 255
        c = c * (1 - L) + np.float32([26, 12, 18]) * L
        o[y0:y1, x0:x1] = c
    return o.round().astype(np.uint8)


def act(fn, only=None, redo=False):
    """眨眼、說話的替換畫格：只重畫臉的那一塊，再羽化貼回原圖，其他地方一個像素都不動。
    分鏡裡用 "face_box":[x,y,寬,高]（1920x1080 座標）指定要動的臉；沒寫就不動臉。"""
    import cv2
    import mv
    b = mv.load_board(fn)
    out = []

    def face_prompt(s, tag):
        who = s.get("anime_cast", [[q["who"], q.get("age", "adult")] for q in s.get("actors", [])])[0]
        look = b["cast"][who[0]]["anime"]
        look = look[who[1]] if isinstance(look, dict) else look
        return f"1{'girl' if b['cast'][who[0]].get('body', 'f') == 'f' else 'boy'}, solo, portrait, close-up, {tag}, {look}, {KID + ', ' if who[1] == 'child' else ''}{QUAL}"
    ACT = (("_blink", "closed eyes, eyelashes", .40, .30), ("_talk", "open mouth, singing", .78, .24))
    for s in b["shots"]:                                                                   # 有寫眼睛位置就用程式畫閉眼，又快又穩
        if s.get("eyes") and (not only or s["id"] in only) and cel(b, s).exists() and "blink" in s.get("acting", ["blink", "talk"]):
            cv2.imwrite(str(cel(b, s, "_blink")), shut(cv2.imread(str(cel(b, s)))[:, :, ::-1].copy(), s["eyes"])[:, :, ::-1])
    if not has_torch() or not (models() / "depth/model.safetensors").exists():
        return dict(ready=[], note="沒裝內建繪圖程式：只做了眨眼，沒有景深和對嘴。要完整版請跑 anime.py setup。")
    if not (models() / "animagine.safetensors").exists():
        ACT = ()                                                                            # 沒有繪圖模型就只算景深
    if ACT:
        encode([NEG] + [face_prompt(s, a[1]) for s in b["shots"] if s.get("face_box") and (not only or s["id"] in only) and cel(b, s).exists() for a in ACT if a[0][1:] in s.get("acting", ["blink", "talk"])])
    todo = [s for s in b["shots"] if (not only or s["id"] in only) and not s.get("cel") and cel(b, s).exists()]
    for s in todo:                                                                         # 先算完全部景深再畫臉，兩個模型不同時佔記憶體
        if redo or not cel(b, s, "_depth").exists():
            cv2.imwrite(str(cel(b, s, "_depth")), (depth(cv2.imread(str(cel(b, s)))[:, :, ::-1].copy()) * 255).astype(np.uint8))
    release("dep")
    jobs = []
    for s in todo:
        if s.get("face_box"):
            a = cv2.imread(str(cel(b, s)))[:, :, ::-1].copy()
            x, y, w, h = s["face_box"]
            m = min(int(max(w, h) * 1.5), 1080, 1920)
            cx, cy = x + w / 2, y + h / 2
            x0, y0 = int(np.clip(cx - m / 2, 0, 1920 - m)), int(np.clip(cy - m / 2, 0, 1080 - m))
            c = None
            for k, tag, cyy, hh in ACT:
                if k[1:] not in s.get("acting", ["blink", "talk"]) or k == "_blink" and s.get("eyes") or cel(b, s, k).exists() and not redo:
                    continue
                if c is None:
                    c = to_latent(cv2.resize(a[y0:y0 + m, x0:x0 + m], (768, 768), interpolation=cv2.INTER_AREA if m > 768 else cv2.INTER_CUBIC))
                jobs.append([s, k, tag, cyy, hh, (x0, y0, m), c])
    small = device()[0] == "cpu"
    if small:
        release("vae")                                                                      # 沒有顯示卡的電腦：畫圖和完稿兩個模型輪流佔記憶體
    for j in jobs:
        j[6] = draw(face_prompt(j[0], j[2]), 11, (768, 768), 8, j[6], j[0].get("act_strength", .62), latent=True)
        print(f"鏡頭 {j[0]['id']} {'眨眼' if j[1] == '_blink' else '唱歌'}畫好了", flush=True)
    if small and jobs:
        release("unet")
    for s, k, tag, cyy, hh, (x0, y0, m), z in jobs:
        a = cv2.imread(str(cel(b, s)))[:, :, ::-1].copy()
        x, y, w, h = s["face_box"]
        n = cv2.resize(develop(z), (m, m), interpolation=cv2.INTER_AREA if m < 768 else cv2.INTER_CUBIC)
        M = np.zeros((m, m), np.float32)
        cv2.ellipse(M, (int(x + w / 2 - x0), int(y - y0 + h * cyy)), (int(w * .50), int(h * hh * .62)), 0, 0, 360, 1, -1)
        M = cv2.GaussianBlur(M, (0, 0), max(2, w * .035))[..., None]
        a[y0:y0 + m, x0:x0 + m] = (a[y0:y0 + m, x0:x0 + m] * (1 - M) + n * M).round().astype(np.uint8)
        cv2.imwrite(str(cel(b, s, k)), a[:, :, ::-1])
    return dict(ready=[s["id"] for s in todo], faces=len(jobs))


def main():
    utf8()
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("cmd", choices=["setup", "test", "paint", "act"]); a.add_argument("file", nargs="?"); a.add_argument("-o", "--out", default="test.png"); a.add_argument("--shots"); a.add_argument("--redo", action="store_true"); a.add_argument("--seed", type=int); a.add_argument("--steps", type=int, default=8)
    o = a.parse_args()
    only = o.shots.split(",") if o.shots else None
    try:
        if o.cmd == "setup":
            r = setup()
        elif o.cmd == "test":
            import cv2
            t = time.time()
            cv2.imwrite(o.out, upscale(draw(o.file + ", " + QUAL, o.seed or 1, steps=o.steps))[:, :, ::-1])
            r = dict(file=o.out, seconds=round(time.time() - t))
        else:
            r = paint(o.file, only, o.redo, o.seed, o.steps) if o.cmd == "paint" else act(o.file, only, o.redo)
        print(json.dumps(r, ensure_ascii=False, indent=1))
    except MusicError as e:
        sys.exit(f"錯誤：{e}")


if __name__ == "__main__":
    main()
