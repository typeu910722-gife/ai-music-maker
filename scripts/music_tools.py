"""讓任何 AI 都能接上的入口。
  MCP（Claude、Codex、OpenCode、Cursor…）：  python music_tools.py
  OpenAI 相容的函式呼叫（NVIDIA NIM、Ollama…）：python music_tools.py --schema   印出 tools 定義
  直接呼叫：  python music_tools.py --call make_instrumental --args '{"style":"lofi"}'   （或 --args-file 檔案.json）"""
import argparse, contextlib, io, json, sys, threading, time, uuid
from pathlib import Path
from common import HOME, MusicError, outdir, safe, utf8

s, n, b, i = (dict(type=t) for t in ("string", "number", "boolean", "integer"))
D = lambda t, d, **k: {**t, "description": d, **k}
JOBS = {}


def T(name, desc, props, req=()):
    return dict(name=name, description=desc, inputSchema=dict(type="object", properties=props, required=list(req)))


def tools():
    import compose
    return [
        T("check_setup", "檢查這台電腦裝了什麼、缺什麼。第一次使用先叫這個。", {}),
        T("make_instrumental", "馬上做一首純音樂（沒有人聲），不用顯示卡。適合配樂、遊戲音樂、片頭。", dict(style=D(s, "風格：" + "、".join(f"{k}={v['zh']}" for k, v in compose.STYLES.items()), enum=list(compose.STYLES)), seconds=D(n, "長度秒數，5 到 600"), mood=D(s, "情緒", enum=list(compose.MOODS)), loop=D(b, "要無縫循環（遊戲用）就填 true"), key=D(s, "調性，例如 A minor"), bpm=D(n, "速度"), seed=D(i, "同一個數字會做出同一首"), title=D(s, "檔名")), ["style"]),
        T("render_score", "把你自己寫的樂譜 JSON 變成音樂，可以完全控制旋律、和弦、樂器。格式見 references/score.md。", dict(score=dict(type="object", description="樂譜"), stems=D(b, "是否輸出分軌")), ["score"]),
        T("record_voice", "打開本機錄音頁，讓使用者本人錄下自己的聲音。只能錄本人，不能用別人的錄音。", dict(name=D(s, "聲音的名字，例如使用者的暱稱")), ["name"]),
        T("check_voice", "看錄音夠不夠、哪幾段要重錄、訓練進度如何。", dict(name=s), ["name"]),
        T("train_voice", "用本人的錄音訓練歌聲模型，在背景執行，通常要幾十分鐘到幾小時。", dict(name=s, epochs=D(i, "預設 300")), ["name"]),
        T("character", "查使用者的固定歌手：模型、造型和聲音設定好了沒。幫固定歌手做歌或 MV 前先呼叫，不要重新設計。不填名字會列出所有角色。", dict(name=D(s, "角色名字"))),
        T("character_voice", "把使用者本人的清唱存成固定歌手的聲音，之後每首歌共用。只能用本人的聲音，而且本人要同意。", dict(name=D(s, "角色名字"), recording=D(s, "錄音檔路徑，清唱 1 到 3 分鐘"), said=D(s, "本人在錄音裡親口說的同意句，照他說的填，不能替他填"), proof=D(s, "同意另外錄成一個檔時的路徑")), ["name", "recording", "said"]),
        T("swap_voice", "免訓練換聲：把導唱的人聲（先分離出來）換成固定歌手的聲音。會回傳 job。第一次用要先裝工具：使用者同意下載約 2.5 GB 後填 install=true。", dict(name=D(s, "角色名字"), vocals=D(s, "分離後的人聲音檔"), backing=D(s, "伴奏音檔。填了會直接混成完整的歌"), bpm=D(n, "歌曲速度，填了混音會加一點跟拍的回音"), out=D(s, "輸出音檔"), install=D(b, "使用者已同意下載換聲工具")), ["name"]),
        T("make_song_demo", "寫好的歌詞變成完整的歌，並用本人的聲音唱，混音成可以發布的 demo。要等一段時間，會先回傳 job，再用 job_status 查。", dict(title=D(s, "歌名"), style=D(s, "英文曲風描述：曲風、情緒、樂器、人聲"), lyrics=D(s, "完整歌詞，段落用 [Verse] [Chorus] [Bridge] 標記，必須是原創"), voice=D(s, "用哪個訓練好的聲音；不填就用 AI 歌手"), seconds=D(n, "歌曲長度"), bpm=D(i, "速度"), key=D(s, "調性"), lang=D(s, "歌詞語言代碼，中文是 zh")), ["title", "style", "lyrics"]),
        T("find_beats", "聽歌抓節拍，給 MV 分鏡用：速度、重拍、段落、建議切點。寫分鏡前先呼叫，鏡頭才切得準。", dict(audio=D(s, "音檔路徑"), bpm=D(n, "做歌時設定的速度，知道就填，比較準"), out=D(s, "輸出的節拍檔，放在分鏡旁邊，例如 beats.json")), ["audio"]),
        T("align_lyrics", "抓出每句歌詞在歌裡的時間，做 MV 字幕用。", dict(audio=D(s, "音檔路徑"), lyrics=D(s, "完整歌詞"), title=s), ["audio", "lyrics", "title"]),
        T("mv_style", "做 MV 前一定先呼叫。不填 choice 會回傳要問使用者的問題（2D 還是 3D）；使用者選了再填 choice，會記住並回報對應的程式裝好了沒、缺什麼、要下載多大。", dict(choice=D(s, "使用者選的：2d 或 3d", enum=["2d", "3d"]))),
        T("mv_install", "抓使用者選的那套程式（2D：ComfyUI 模型或內建繪圖程式；3D：Blender；3d-hq：有固定角色的高畫質 3D，約 1.4 GB）。只有使用者看過大小並同意後才可以呼叫。會回傳 job。", dict(style=D(s, "2d、3d 或 3d-hq", enum=["2d", "3d", "3d-hq"]), user_agreed=D(dict(type="boolean"), "使用者已同意下載")), ["style", "user_agreed"]),
        T("mv_draw", "用選好的程式把分鏡畫成畫格或立體片段。會回傳 job。畫完要打開圖檢查，再 mv_check、mv_render。", dict(storyboard=D(s, "分鏡 JSON 的路徑"), shots=D(s, "只畫哪幾個鏡頭，例如 3,7"), still=D(dict(type="boolean"), "3D 專用：每個鏡頭先出一張看構圖")), ["storyboard"]),
        T("mv_check", "檢查 MV 分鏡，並畫出角色設定圖與分鏡表，讓你先看過。分鏡格式見 references/mv.md。", dict(storyboard=D(s, "分鏡 JSON 的路徑")), ["storyboard"]),
        T("mv_render", "把分鏡畫成完整 MV。要等一段時間，會回傳 job，再用 job_status 查。", dict(storyboard=D(s, "分鏡 JSON 的路徑"), shots=D(s, "只重畫哪幾個鏡頭，例如 3,7")), ["storyboard"]),
        T("job_status", "查長時間工作的進度。", dict(job=s), ["job"])]


def bg(fn):
    k = uuid.uuid4().hex[:8]
    JOBS[k] = dict(status="running", started=time.time())

    def run():
        try:
            JOBS[k].update(status="done", result=fn())
        except Exception as e:
            JOBS[k].update(status="failed", error=str(e))
    t = threading.Thread(target=run, daemon=False)
    t.start()
    JOBS[k]["t"] = t
    return dict(job=k, status="running", note="用 job_status 查進度，大約每 30 秒查一次就好")


def call(name, a, wait=False):
    import compose
    go = (lambda f: f()) if wait else bg
    if name == "check_setup":
        import voice
        return voice.doctor()
    if name == "make_instrumental":
        sec = float(a.get("seconds") or 60)
        sc = compose.auto_score(a["style"], sec, a.get("mood"), a.get("bpm"), a.get("key"), bool(a.get("loop")), a.get("seed"), a.get("title"))
        return compose.produce(sc, None if a.get("bpm") else sec)
    if name == "render_score":
        sc = a["score"]
        return compose.produce(json.loads(sc) if isinstance(sc, str) else sc, stems=bool(a.get("stems")))
    if name == "record_voice":
        import voice
        if wait:
            return voice.serve(a["name"])
        import re
        buf = io.StringIO()

        def run():
            with contextlib.redirect_stdout(buf):
                return voice.serve(a["name"])
        r = bg(run)
        for _ in range(50):
            m = re.search(r"http://\S+", buf.getvalue())
            if m:
                return dict(**r, url=m[0], tell_user="錄音頁已打開。請使用者本人照著畫面錄，錄完按「完成」。")
            time.sleep(.1)
        return r
    if name == "check_voice":
        import voice
        return dict(recordings=voice.summary(a["name"]), training=voice.status(a["name"]) if (voice.vdir(a["name"]) / "train.json").exists() else None)
    if name == "train_voice":
        import voice
        return voice.train(a["name"], int(a.get("epochs") or 300))
    if name == "make_song_demo":
        import demo
        return go(lambda: demo.full(a["title"], a["style"], a["lyrics"], a.get("voice"), seconds=float(a.get("seconds") or 180), bpm=a.get("bpm"), key=a.get("key"), lang=a.get("lang") or "zh"))
    if name == "find_beats":
        import beats
        r = beats.analyze(a["audio"], a.get("bpm")); o = Path(a.get("out") or Path(a["audio"]).with_name("beats.json")); o.write_text(json.dumps(r, ensure_ascii=False), "utf-8")
        return dict(file=str(o), bars=r["bars"], **{k: r[k] for k in ("bpm", "offset", "confidence", "sections", "cuts")})
    if name == "align_lyrics":
        import mv
        d = outdir("mv") / safe(a["title"])
        d.mkdir(exist_ok=True)
        (d / "lyrics.txt").write_text(a["lyrics"], "utf-8")
        return go(lambda: dict(file=str(d / "lyrics.json"), lines=mv.align(a["audio"], d / "lyrics.txt", d / "lyrics.json")))
    if name.startswith("mv_") and name not in ("mv_check", "mv_render"):
        import engine
        if name == "mv_style":
            if not a.get("choice"):
                return engine.ASK
            engine.config(mv_engine=a["choice"])
            return engine.status(a["choice"])
        if name == "mv_install":
            return go(lambda: engine.install(a["style"], a.get("user_agreed") is True))
        return go(lambda: engine.draw(a["storyboard"], a.get("shots"), bool(a.get("still"))))
    if name in ("mv_check", "mv_render"):
        import mv
        p = Path(a["storyboard"]).resolve()
        if name == "mv_render":
            return go(lambda: dict(video=str(mv.render(p, p.with_name(p.stem + ".mp4"), only=a["shots"].split(",") if a.get("shots") else None))))
        bd = mv.load_board(p)
        o = {k: str(p.with_name(p.stem + e)) for k, e in (("cast", " 角色.png"), ("sheet", " 分鏡表.jpg"), ("script", " 腳本.md"))}
        mv.cast_sheet(p, o["cast"]); mv.sheet(p, o["sheet"]); mv.script_md(p, o["script"])
        return dict(ok=True, shots=len(bd["shots"]), **o, next="先看分鏡表，確認構圖和角色都對，再 mv_render")
    if name == "character":
        import character
        return character.get(a["name"]) if a.get("name") else dict(characters=character.names())
    if name == "character_voice":
        import character
        return character.voice(a["name"], a["recording"], a.get("said"), a.get("proof"))
    if name == "swap_voice":
        import character, vc
        if a.get("install") is True:
            return go(vc.setup)
        c = character.get(a["name"])
        if not c["voice_file"]:
            raise MusicError("這位歌手還沒有聲音，先請使用者錄清唱，再呼叫 character_voice。")
        if not a.get("vocals"):
            raise MusicError("要填 vocals：分離後的人聲音檔。")
        out = a.get("out") or str(Path(a["vocals"]).with_name("完成.wav" if a.get("backing") else "換聲.wav"))

        def work():
            if not a.get("backing"):
                return vc.convert(a["vocals"], c["voice_file"], out)
            import mix
            v = str(Path(out).with_suffix("")) + "_人聲.wav"; vc.convert(a["vocals"], c["voice_file"], v, backing=a["backing"])
            return {**mix.mix(v, a["backing"], out, like=a["vocals"], tempo=a.get("bpm")), "vocal": v}
        return go(work)
    if name == "job_status":
        j = JOBS.get(a["job"])
        if not j:
            raise MusicError("沒有這個工作代號（程式重開後代號會消失）")
        return {**{k: v for k, v in j.items() if k not in ("t", "started")}, "minutes": round((time.time() - j["started"]) / 60, 1)}
    raise MusicError(f"沒有這個工具：{name}")


def serve():
    utf8()
    try:
        sys.stdin.reconfigure(encoding="utf-8")
    except Exception:
        pass
    out, lock = sys.stdout, threading.Lock()
    sys.stdout = sys.stderr                                                     # 其他輸出不能混進協定裡

    def send(m):
        with lock:
            out.write(json.dumps(m, ensure_ascii=False) + "\n"); out.flush()
    for ln in sys.stdin:
        if not ln.strip():
            continue
        try:
            m = json.loads(ln)
        except ValueError:
            send(dict(jsonrpc="2.0", id=None, error=dict(code=-32700, message="parse error"))); continue
        k, q = m.get("id"), m.get("method")
        if k is None:
            continue
        if q == "initialize":
            r = dict(protocolVersion=(m.get("params") or {}).get("protocolVersion", "2025-06-18"), capabilities=dict(tools={}), serverInfo=dict(name="ai-music-maker", version="1.0.0"), instructions="先叫 check_setup。使用者的聲音只能由本人錄製。歌詞要原創。長工作用 job_status 查。")
        elif q == "ping":
            r = {}
        elif q == "tools/list":
            r = dict(tools=tools())
        elif q == "tools/call":
            p = m.get("params") or {}
            try:
                r = dict(content=[dict(type="text", text=json.dumps(call(p.get("name"), p.get("arguments") or {}), ensure_ascii=False))])
            except KeyError as e:
                r = dict(isError=True, content=[dict(type="text", text=f"缺少參數：{e}")])
            except Exception as e:
                r = dict(isError=True, content=[dict(type="text", text=str(e))])
        else:
            send(dict(jsonrpc="2.0", id=k, error=dict(code=-32601, message="method not found"))); continue
        send(dict(jsonrpc="2.0", id=k, result=r))


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--schema", action="store_true"); a.add_argument("--call"); a.add_argument("--args", default="{}"); a.add_argument("--args-file")
    o = a.parse_args()
    if o.schema:
        utf8(); print(json.dumps([dict(type="function", function=dict(name=t["name"], description=t["description"], parameters=t["inputSchema"])) for t in tools()], ensure_ascii=False, indent=1))
    elif o.call:
        utf8()
        try:
            print(json.dumps(call(o.call, json.loads(Path(o.args_file).read_text("utf-8") if o.args_file else o.args), wait=True), ensure_ascii=False, indent=1))
        except MusicError as e:
            sys.exit(f"錯誤：{e}")
    else:
        serve()


if __name__ == "__main__":
    main()
