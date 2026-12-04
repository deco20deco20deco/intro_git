"""
縦型ストーリー動画の生成（TikTok / YouTubeショート / Instagramリール用 1080x1920）
作成日: 20261130 / 更新: 20261201（場面画像・ささやき声・抑揚・不安感のBGMに対応）

仕組み:
  1. queue/*.json（hook + replies）を台本にする（絵文字・矢印は読み上げから除く）
  2. Kokoro（オフライン音声合成）で1文ずつ読み上げ。短い文・核心の文はゆっくり＋長めの間で抑揚をつける
  3. 声は高音を少し削り、近い距離の残響を薄く足して「耳元で打ち明ける」質感にする
  4. 低い持続音（不協和の2音）＋ブラウンノイズ＋ゆっくりした心音で不安感のBGMを敷く
  5. 背景は "scenes"（文番号ごとの場面画像。gen_scenes.py で生成）を、ズーム/横移動・暗転・粒子・周辺減光で動かす
     scenes が無ければ images/ のムード画像で代用
  6. 字幕は3〜6語ずつ大きく中央、冒頭はフックを見出しで固定表示

使い方:
  python make_video.py queue/20261129_smartwatch.json --out out.mp4 --model <kokoro.onnx> --voices <voices.bin> \
      --scene-dir scenes/20261129_smartwatch [--voice af_nicole]
"""
import argparse, json, random, re, subprocess, tempfile
from pathlib import Path

import numpy as np
from tts_text import normalize
from layout import SAFE_L, SAFE_R, TITLE_Y, BOTTOM_UI, SCENE_PROMPT
import soundfile as sf

W, H, FPS = 1080, 1920, 30
SR = 24000
FONT = "DejaVu Sans"
EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-➿←-⇿⬀-⯿️‍]")


def script_sentences(data: dict) -> list[tuple[str, bool]]:
    """(文, 段落の最後か) のリスト"""
    out = []
    for block in [data["hook"], *data["replies"]]:
        block = EMOJI.sub("", block).replace("—", "")
        paras = [p.strip() for p in block.split("\n") if p.strip()]
        for pi, para in enumerate(paras):
            ss = [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-Z\"“])", para) if s.strip()]
            for si, s in enumerate(ss):
                out.append((s, si == len(ss) - 1))
    return out


def prosody(s: str, para_end: bool) -> tuple[float, float]:
    """(速さ, 後ろの間)。短い文・数字や時刻を含む文は核心なのでゆっくり、間を長く"""
    words = len(s.split())
    speed, gap = 1.0, 0.07      # 20261203: テンポ優先（間を詰める）
    if words <= 4:
        speed, gap = 0.96, 0.18
    elif re.search(r"\d", s):
        speed, gap = 0.98, 0.1
    if s.endswith("?"):
        gap += 0.04
    if para_end:
        gap += 0.12
    return speed, gap


def chunks(sentence: str, n: int = 5) -> list[str]:
    words = sentence.split()
    if len(words) <= n + 1:
        return [sentence]
    k = max(2, round(len(words) / n))
    size = -(-len(words) // k)
    return [" ".join(words[i:i + size]) for i in range(0, len(words), size)]


def ass_time(t: float) -> str:
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def ass_escape(s: str) -> str:
    return s.replace("\\", "").replace("{", "(").replace("}", ")")


def run(cmd):
    subprocess.run(cmd, check=True)


def build(args):
    from kokoro_onnx import Kokoro

    data = json.loads(Path(args.input).read_text(encoding="utf-8"))
    sents = script_sentences(data)
    k = Kokoro(args.model, args.voices)
    tmp = Path(tempfile.mkdtemp())

    # 1. 声（文ごとに速さと間を変える）
    lead = 0.1                                  # 20261203: 本編も声をすぐ始める（無音の間を作らない）
    audio, events, starts, t = [np.zeros(int(lead * SR), dtype=np.float32)], [], [], lead
    for s, pend in sents:
        speed, gap = prosody(s, pend)
        wav, sr = k.create(normalize(s), voice=args.voice, speed=speed * args.speed, lang="en-us")
        wav = wav.astype(np.float32)
        dur = len(wav) / SR
        starts.append(t)
        parts = chunks(s)
        total_chars = sum(len(p) for p in parts)
        tt = t
        for p in parts:
            d = dur * len(p) / total_chars
            events.append((tt, tt + d, p))
            tt += d
        audio += [wav, np.zeros(int(gap * SR), dtype=np.float32)]
        t += dur + gap
    total = t + 1.2
    audio.append(np.zeros(int(1.2 * SR), dtype=np.float32))
    sf.write(tmp / "voice_raw.wav", np.concatenate(audio), SR)

    # 2. 声の質感（耳元・ささやき寄り）＋不安感のBGM
    voice_fx = ("deesser=i=0.6,highpass=f=110,lowpass=f=5500,"   # 20261203: 息っぽいガサガサを除去
                
                "aecho=0.85:0.6:28|55:0.18|0.10,acompressor=threshold=-22dB:ratio=3:attack=8:release=120,volume=1.6")
    run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(tmp / "voice_raw.wav"), "-af", voice_fx, "-ar", "48000", str(tmp / "voice.wav")])
    dur = f"{total:.2f}"
    # 山場の文（climax_line を含む文。無ければ climax_scene の開始文）
    cl = (data.get("climax_line") or "").lower()[:30]
    climax_i = next((i for i, (x, _) in enumerate(sents) if cl and cl[:20] in x.lower()), None)
    if climax_i is None and data.get("scenes") and data.get("climax_scene") is not None:
        climax_i = data["scenes"][min(data["climax_scene"], len(data["scenes"]) - 1)]["at"]
    climax_t = starts[climax_i] if climax_i is not None and climax_i < len(starts) else total * 0.75

    # 3. 字幕（ASS）
    ass = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {W}", f"PlayResY: {H}", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Cap,{FONT},84,&H00FFFFFF,&H00FFFFFF,&H00000000,&H78000000,1,0,0,0,100,100,0,0,1,8,4,5,{SAFE_L},{SAFE_R},0,1",          # 字幕：画面中央
        f"Style: Hook,{FONT},64,&H0000E5FF,&H0000E5FF,&H00000000,&H78000000,1,0,0,0,100,100,0,0,1,6,3,8,{SAFE_L},{SAFE_R},{TITLE_Y - 40},1",  # 見出し：上のUIの直下
        f"Style: Tag,{FONT},36,&H00D0D0D0,&H00D0D0D0,&H00000000,&H78000000,1,0,0,0,100,100,0,0,1,3,2,2,{SAFE_L},{SAFE_R},{int(H * (1 - BOTTOM_UI)) + 30},1",  # タグ：下のUIの上
        "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]                                                   # 20261203: 上の固定見出しは視線を奪うので廃止
    if args.tag:
        ass.append(f"Dialogue: 1,{ass_time(0)},{ass_time(total)},Tag,,0,0,0,,{ass_escape(args.tag)}")
    YEL, WHT = "&H0000E6FF&", "&H00FFFFFF&"
    punch = {i for i, (x, _) in enumerate(sents) if len(x.split()) <= 4}
    if climax_i is not None:
        punch.add(climax_i)
    si = 0
    for ev_i, (s0, e0, p) in enumerate(events):
        while si + 1 < len(starts) and s0 >= starts[si + 1] - 1e-6:
            si += 1
        words = p.split(); tot = sum(len(w) + 1 for w in words); tt = s0
        base = YEL if si in punch else WHT
        for wi, w in enumerate(words):
            d = (e0 - s0) * (len(w) + 1) / tot
            line = " ".join(
                (f"{{\\c{YEL}\\fscx100\\fscy100\\t(0,90,\\fscx118\\fscy118)\\t(90,180,\\fscx108\\fscy108)}}{ass_escape(x)}{{\\c{base}\\fscx100\\fscy100}}"
                 if k == wi else ass_escape(x)) for k, x in enumerate(words))
            ass.append(f"Dialogue: 0,{ass_time(tt)},{ass_time(tt + d)},Cap,,0,0,0,,{{\\c{base}}}{line}")
            tt += d
    (tmp / "subs.ass").write_text("\n".join(ass), encoding="utf-8")

    # 4. 背景（場面ごと）
    scenes = data.get("scenes")
    sdir = Path(args.scene_dir) if args.scene_dir else None
    if scenes and sdir and all((sdir / f"scene_{i:02d}.jpg").exists() for i in range(len(scenes))):
        cuts = [(0.0 if i == 0 else starts[sc["at"]] - 0.15, str(sdir / f"scene_{i:02d}.jpg")) for i, sc in enumerate(scenes)]
    else:
        imgs = sorted(str(p) for p in (Path(__file__).parent / "images").glob("*.jpg"))
        random.seed(args.seed)
        n = max(1, int(total // 7) + 1)
        cuts = [(total * i / n, img) for i, img in enumerate((random.sample(imgs, min(n, len(imgs))) * n)[:n])]
    clips = []
    moves = ["in", "pan_r", "out", "pan_l"]
    for i, (st, img) in enumerate(cuts):
        en = cuts[i + 1][0] if i + 1 < len(cuts) else total
        seg = max(en - st, 0.5)
        frames = int(round(seg * FPS))
        mv = moves[i % len(moves)]
        z = {"in": "1.0+0.12*on/{f}", "out": "1.12-0.12*on/{f}", "pan_r": "1.12", "pan_l": "1.12"}[mv].format(f=frames)
        if i == 0:
            mv, z = "in", f"if(lt(on,18),1.30-0.30*on/18,1.0+0.08*(on-18)/{max(frames - 18, 1)})"   # 冒頭：0.6秒で一気に引いてから寄る
        x = {"in": "iw/2-(iw/zoom/2)", "out": "iw/2-(iw/zoom/2)",
             "pan_r": f"(iw-iw/zoom)*on/{frames}", "pan_l": f"(iw-iw/zoom)*(1-on/{frames})"}[mv]
        fade_out = max(seg - 0.25, 0)
        vf = (f"scale={W * 2}:{H * 2}:force_original_aspect_ratio=increase,crop={W * 2}:{H * 2},"
              f"zoompan=z='{z}':x='{x}':y='ih/2-(ih/zoom/2)':d={frames}:s={W}x{H}:fps={FPS},"
              f"eq=brightness=0.03:gamma=1.18:saturation=0.9:contrast=1.05,"
              f"eq=brightness='0.025*sin(2*PI*t*0.7)':eval=frame,"          # かすかな明滅
              f"vignette=PI/6,noise=alls=5:allf=t,"
              + (f"fade=t=in:st=0:d=0.25," if i > 0 else "") + f"fade=t=out:st={fade_out:.2f}:d=0.25")
        out = tmp / f"bg{i:02d}.mp4"
        motion = Path(img).with_suffix(".mp4")
        if motion.exists():
            # 動く映像がある場面：長さが足りなければ少しゆっくり再生（最大1.5倍）、それでも足りなければ最後の絵で止める
            mdur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(motion)],
                                        capture_output=True, text=True).stdout.strip() or 5)
            slow = min(1.5, max(1.0, seg / mdur))
            mvf = (f"setpts={slow:.3f}*PTS,fps={FPS},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
                   f"tpad=stop_mode=clone:stop_duration={max(0, seg - mdur * slow) + 0.1:.2f},"
                   f"eq=brightness=0.04:gamma=1.18:saturation=0.9:contrast=1.05,vignette=PI/6,noise=alls=5:allf=t,"
                   + (f"scale=w='{W}*(1+0.18*max(0,1-t/0.6))':h='{H}*(1+0.18*max(0,1-t/0.6))':eval=frame,crop={W}:{H}," if i == 0 else "")   # 冒頭0.6秒で寄りから引く
                   + (f"fade=t=in:st=0:d=0.25," if i > 0 else "") + f"fade=t=out:st={fade_out:.2f}:d=0.25")
            run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(motion), "-vf", mvf, "-frames:v", str(frames), "-an",
                 "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", str(out)])
        else:
            run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-i", img, "-vf", vf, "-frames:v", str(frames),
                 "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", str(out)])
        clips.append(out)
    (tmp / "list.txt").write_text("".join(f"file '{c}'\n" for c in clips))
    run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(tmp / "list.txt"), "-c", "copy", str(tmp / "bg.mp4")])

    # 4.5 音響（20261203）: 不穏なドローンを敷き、話の要所に効果音。山場の直前で音楽を落として無音→衝撃音
    sfx_dir = Path(__file__).parent / "sfx"
    cues = []                                                        # (秒, ファイル名, 音量)
    def cue(t0, name, vol):
        if (sfx_dir / f"{name}.mp3").exists() and 0 <= t0 < total and all(abs(t0 - c[0]) > 0.35 for c in cues):
            cues.append((t0, name, vol))
    cue(max(0.0, climax_t - 3.0), "riser", 0.55)
    cue(climax_t, "impact", 0.9)
    kw = [(r"\b(buzz\w*|vibrat\w*)", "phone_buzz", 0.7), (r"\b(text\w*|message\w*|voicemail|notification|phone)\b", "ding", 0.5),
          (r"\b(door|walked in)\b", "door", 0.5), (r"\b(dropped|shatter\w*|broke)\b", "glass", 0.6),
          (r"\b(photo|picture|screenshot)\w*", "shutter", 0.6), (r"\btyp(ed|ing)\b", "typing", 0.4), (r"\brain\b", "rain", 0.35)]
    used = {}
    for i, (x, _) in enumerate(sents):
        for pat, name, vol in kw:
            if re.search(pat, x, re.I) and used.get(name, 0) < 2:
                cue(starts[i] + 0.05, name, vol); used[name] = used.get(name, 0) + 1; break
    hb = 0
    for i, (x, _) in enumerate(sents):
        if len(x.split()) <= 3 and hb < 3 and i != climax_i:
            cue(starts[i], "heartbeat", 0.6); hb += 1
    # 段落の頭（＝告白の次のページ）でだけページをめくる音（20261203: 場面ごとのシュッは安っぽいので廃止）
    blk_starts, acc = [], 0
    for blk in [data["hook"], *data["replies"]]:
        n_ = len(script_sentences({"hook": blk, "replies": []})); acc += n_; blk_starts.append(acc)
    for b in blk_starts[:-1]:
        if b < len(starts):
            cue(max(0.0, starts[b] - 0.35), "page_turn", 0.55)
    # 冒頭0.3〜0.8秒に必ず意味のある音を1つ（台本の opener_sfx か、なければ短い衝撃音）
    if not any(c[0] <= 0.9 for c in cues):
        cues.append((0.3, data.get("opener_sfx", "impact"), 0.6))
    inputs = ["-i", str(tmp / "voice.wav"), "-stream_loop", "-1", "-i", str(sfx_dir / "tension_drone.mp3")]
    fc = [f"[1:a]atrim=0:{total:.2f},volume='if(between(t,{climax_t - 0.45:.2f},{climax_t + 1.0:.2f}),0.04,0.30)':eval=frame,"
          f"afade=t=in:d=1.0,afade=t=out:st={max(0, total - 1.5):.2f}:d=1.5,aformat=channel_layouts=stereo[bed]"]
    mix_in = ["[0:a]aformat=channel_layouts=stereo[v]"]
    labels = ["[v]", "[bed]"]
    for j, (t0, name, vol) in enumerate(cues):
        inputs += ["-i", str(sfx_dir / f"{name}.mp3")]
        ms = int(t0 * 1000)
        fc.append(f"[{j + 2}:a]volume={vol},aformat=channel_layouts=stereo,adelay={ms}|{ms}[s{j}]"); labels.append(f"[s{j}]")
    fc = mix_in + fc + ["".join(labels) + f"amix=inputs={len(labels)}:duration=first:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11[out]"]
    run(["ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex", ";".join(fc), "-map", "[out]", "-t", dur,
         "-ar", "48000", str(tmp / "mix.wav")])
    print("sfx cues:", [(round(t0, 1), n) for t0, n, _ in sorted(cues)])

    # 5. 合成
    run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(tmp / "bg.mp4"), "-i", str(tmp / "mix.wav"),
         "-vf", f"ass={tmp / 'subs.ass'}", "-t", dur,
         "-c:v", "libx264", "-preset", "medium", "-crf", "23", "-maxrate", "8M", "-bufsize", "16M", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", args.out])
    print(f"done: {args.out} ({total:.1f}s, {len(sents)} sentences, {len(cuts)} scenes)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("--out", default="out.mp4")
    ap.add_argument("--model", required=True)
    ap.add_argument("--voices", required=True)
    ap.add_argument("--voice", default="af_nicole")
    ap.add_argument("--speed", type=float, default=1.32)
    ap.add_argument("--scene-dir")
    ap.add_argument("--tag", default="")            # 20261203: Fiction 表記はユーザー判断で廃止
    ap.add_argument("--seed", type=int, default=7)
    build(ap.parse_args())
