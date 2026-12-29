"""同一條旋律換一種唱法（ACE-Step 1.5，MIT 授權）。直接在本機跑，不用另外開伺服器，新一點的 CPU 也只要幾分鐘。
  python sing.py setup                                                    下載模型（約 6.5 GB，只要一次）
  python sing.py make --plan 計畫.json --style "英文曲風" --lyrics 歌詞.txt --seconds 180 -o 歌.wav [--bpm 80 --key "E minor" --seed 1,2,3]
計畫.json 是 acestep.cpp 第一步（編曲規劃）輸出的檔案，裡面的 audio_codes 決定旋律；換 --seed 就是同旋律再唱一版。
沒有計畫檔時實測常常不唱歌詞，所以從零做歌請用 song.py。
  python sing.py redo 舊歌.wav --start 70 --end 130 …                      只重畫一段；實測歌詞容易漏字，結果一定要請使用者聽
需要：pip install torch diffusers transformers accelerate"""
import argparse, gc, json, os, sys, time, urllib.error, urllib.request
from pathlib import Path
import numpy as np
from anime import device, models, st_get, st_open, torch_
from common import MusicError, load, save_wav, utf8
from song import simp

HF = "https://huggingface.co/ACE-Step/Ace-Step1.5/resolve/main/"
DIT = "acestep-v15-turbo"
FILES = [f"{DIT}/config.json", f"{DIT}/silence_latent.pt", f"{DIT}/model.safetensors", "vae/config.json", "vae/diffusion_pytorch_model.safetensors"] + [f"Qwen3-Embedding-0.6B/{f}" for f in ("config.json", "tokenizer.json", "tokenizer_config.json", "special_tokens_map.json", "merges.txt", "vocab.json", "model.safetensors")]


def root():
    return models() / "acestep"


def setup():
    for f in FILES:
        p = root() / f
        if p.exists():
            continue
        p.parent.mkdir(parents=True, exist_ok=True)
        t = p.with_suffix(p.suffix + ".part")
        for i in range(8):
            try:
                with urllib.request.urlopen(HF + f) as r, open(t, "wb") as w:
                    while (b := r.read(1 << 22)):
                        w.write(b)
                os.replace(t, p); print("完成", f, flush=True)
                break
            except urllib.error.HTTPError as e:
                if e.code == 404 and f.endswith(("special_tokens_map.json", "merges.txt", "vocab.json")):
                    break
                if e.code != 429 or i == 7:
                    raise MusicError(f"下載 {f} 失敗（{e.code}）")
                time.sleep(int(e.headers.get("Retry-After") or 35))                       # 網站請我們等，就照它說的等
    return dict(folder=str(root()), ready=True)


REN = [(".q_proj.", ".to_q."), (".k_proj.", ".to_k."), (".v_proj.", ".to_v."), (".o_proj.", ".to_out.0."), (".q_norm.", ".norm_q."), (".k_norm.", ".norm_k.")]


def ren(k):
    for a, b in REN:
        k = k.replace(a, b)
    return k.replace("proj_in.1.", "proj_in_conv.").replace("proj_out.1.", "proj_out_conv.")


def module(cls, cfg, prefix, dt, extra=()):
    """只讀這個模組需要的權重，一個一個放進去，8 GB 記憶體也夠。"""
    import inspect
    t = torch_()
    names = set(inspect.signature(cls.__init__).parameters)
    m = cls(**{k: v for k, v in cfg.items() if k in names}) if prefix != "decoder." else None
    if m is None:
        with t.device("meta"):
            m = cls(**{k: v for k, v in cfg.items() if k in names})
    m = m.to(dt)
    h, meta, off = st_open(root() / DIT / "model.safetensors")
    own = dict(m.named_parameters()) | dict(m.named_buffers())
    todo = {ren(k[len(prefix):]): k for k in meta if k.startswith(prefix)} | {k: k for k in extra if k in meta}
    seen = set()
    for n, k in todo.items():
        if n not in own:
            raise MusicError(f"模型版本不合：多了 {n}，請更新 diffusers")
        a, _, leaf = n.rpartition(".")
        x = st_get(h, meta, off, k).to(dt)
        tgt = m.get_submodule(a) if a else m
        setattr(tgt, leaf, t.nn.Parameter(x, requires_grad=False) if leaf in dict(tgt.named_parameters(recurse=False)) else x); seen.add(n)
    h.close()
    miss = [k for k, _ in m.named_parameters() if k not in seen]
    if miss:
        raise MusicError(f"模型版本不合：少了 {miss[:3]}，請更新 diffusers")
    return m.eval()


def pipeline(codes=False):
    t = torch_()
    from diffusers import AceStepConditionEncoder, AceStepPipeline, AceStepTransformer1DModel, AutoencoderOobleck, FlowMatchEulerDiscreteScheduler
    from diffusers.pipelines.ace_step import AceStepAudioTokenDetokenizer, AceStepAudioTokenizer
    from transformers import AutoModel, AutoTokenizer
    if not (root() / DIT / "model.safetensors").exists():
        raise MusicError("還沒下載唱歌模型，請先執行 sing.py setup")
    d, dt = device()
    c = json.loads((root() / DIT / "config.json").read_text())
    c.setdefault("pool_window_size", 5); c.setdefault("fsq_dim", c["hidden_size"]); c.setdefault("fsq_input_levels", [8, 8, 8, 5, 5, 5]); c.setdefault("fsq_input_num_quantizers", 1); c.setdefault("num_attention_pooler_hidden_layers", 2)
    c["encoder_hidden_size"] = c.get("encoder_hidden_size", c["hidden_size"])
    small = {**c, "layer_types": c["layer_types"][: c["num_attention_pooler_hidden_layers"]]}
    low = d == "cpu"                                                                       # 一般電腦：文字模型用完才載入唱歌模型

    def cond():
        ce = module(AceStepConditionEncoder, c, "encoder.", dt, ("null_condition_emb",))
        ce.silence_latent = t.load(root() / DIT / "silence_latent.pt", weights_only=True, map_location="cpu").transpose(1, 2).to(dt).contiguous()
        return ce

    def big():                                                                             # 先載小的：它建立時會暫時用到兩倍記憶體
        class Lazy:                                                                        # 真的要唱的時候才載入，那時前面的模型已經放掉了
            config, dtype, real = type("C", (), {"audio_acoustic_hidden_dim": 64, "is_turbo": True, "model_version": None, **c})(), dt, None
            drop = None

            def __call__(s, *a, **k):
                if s.real is None:
                    for x in s.drop or []:
                        x.to("meta")
                    gc.collect()
                    s.real = module(AceStepTransformer1DModel, c, "decoder.", dt)
                return s.real(*a, **k)
        return (Lazy() if low else module(AceStepTransformer1DModel, c, "decoder.", dt)), cond()
    dit, ce = (None, None) if low else big()
    q = root() / "Qwen3-Embedding-0.6B"
    p = AceStepPipeline(vae=AutoencoderOobleck.from_pretrained(root() / "vae", torch_dtype=t.float32), text_encoder=AutoModel.from_pretrained(q, torch_dtype=dt).eval(), tokenizer=AutoTokenizer.from_pretrained(q),
                        transformer=dit, condition_encoder=ce, scheduler=FlowMatchEulerDiscreteScheduler(num_train_timesteps=1, shift=1.0),
                        audio_tokenizer=module(AceStepAudioTokenizer, small, "tokenizer.", dt) if codes else None, audio_token_detokenizer=module(AceStepAudioTokenDetokenizer, small, "detokenizer.", dt) if codes else None)
    p.late = big if low else None
    p.set_progress_bar_config(disable=True)
    return p.to(d) if d != "cpu" else p


def decode(vae, z, chunk=256, lap=32):
    """分段把半成品轉成聲音，省記憶體。z = (1, 64, 時間)"""
    t = torch_()
    hop, T, out, x0 = 1920, z.shape[-1], [], 0
    with t.inference_mode():
        while x0 < T:
            a, b = max(0, x0 - lap), min(T, x0 + chunk + lap)
            y = vae.decode(z[..., a:b].to(vae.device, vae.dtype)).sample[0].float().cpu()
            out.append(y[:, (x0 - a) * hop:(min(T, x0 + chunk) - a) * hop].numpy()); x0 += chunk
    return np.concatenate(out, 1)


def sing(style, lyrics, seconds=180, out="song.wav", bpm=None, key=None, lang="zh", seeds=(1,), src=None, start=None, end=None, steps=8, codes=None):
    """seeds 給幾個就唱幾版。src 有值時只重唱 start~end。"""
    t = torch_()
    if codes and "<|" not in str(codes):                                                    # 計畫檔裡是純數字，換成模型認得的寫法
        import re
        codes = "".join(f"<|audio_code_{x}|>" for x in re.findall(r"\d+", str(codes)))
    p = pipeline(bool(codes))
    au = None
    if src:
        x = load(src, 48000)
        n = int(max(seconds, x.shape[1] / 48000) * 48000) if end is None or end > x.shape[1] / 48000 else x.shape[1]
        n -= n % 1920
        x = np.pad(x, ((0, 0), (0, max(0, n - x.shape[1]))))[:, :n]
        au, seconds = t.from_numpy(x.astype(np.float32)), n / 48000
    keep, files = p.encode_prompt, []
    cache = {}

    def once(*a, **k):                                                                     # 歌詞只編碼一次，編完就把文字模型放掉
        if "v" not in cache:
            cache["v"] = keep(*a, **k)
            if device()[0] == "cpu":
                p.text_encoder = p.text_encoder.to("meta"); gc.collect()
        return cache["v"]
    ref = None
    if src:                                                                                # 拿原曲當音色參考，重唱的部分才會是同一個歌手
        e_ = int((start or seconds) * 48000)
        ref = au[:, max(0, e_ - 30 * 48000):e_] if e_ > 5 * 48000 else None
    enc = p.vae.encode

    seen = {}

    def tiled(a, *_, **__):                                                                # 原曲分段讀進去，不然整首一次讀會吃光記憶體
        if tuple(a.shape) in seen:
            return seen[tuple(a.shape)]
        hop, T, ch, lp, o, x0 = 1920, a.shape[-1] // 1920, 100 if p.late else 500, 16, [], 0
        full, on = T, t.nonzero(a.abs().amax((0, 1)) > 0)
        T = min(T, int(on[-1]) // hop + 1) if len(on) else 1                                # 後面補的空白不用讀
        with t.inference_mode():
            while x0 < T:
                i, j = max(0, x0 - lp), min(T, x0 + ch + lp)
                m = enc(a[..., i * hop:j * hop]).latent_dist.mode()
                o.append(m[..., x0 - i:min(T, x0 + ch) - i]); x0 += ch
        z = t.nn.functional.pad(t.cat(o, -1), (0, full - T))
        d = type("D", (), dict(sample=lambda self, *k: z, mode=lambda self: z))()
        seen[tuple(a.shape)] = type("E", (), dict(latent_dist=d))()
        return seen[tuple(a.shape)]
    p.vae.encode = tiled
    if src:                                                                                # 先讀原曲，再載入大模型
        tiled(au[None])
        if ref is not None:
            r3, n3 = ref.repeat(1, -(-30 * 48000 // ref.shape[-1])) if ref.shape[-1] < 30 * 48000 else ref, 10 * 48000
            m3 = r3.shape[-1] // 3
            tiled(t.cat([r3[:, :n3], r3[:, m3:m3 + n3], r3[:, -n3:]], -1)[None])
        gc.collect()
    if p.late:
        from diffusers.pipelines.ace_step import pipeline_ace_step as pas
        once(prompt=style, lyrics=simp(lyrics) if lang == "zh" else lyrics, device=t.device("cpu"), vocal_language=lang, audio_duration=float(seconds), instruction=pas.TASK_INSTRUCTIONS["repaint" if src else "cover" if codes else "text2music"], bpm=bpm, keyscale=key, timesignature="4", max_text_length=256, max_lyric_length=2048)
        a, b = p.late()
        p.register_modules(condition_encoder=b); a.drop = [m for m in (p.audio_tokenizer, p.audio_token_detokenizer) if m is not None]; object.__setattr__(p, "transformer", a); del a, b; gc.collect()
    p.encode_prompt = once
    if p.late:                                                                             # 條件只算一次，算完放掉，把記憶體留給唱歌模型
        ce, hold = p.condition_encoder, {}

        def cond_once(*a, **k):
            if "v" not in hold:
                hold["v"] = ce_fwd(*a, **k)
                for c_ in ce.children():
                    c_.to("meta")
                gc.collect()
            return hold["v"]
        ce_fwd = ce.forward
        ce.forward = cond_once
    base = Path(out)
    for i, sd in enumerate(seeds):
        t0 = time.time()
        k = dict(task_type="repaint", src_audio=au, repainting_start=float(start or 0), repainting_end=float(end or seconds), reference_audio=ref) if src else dict(audio_codes=codes) if codes else {}
        r = p(prompt=style, lyrics=simp(lyrics) if lang == "zh" else lyrics, audio_duration=float(seconds), vocal_language=lang, num_inference_steps=steps, guidance_scale=1.0, bpm=bpm, keyscale=key, timesignature="4", generator=t.Generator("cpu").manual_seed(int(sd)), output_type="latent", **k)
        z = r.audios if hasattr(r, "audios") else r[0]
        z = z if z.shape[1] == 64 else z.transpose(1, 2)
        if p.late and i == len(seeds) - 1:
            p.transformer.real = None; gc.collect()
        y = decode(p.vae, z, 100 if p.late else 256, 16 if p.late else 32)
        if src and start:                                                                  # 沒要改的部分用原檔，完全不變
            f, a = int(.08 * 48000), int(start * 48000)
            w = np.clip((np.arange(y.shape[1]) - a + f) / f, 0, 1)
            y = au.numpy()[:, : y.shape[1]] * (1 - w) + y * w
        f = base if len(seeds) == 1 else base.with_stem(f"{base.stem} {i + 1}")
        save_wav(f, y / max(1, np.abs(y).max() / .98), 48000, 24)
        files.append(str(f)); print(f"{f.name} 完成，{time.time() - t0:.0f} 秒", flush=True)
    return dict(files=files, seconds=round(float(seconds), 1))


def main():
    utf8()
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("cmd", choices=["setup", "make", "redo"]); a.add_argument("src", nargs="?"); a.add_argument("--style"); a.add_argument("--lyrics"); a.add_argument("--seconds", type=float, default=180); a.add_argument("-o", "--out", default="song.wav")
    a.add_argument("--plan", help="acestep.cpp 的計畫檔"); a.add_argument("--bpm", type=int); a.add_argument("--key"); a.add_argument("--lang", default="zh"); a.add_argument("--seed", default="1", help="可用逗號給好幾個，一次唱幾版"); a.add_argument("--start", type=float); a.add_argument("--end", type=float)
    o = a.parse_args()
    try:
        if o.cmd == "make" and not o.plan:
            print("提醒：沒有 --plan，這次很可能只有音樂、沒唱歌詞。", file=sys.stderr)
        r = setup() if o.cmd == "setup" else sing(o.style, Path(o.lyrics).read_text("utf-8"), o.seconds, o.out, o.bpm, o.key, o.lang, [int(x) for x in o.seed.split(",")], o.src if o.cmd == "redo" else None, o.start, o.end, codes=json.loads(Path(o.plan).read_text("utf-8")).get("audio_codes") if o.plan else None)
        print(json.dumps(r, ensure_ascii=False, indent=1))
    except MusicError as e:
        sys.exit(f"錯誤：{e}")


if __name__ == "__main__":
    main()
