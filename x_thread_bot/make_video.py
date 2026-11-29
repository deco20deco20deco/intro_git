"""
縦型ストーリー動画の生成（TikTok / YouTubeショート / Instagramリール用 1080x1920）
作成日: 20261130

仕組み:
  1. queue/*.json（hook + replies）を台本にする（絵文字・矢印は読み上げから除く）
  2. Kokoro（オフラインの音声合成）で1文ずつ読み上げ音声を作る
  3. 字幕は3〜6語ずつ大きく中央に出す（ASS字幕、読み上げと同期）
  4. 背景は自作のAI画像（images/）を暗くしてゆっくりズーム、1画像あたり約8秒で切り替え
  5. 冒頭2.5秒はフック（1文目）を大見出しで固定表示

使い方:
  python make_video.py queue/20261129_smartwatch.json --out out.mp4 \
      --model <kokoro.onnx> --voices <voices.bin> [--voice af_heart] [--images images/a.jpg images/b.jpg]
"""
import argparse, json, random, re, subprocess, tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

W, H, FPS = 1080, 1920, 30
SR = 24000
GAP = 0.18            # 文と文の間の無音（秒）
SEC_PER_IMAGE = 8.0
FONT = "DejaVu Sans"

EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-➿←-⇿⬀-⯿️‍]")


def script_sentences(data: dict) -> list[str]:
    text = "\n".join([data["hook"], *data["replies"]])
    text = EMOJI.sub("", text).replace("—", ",")
    out = []
    for para in text.split("\n"):
        para = para.strip()
        if not para:
            continue
        for s in re.split(r"(?<=[.!?])\s+(?=[A-Z\"“])", para):
            s = s.strip()
            if s:
                out.append(s)
    return out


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


def build(args):
    from kokoro_onnx import Kokoro

    data = json.loads(Path(args.input).read_text(encoding="utf-8"))
    sents = script_sentences(data)
    k = Kokoro(args.model, args.voices)

    # 1. 音声
    audio, events, t = [], [], 0.0
    for s in sents:
        wav, sr = k.create(s, voice=args.voice, speed=args.speed, lang="en-us")
        assert sr == SR
        dur = len(wav) / SR
        parts = chunks(s)
        total_chars = sum(len(p) for p in parts)
        tt = t
        for p in parts:
            d = dur * len(p) / total_chars
            events.append((tt, tt + d, p))
            tt += d
        audio += [wav, np.zeros(int(GAP * SR), dtype=wav.dtype)]
        t += dur + GAP
    total = t + 0.6
    audio.append(np.zeros(int(0.6 * SR), dtype=audio[0].dtype))

    tmp = Path(tempfile.mkdtemp())
    sf.write(tmp / "voice.wav", np.concatenate(audio), SR)

    # 2. 字幕（ASS）
    hook_line = ass_escape(sents[0])
    ass = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {W}", f"PlayResY: {H}", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Cap,{FONT},86,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,1,0,0,0,100,100,0,0,1,7,3,5,90,90,0,1",
        f"Style: Hook,{FONT},70,&H0000E5FF,&H0000E5FF,&H00000000,&H64000000,1,0,0,0,100,100,0,0,1,6,3,8,80,80,260,1",
        f"Style: Tag,{FONT},44,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,1,0,0,0,100,100,0,0,1,4,2,2,80,80,220,1",
        "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        f"Dialogue: 1,{ass_time(0)},{ass_time(min(events[0][1] + 1.0, total))},Hook,,0,0,0,,{hook_line}",
        f"Dialogue: 1,{ass_time(0)},{ass_time(total)},Tag,,0,0,0,,{ass_escape(args.tag)}",
    ]
    for s, e, p in events:
        ass.append(f"Dialogue: 0,{ass_time(s)},{ass_time(e)},Cap,,0,0,0,,{{\\fad(60,40)}}{ass_escape(p)}")
    (tmp / "subs.ass").write_text("\n".join(ass), encoding="utf-8")

    # 3. 背景（画像ごとにズーム → 連結）
    imgs = args.images or sorted(str(p) for p in (Path(__file__).parent / "images").glob("*.jpg"))
    n = max(1, int(total // SEC_PER_IMAGE) + 1)
    random.seed(args.seed)
    pool = list(imgs) if args.images else random.sample(imgs, min(n, len(imgs)))   # 指定時は指定順（話の流れに合わせる）
    pick = (pool * n)[:n]
    seg = total / n
    frames = int(seg * FPS) + 1
    clips = []
    for i, img in enumerate(pick):
        out = tmp / f"bg{i}.mp4"
        zoom = f"zoompan=z='min(1.0+0.0009*on,1.25)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={W}x{H}:fps={FPS}"
        vf = f"scale={W * 2}:{H * 2}:force_original_aspect_ratio=increase,crop={W * 2}:{H * 2},{zoom},eq=brightness=-0.26:saturation=0.8,gblur=sigma=1.2"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-i", img, "-vf", vf, "-frames:v", str(frames),
                        "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", str(out)], check=True)
        clips.append(out)
    (tmp / "list.txt").write_text("".join(f"file '{c}'\n" for c in clips))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(tmp / "list.txt"),
                    "-c", "copy", str(tmp / "bg.mp4")], check=True)

    # 4. 合成
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(tmp / "bg.mp4"), "-i", str(tmp / "voice.wav"),
                    "-vf", f"ass={tmp / 'subs.ass'}", "-t", f"{total:.2f}",
                    "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", args.out], check=True)
    print(f"done: {args.out} ({total:.1f}s, {len(sents)} sentences)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("--out", default="out.mp4")
    ap.add_argument("--model", required=True)
    ap.add_argument("--voices", required=True)
    ap.add_argument("--voice", default="af_heart")
    ap.add_argument("--speed", type=float, default=1.08)
    ap.add_argument("--images", nargs="*")
    ap.add_argument("--tag", default="Fiction · Confess At 2AM")
    ap.add_argument("--seed", type=int, default=7)
    build(ap.parse_args())
