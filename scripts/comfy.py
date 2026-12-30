"""用使用者電腦上正在跑的 ComfyUI 畫格（有顯示卡時最快）。只送工作、不重開、不改設定，輸出放在自己的子資料夾 ai-music/。
  python comfy.py info
  python comfy.py paint 分鏡.json [--shots 3,4] [--redo] [--seed 5]     畫 cels/<鏡號>.png
  python comfy.py animate 分鏡.json --shots 23                         實驗功能：Wan 2.2 讓畫格真的動，輸出 clips/<鏡號>.mp4
網址預設 http://127.0.0.1:8188，可用環境變數 COMFYUI_URL 指定。"""
import argparse, json, os, sys, time, urllib.error, urllib.parse, urllib.request, uuid, zlib
from pathlib import Path
from common import MusicError, utf8

URL = os.environ.get("COMFYUI_URL", "http://127.0.0.1:8188").rstrip("/")
CKPT = "animagine-xl-4.0-opt.safetensors"
WAN = dict(unet="wan2.2_ti2v_5B_fp16.safetensors", clip="umt5_xxl_fp8_e4m3fn_scaled.safetensors", vae="wan2.2_vae.safetensors", lora="Wan22_TI2V_5B_Turbo_lora_rank_64_fp16.safetensors")


def remote():
    return (urllib.parse.urlparse(URL).hostname or "") not in ("127.0.0.1", "localhost", "::1")


def req(path, body=None, raw=False, timeout=30, head=None):
    if body is not None and remote() and os.environ.get("COMFYUI_REMOTE_OK") != "1":              # 遠端：歌詞和畫面會離開這台電腦
        raise MusicError(f"ComfyUI 的網址是遠端（{URL}），分鏡描述和圖片會傳到那台主機。先告訴使用者並取得同意，再設定環境變數 COMFYUI_REMOTE_OK=1。")
    d = body if isinstance(body, (bytes, type(None))) else json.dumps(body).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(URL + path, d, head or {"Content-Type": "application/json"}), timeout=timeout) as r:
            b = r.read()
        return b if raw else json.loads(b or b"{}")
    except urllib.error.HTTPError as e:
        raise MusicError("ComfyUI 不接受這個工作：" + e.read().decode("utf-8", "ignore")[:400])
    except (OSError, ValueError):
        raise MusicError(f"連不到 ComfyUI（{URL}）。請使用者先把 ComfyUI 打開。")


def options(node, field):
    try:
        v = req("/object_info/" + node)[node]["input"]["required"][field]
        return v[0] if isinstance(v[0], list) else v[1].get("options", [])
    except (MusicError, KeyError, IndexError, AttributeError):
        return []


def info():
    try:
        s = req("/system_stats", timeout=3)
    except MusicError:
        return None
    d = (s.get("devices") or [{}])[0]
    ck = options("CheckpointLoaderSimple", "ckpt_name")
    return dict(url=URL, version=s.get("system", {}).get("comfyui_version"), gpu=d.get("name"), vram_gb=round(d.get("vram_total", 0) / 2 ** 30, 1), ram_free_gb=round(s.get("system", {}).get("ram_free", 0) / 2 ** 30, 1), checkpoint=next((x for x in ck if Path(x.replace("\\", "/")).name == CKPT), None),
                wan=all(x in options(*q) for x, q in ((WAN["unet"], ("UNETLoader", "unet_name")), (WAN["clip"], ("CLIPLoader", "clip_name")), (WAN["vae"], ("VAELoader", "vae_name")))))


def fetch_checkpoint():
    """把模型放進 ComfyUI 的 models/checkpoints。需要 COMFYUI_DIR 指出資料夾。"""
    d = os.environ.get("COMFYUI_DIR")
    if not d or not (Path(d) / "models").is_dir():
        raise MusicError("請用環境變數 COMFYUI_DIR 指出 ComfyUI 的資料夾（裡面有 models），才能把模型放進去。")
    p = Path(d) / "models" / "checkpoints" / CKPT
    import fetch
    fetch.hf("cagliostrolab/animagine-xl-4.0", CKPT, p)
    return str(p)


def submit(g):
    r = req("/prompt", dict(prompt=g, client_id=uuid.uuid4().hex))
    if r.get("node_errors"):
        raise MusicError("ComfyUI 的節點有問題：" + json.dumps(r["node_errors"], ensure_ascii=False)[:400])
    return r["prompt_id"]


def wait(pid, limit=7200):
    t, miss = time.time(), 0
    while time.time() - t < limit:
        try:
            h = req("/history/" + pid); miss = 0
        except MusicError:                                                                  # ComfyUI 被關掉就停下來回報，不自己重開
            miss += 1
            if miss > 5:
                raise MusicError("ComfyUI 中途關掉了，先問使用者是不是他關的，再決定要不要繼續。")
            time.sleep(4); continue
        if pid in h:
            if h[pid].get("status", {}).get("status_str") == "error":
                raise MusicError("ComfyUI 執行失敗：" + json.dumps(h[pid]["status"], ensure_ascii=False)[-400:])
            return [f for o in h[pid]["outputs"].values() for k in ("images", "video", "videos", "gifs") for f in o.get(k, [])]
        time.sleep(2)
    raise MusicError("ComfyUI 等太久沒有結果。")


def view(f):
    return req("/view?" + urllib.parse.urlencode(dict(filename=f["filename"], subfolder=f.get("subfolder", ""), type=f.get("type", "output"))), raw=True, timeout=300)


def upload(p, name):
    b = uuid.uuid4().hex
    d = b"".join(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in (("subfolder", "ai-music"), ("overwrite", "true"))) + f'--{b}\r\nContent-Disposition: form-data; name="image"; filename="{name}"\r\nContent-Type: image/png\r\n\r\n'.encode() + Path(p).read_bytes() + f"\r\n--{b}--\r\n".encode()
    r = req("/upload/image", d, head={"Content-Type": f"multipart/form-data; boundary={b}"}, timeout=120)
    return (r.get("subfolder", "") + "/" if r.get("subfolder") else "") + r["name"]


def N(k, **i):
    return dict(class_type=k, inputs=i)


def paint(fn, only=None, redo=False, seed=None):
    import cv2, numpy as np
    import anime, mv
    i = info()
    if not i:
        raise MusicError(f"連不到 ComfyUI（{URL}）。請使用者先把 ComfyUI 打開。")
    if not i["checkpoint"]:
        raise MusicError(f"ComfyUI 裡沒有 {CKPT}（6.9 GB）。使用者同意後用 engine.py install 2d --yes 下載。")
    b = mv.load_board(fn)
    out = []
    for s in b["shots"]:
        f = anime.cel(b, s)
        if only and s["id"] not in only or not s.get("anime") or s.get("cel") or f.exists() and not redo:
            continue
        q = seed if seed is not None else s.get("seed", zlib.crc32(s["id"].encode()) % 99999)
        g = {"1": N("CheckpointLoaderSimple", ckpt_name=i["checkpoint"]), "2": N("CLIPTextEncode", text=anime.NEG, clip=["1", 1]), "3": N("EmptyLatentImage", width=1344, height=768, batch_size=1), "4": N("CLIPTextEncode", text=anime.prompt_of(b, s), clip=["1", 1]),
             "5": N("KSampler", model=["1", 0], positive=["4", 0], negative=["2", 0], latent_image=["3", 0], seed=q, steps=28, cfg=5.0, sampler_name="euler_ancestral", scheduler="normal", denoise=1.0), "6": N("VAEDecode", samples=["5", 0], vae=["1", 2]), "7": N("SaveImage", images=["6", 0], filename_prefix=f"ai-music/{s['id']}")}
        im = cv2.imdecode(np.frombuffer(view(wait(submit(g))[0]), np.uint8), 1)[:, :, ::-1].copy()
        f.parent.mkdir(exist_ok=True)
        cv2.imwrite(str(f), anime.upscale(im)[:, :, ::-1])
        for k in ("_blink", "_talk", "_depth"):                                             # 換了新圖，舊的替換畫格就不能用了
            anime.cel(b, s, k).unlink(missing_ok=True)
        out.append(s["id"]); print(f"鏡頭 {s['id']} 畫好了", flush=True)
    return dict(painted=out)


def animate(fn, only, frames=49, size=(960, 544)):
    """實驗功能。8 GB 顯示卡很慢，先試一個鏡頭看時間再決定。"""
    import anime, mv
    i = info()
    if not i or not i["wan"]:
        raise MusicError("這台 ComfyUI 沒有 Wan 2.2 5B 的模型，請用 anime.py act 讓臉和頭髮動就好。")
    if i["ram_free_gb"] < 12:
        raise MusicError(f"電腦的記憶體只剩 {i['ram_free_gb']} GB，跑 Wan 會把整台電腦拖慢。請使用者先關掉其他程式。")
    b = mv.load_board(fn)
    lora = WAN["lora"] in options("LoraLoaderModelOnly", "lora_name")
    out = []
    for s in b["shots"]:
        if s["id"] not in only:
            continue
        im = upload(anime.cel(b, s), f"{s['id']}.png")
        g = {"1": N("UNETLoader", unet_name=WAN["unet"], weight_dtype="fp8_e4m3fn"), "3": N("ModelSamplingSD3", model=["2" if lora else "1", 0], shift=5.0), "4": N("CLIPLoader", clip_name=WAN["clip"], type="wan", device="default"), "5": N("VAELoader", vae_name=WAN["vae"]),
             "6": N("CLIPTextEncode", text="photo, realistic, 3d render, static, blurry, text, watermark, deformed hands, extra limbs, morphing, flicker", clip=["4", 0]), "7": N("CLIPTextEncode", text=(s.get("film") or s["anime"]) + " 2D Japanese anime style, cel shaded, clean line art, smooth natural animation.", clip=["4", 0]),
             "10": N("LoadImage", image=im), "11": N("ImageScale", image=["10", 0], upscale_method="lanczos", width=size[0], height=size[1], crop="center"), "12": N("Wan22ImageToVideoLatent", vae=["5", 0], width=size[0], height=size[1], length=frames, batch_size=1, start_image=["11", 0]),
             "13": N("KSampler", model=["3", 0], positive=["7", 0], negative=["6", 0], latent_image=["12", 0], seed=5, steps=4 if lora else 20, cfg=1.0 if lora else 5.0, sampler_name="uni_pc", scheduler="simple", denoise=1.0),
             "14": N("VAEDecodeTiled", samples=["13", 0], vae=["5", 0], tile_size=512, overlap=64, temporal_size=32, temporal_overlap=8), "15": N("CreateVideo", images=["14", 0], fps=24.0), "16": N("SaveVideo", video=["15", 0], filename_prefix=f"ai-music/v_{s['id']}", format="mp4", **{"format.codec": "h264"})}
        if lora:
            g["2"] = N("LoraLoaderModelOnly", model=["1", 0], lora_name=WAN["lora"], strength_model=1.0)
        t = time.time()
        d = Path(b["_dir"]) / "clips"; d.mkdir(exist_ok=True)
        (d / f"{s['id']}.mp4").write_bytes(view(wait(submit(g))[0]))
        out.append(s["id"]); print(f"鏡頭 {s['id']} 動起來了（{time.time() - t:.0f} 秒）", flush=True)
    return dict(animated=out)


def main():
    utf8()
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("cmd", choices=["info", "paint", "animate"]); a.add_argument("file", nargs="?"); a.add_argument("--shots"); a.add_argument("--redo", action="store_true"); a.add_argument("--seed", type=int)
    o = a.parse_args()
    sh = o.shots.split(",") if o.shots else None
    try:
        r = info() or dict(running=False, url=URL) if o.cmd == "info" else paint(o.file, sh, o.redo, o.seed) if o.cmd == "paint" else animate(o.file, sh or [])
        print(json.dumps(r, ensure_ascii=False, indent=1))
    except MusicError as e:
        sys.exit(f"錯誤：{e}")


if __name__ == "__main__":
    main()
