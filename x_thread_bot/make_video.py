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
    speed, gap = 1.0, 0.2
    if words <= 4:
        speed, gap = 0.9, 0.42
    elif re.search(r"\d", s):
        speed, gap = 0.93, 0.34
    if s.endswith("?"):
        gap += 0.1
    if para_end:
        gap += 0.22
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
    lead = 0.6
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
    bed = (f"anoisesrc=color=brown:amplitude=0.05:d={dur}:r=48000[n];"
           f"sine=f=55:d={dur}:r=48000,volume=0.10,tremolo=f=0.12:d=0.7[a];"
           f"sine=f=58.3:d={dur}:r=48000,volume=0.07[b];"                           # 半音ずれた低音でうなりを作る
           f"sine=f=46:d={dur}:r=48000,volume=0.9,apulsator=hz=1.1:amount=1:mode=sine,lowpass=f=120,volume=0.10[hb];"  # ゆっくりした心音風
           f"[n][a][b][hb]amix=inputs=4:normalize=0,lowpass=f=900,afade=t=in:d=2,afade=t=out:st={total - 1.5:.2f}:d=1.5[bed]")
    run(["ffmpeg", "-y", "-loglevel", "error", "-filter_complex", bed, "-map", "[bed]", "-ac", "2", str(tmp / "bed.wav")])
    run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(tmp / "voice.wav"), "-i", str(tmp / "bed.wav"),
         "-filter_complex", "[0:a]aformat=channel_layouts=stereo[v];[1:a]volume=0.55[b];[v][b]amix=inputs=2:duration=longest:normalize=0,loudnorm=I=-15:TP=-1.5:LRA=11",
         "-ar", "48000", str(tmp / "mix.wav")])

    # 3. 字幕（ASS）
    ass = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {W}", f"PlayResY: {H}", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Cap,{FONT},80,&H00FFFFFF,&H00FFFFFF,&H00000000,&H78000000,1,0,0,0,100,100,0,0,1,7,4,5,{SAFE_L},{SAFE_R},0,1",          # 字幕：画面中央
        f"Style: Hook,{FONT},64,&H0000E5FF,&H0000E5FF,&H00000000,&H78000000,1,0,0,0,100,100,0,0,1,6,3,8,{SAFE_L},{SAFE_R},{TITLE_Y - 40},1",  # 見出し：上のUIの直下
        f"Style: Tag,{FONT},36,&H00D0D0D0,&H00D0D0D0,&H00000000,&H78000000,1,0,0,0,100,100,0,0,1,3,2,2,{SAFE_L},{SAFE_R},{int(H * (1 - BOTTOM_UI)) + 30},1",  # タグ：下のUIの上
        "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        f"Dialogue: 1,{ass_time(0)},{ass_time(min(starts[1] + 0.8, total))},Hook,,0,0,0,,{{\\fad(300,300)}}{ass_escape(sents[0][0])}",
        f"Dialogue: 1,{ass_time(0)},{ass_time(total)},Tag,,0,0,0,,{ass_escape(args.tag)}",
    ]
    for s, e, p in events:
        ass.append(f"Dialogue: 0,{ass_time(s)},{ass_time(e)},Cap,,0,0,0,,{{\\fad(80,60)}}{ass_escape(p)}")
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
        x = {"in": "iw/2-(iw/zoom/2)", "out": "iw/2-(iw/zoom/2)",
             "pan_r": f"(iw-iw/zoom)*on/{frames}", "pan_l": f"(iw-iw/zoom)*(1-on/{frames})"}[mv]
        fade_out = max(seg - 0.25, 0)
        vf = (f"scale={W * 2}:{H * 2}:force_original_aspect_ratio=increase,crop={W * 2}:{H * 2},"
              f"zoompan=z='{z}':x='{x}':y='ih/2-(ih/zoom/2)':d={frames}:s={W}x{H}:fps={FPS},"
              f"eq=brightness=-0.10:saturation=0.85:contrast=1.08,"
              f"eq=brightness='0.025*sin(2*PI*t*0.7)':eval=frame,"          # かすかな明滅
              f"vignette=PI/4.2,noise=alls=6:allf=t,"
              f"fade=t=in:st=0:d=0.25,fade=t=out:st={fade_out:.2f}:d=0.25")
        out = tmp / f"bg{i:02d}.mp4"
        motion = Path(img).with_suffix(".mp4")
        if motion.exists():
            # 動く映像がある場面：長さが足りなければ少しゆっくり再生（最大1.5倍）、それでも足りなければ最後の絵で止める
            mdur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(motion)],
                                        capture_output=True, text=True).stdout.strip() or 5)
            slow = min(1.5, max(1.0, seg / mdur))
            mvf = (f"setpts={slow:.3f}*PTS,fps={FPS},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
                   f"tpad=stop_mode=clone:stop_duration={max(0, seg - mdur * slow) + 0.1:.2f},"
                   f"eq=brightness=-0.08:saturation=0.85:contrast=1.08,vignette=PI/4.2,noise=alls=6:allf=t,"
                   f"fade=t=in:st=0:d=0.25,fade=t=out:st={fade_out:.2f}:d=0.25")
            run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(motion), "-vf", mvf, "-frames:v", str(frames), "-an",
                 "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", str(out)])
        else:
            run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-i", img, "-vf", vf, "-frames:v", str(frames),
                 "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", str(out)])
        clips.append(out)
    (tmp / "list.txt").write_text("".join(f"file '{c}'\n" for c in clips))
    run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(tmp / "list.txt"), "-c", "copy", str(tmp / "bg.mp4")])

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
    ap.add_argument("--speed", type=float, default=1.18)
    ap.add_argument("--scene-dir")
    ap.add_argument("--tag", default="Fiction · Confess At 2AM")
    ap.add_argument("--seed", type=int, default=7)
    build(ap.parse_args())
