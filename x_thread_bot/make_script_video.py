"""
台本スクロール型の縦型動画（「Act like ...」演技チャレンジ風の見た目）
作成日: 20261202

見た目:
  - 上2/3に白い紙のカード。上部に小さな赤いロゴ文字と罫線
  - セリフは太字イタリックのセリフ体（黒）、演技の指示（カッコ書き）は暗い赤
  - カード内の文章が、読み上げに合わせてゆっくり上へスクロール
  - 背景は暗い部屋の画像を強くぼかして暗くしたもの（ゆっくりズーム）
音声: Kokoro のささやき寄りの声でセリフだけを読む（指示は読まない）＋薄い不安感のBGM
使い方:
  python make_script_video.py scripts_queue/xxx.json --out out.mp4 --model kokoro.onnx --voices voices.bin --bg bg.jpg
"""
import argparse, json, subprocess, tempfile
from pathlib import Path

import numpy as np
from tts_text import normalize
import soundfile as sf
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H, FPS, SR = 1080, 1920, 30, 24000
SERIF_BI = "/usr/share/fonts/truetype/liberation/LiberationSerif-BoldItalic.ttf"
SERIF_B = "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf"
PAPER = (250, 247, 242)
INK = (22, 18, 16)
RED = (128, 22, 18)
CARD_TOP, CARD_BOTTOM = 150, 1310          # カードの縦位置
HEADER_H = 110                             # ロゴと罫線の高さ
TEXT_W = 940


def wrap_runs(runs, font, width, draw):
    """runs=[(text,color)] を単語単位で折り返し、行ごとの [(text,color)] を返す"""
    lines, cur, cur_w = [], [], 0
    space = draw.textlength(" ", font=font)
    for text, color in runs:
        for word in text.split(" "):
            if not word:
                continue
            w = draw.textlength(word, font=font)
            add = w if not cur else w + space
            if cur and cur_w + add > width:
                lines.append(cur); cur, cur_w = [], 0; add = w
            cur.append((word, color)); cur_w += add
    if cur:
        lines.append(cur)
    return lines


def render_text_strip(title, lines_data, font, title_font):
    """台本全体を1枚の縦長画像に描き、各セリフの開始y座標を返す"""
    tmp = Image.new("RGB", (W, 10)); d = ImageDraw.Draw(tmp)
    lh = int(font.size * 1.22)
    blocks, y = [], 380                    # 最初は少し下から始める
    t_lines = wrap_runs([(title, RED)], title_font, TEXT_W, d)
    tl_h = int(title_font.size * 1.25)
    y_title = y; y += tl_h * len(t_lines) + 70
    for direction, text in lines_data:
        runs = ([(f"({direction})", RED)] if direction else []) + [(text, INK)]
        wl = wrap_runs(runs, font, TEXT_W, d)
        blocks.append((y, wl)); y += lh * len(wl) + 60
    total_h = y + 700
    img = Image.new("RGB", (W, total_h), PAPER); d = ImageDraw.Draw(img)
    space = d.textlength(" ", font=font)

    def draw_lines(y0, wl, f, line_h):
        for i, ln in enumerate(wl):
            lw = sum(d.textlength(w, font=f) for w, _ in ln) + space * (len(ln) - 1)
            x = (W - lw) / 2
            for w, c in ln:
                d.text((x, y0 + i * line_h), w, font=f, fill=c); x += d.textlength(w, font=f) + space
    draw_lines(y_title, t_lines, title_font, tl_h)
    for y0, wl in blocks:
        draw_lines(y0, wl, font, lh)
    return img, [b[0] for b in blocks]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input"); ap.add_argument("--out", default="out.mp4")
    ap.add_argument("--model", required=True); ap.add_argument("--voices", required=True)
    ap.add_argument("--bg", required=True); ap.add_argument("--voice", default="af_nicole")
    ap.add_argument("--speed", type=float, default=1.1); ap.add_argument("--brand", default="CONFESS AT 2AM")
    a = ap.parse_args()
    from kokoro_onnx import Kokoro

    data = json.loads(Path(a.input).read_text(encoding="utf-8"))
    tmp = Path(tempfile.mkdtemp())
    k = Kokoro(a.model, a.voices)

    # 1. 声（セリフのみ。指示に応じて速さと間を変える）
    lead, t = 1.8, 1.8
    audio, starts = [np.zeros(int(lead * SR), np.float32)], []
    for direction, text in data["lines"]:
        slow = direction in ("quiet", "voice shaking", "breathe", "look straight at him", "whisper")
        wav, _ = k.create(normalize(text), voice=a.voice, speed=a.speed * (0.9 if slow else 1.0), lang="en-us")
        wav = wav.astype(np.float32)
        pause = 0.85 if direction else 0.5
        if direction == "breathe":
            audio.append(np.zeros(int(0.6 * SR), np.float32)); t += 0.6
        starts.append(t); audio += [wav, np.zeros(int(pause * SR), np.float32)]
        t += len(wav) / SR + pause
    total = t + 1.5
    audio.append(np.zeros(int(1.5 * SR), np.float32))
    sf.write(tmp / "v.wav", np.concatenate(audio), SR)
    dur = f"{total:.2f}"
    run = lambda c: subprocess.run(c, check=True)
    run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(tmp / "v.wav"), "-af",
         "highpass=f=90,lowpass=f=7000,aecho=0.85:0.6:28|55:0.16|0.09,acompressor=threshold=-22dB:ratio=3,volume=1.6",
         "-ar", "48000", "-ac", "2", str(tmp / "voice.wav")])
    run(["ffmpeg", "-y", "-loglevel", "error", "-filter_complex",
         f"anoisesrc=color=brown:amplitude=0.04:d={dur}:r=48000[n];sine=f=55:d={dur}:r=48000,volume=0.08,tremolo=f=0.12:d=0.7[a];"
         f"sine=f=58.3:d={dur}:r=48000,volume=0.05[b];[n][a][b]amix=inputs=3:normalize=0,lowpass=f=900,afade=t=in:d=2,afade=t=out:st={total - 1.5:.2f}:d=1.5[o]",
         "-map", "[o]", "-ac", "2", str(tmp / "bed.wav")])
    run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(tmp / "voice.wav"), "-i", str(tmp / "bed.wav"), "-filter_complex",
         "[1:a]volume=0.5[b];[0:a][b]amix=inputs=2:duration=longest:normalize=0,loudnorm=I=-15:TP=-1.5:LRA=11",
         "-ar", "48000", str(tmp / "mix.wav")])

    # 2. 台本の長い紙（スクロール用）
    font = ImageFont.truetype(SERIF_BI, 66); title_font = ImageFont.truetype(SERIF_BI, 74)
    strip, ys = render_text_strip(data["title"], data["lines"], font, title_font)
    strip.save(tmp / "strip.png")
    # 読んでいるセリフがカードの上から約1/3に来るように、時刻→スクロール量の対応点を作る
    view_h = CARD_BOTTOM - CARD_TOP - HEADER_H
    anchor = int(view_h * 0.32)
    pts = [(0.0, 0.0)] + [(st, max(0, y - anchor)) for st, y in zip(starts, ys)] + [(total, max(0, ys[-1] - anchor) + 120)]
    expr = "0"
    for (t0, y0), (t1, y1) in reversed(list(zip(pts[:-1], pts[1:]))):
        expr = f"if(lt(t,{t1:.3f}),{y0:.1f}+({y1 - y0:.1f})*(t-{t0:.3f})/{max(t1 - t0, 0.001):.3f},{expr})"

    # 3. 静止レイヤー（背景・カード枠・ロゴ）を1枚に
    bg = Image.open(a.bg).convert("RGB")
    s = max(W / bg.width, H / bg.height) * 1.15
    bg = bg.resize((int(bg.width * s), int(bg.height * s)))
    bg = bg.crop(((bg.width - W) // 2, (bg.height - H) // 2, (bg.width - W) // 2 + W, (bg.height - H) // 2 + H))
    bg = bg.filter(ImageFilter.GaussianBlur(14)).point(lambda v: int(v * 0.55))
    bg.save(tmp / "bg.png")
    frame = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(frame)
    d.rounded_rectangle((0, CARD_TOP, W, CARD_BOTTOM), radius=34, fill=PAPER + (255,))
    # カードの中のスクロール窓は透明にして、下の紙の帯を見せる
    hole = Image.new("L", (W, H), 255); ImageDraw.Draw(hole).rectangle((0, CARD_TOP + HEADER_H, W, CARD_BOTTOM - 30), fill=0)
    frame.putalpha(Image.fromarray(np.minimum(np.array(frame.split()[3]), np.array(hole))))
    d = ImageDraw.Draw(frame)
    d.text((W / 2, CARD_TOP + 52), a.brand, font=ImageFont.truetype(SERIF_B, 40), fill=RED, anchor="mm")
    d.line((50, CARD_TOP + HEADER_H - 14, W - 50, CARD_TOP + HEADER_H - 14), fill=INK, width=3)
    # スクロール窓の上下を紙色でフェード（文字が罫線や縁に食い込んで見えないように）
    fade = 80
    for i in range(fade):
        a_ = int(255 * (1 - i / fade) ** 1.6)
        d.line((0, CARD_TOP + HEADER_H + i, W, CARD_TOP + HEADER_H + i), fill=PAPER + (a_,))
        d.line((0, CARD_BOTTOM - 30 - i, W, CARD_BOTTOM - 30 - i), fill=PAPER + (a_,))
    frame.save(tmp / "frame.png")

    # 4. 合成: 背景(ゆっくりズーム) → 紙の帯をスクロール窓に → 枠
    win_y, win_h = CARD_TOP + HEADER_H, CARD_BOTTOM - 30 - (CARD_TOP + HEADER_H)
    fc = (f"[0:v]scale={W * 2}:{H * 2},zoompan=z='1+0.0004*on':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={W}x{H}:fps={FPS}[bg];"
          f"[1:v]crop={W}:{win_h}:0:'{expr}'[txt];"
          f"[bg][txt]overlay=0:{win_y}[a];[a][2:v]overlay=0:0,format=yuv420p[v]")
    run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-framerate", str(FPS), "-t", dur, "-i", str(tmp / "bg.png"),
         "-loop", "1", "-framerate", str(FPS), "-t", dur, "-i", str(tmp / "strip.png"),
         "-loop", "1", "-framerate", str(FPS), "-t", dur, "-i", str(tmp / "frame.png"),
         "-i", str(tmp / "mix.wav"), "-filter_complex", fc, "-map", "[v]", "-map", "3:a", "-t", dur,
         "-c:v", "libx264", "-preset", "medium", "-crf", "23", "-maxrate", "6M", "-bufsize", "12M",
         "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", a.out])
    print(f"done: {a.out} ({total:.1f}s)")


if __name__ == "__main__":
    main()
