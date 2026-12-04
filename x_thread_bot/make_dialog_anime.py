"""
会話劇の2Dアニメ動画（フラットなイラスト＋口パク＋ボイスチェンジャー風の声）
作成日: 20261204

見た目:
  - 黒背景。上の黒帯に短いタイトル（1〜2語）、中央に白いパネル（16:9）
  - キャラクターはコードで描くオリジナルのフラットなイラスト（毎回まったく同じ見た目＝人物が変わらない）
  - 話している人物だけ口がパクパク動き、少し上下に揺れる
  - 電話の場面はパネルを左右に分割（split）、片方だけの場面は1人を大きく（solo）
  - セリフは話者の横に大きな太字（黒字＋白フチ）で出す
音: Kokoro の声をキャラごとにピッチを変えてボイスチェンジャー風に。冒頭0.3秒以内に効果音
台本 JSON:
  {"title": "2 AM CALL", "cast": {"me": {...}, "him": {...}},
   "lines": [{"who": "him", "text": "...", "layout": "split|solo", "sfx": "phone_buzz"}], "opener_sfx": "phone_buzz"}
  cast の項目: voice, pitch(声の高さ倍率), hair(色), hair_style(ponytail|short|bun|bob), top(服の色), glasses(bool), side(left|right)
使い方: python make_dialog_anime.py dialog/xxx.json --out out.mp4 --model kokoro.onnx --voices voices.bin
"""
import argparse, json, subprocess, tempfile, textwrap
from pathlib import Path

import numpy as np
import soundfile as sf
from PIL import Image, ImageDraw, ImageFont

from tts_text import normalize

W, H, FPS, SR = 1080, 1920, 30, 24000
PANEL = (0, 500, 1080, 1340)            # 白いパネル（縦長画面で大きく見せる。セーフエリア内）
TITLE_Y = 395
BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
INK = (20, 20, 20)
SKIN = (255, 255, 255)
SFX = Path(__file__).parent / "sfx"


def rgb(h):
    h = h.lstrip("#"); return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


# ---------- キャラクター（フラットなイラストをコードで描く） ----------
def draw_char(d: ImageDraw.ImageDraw, cx: int, base: int, s: float, c: dict, mouth: float, talk_bob: float, phone: bool, face_right: bool):
    lw = max(4, int(9 * s)); top = rgb(c.get("top", "#2f8f8a")); hair = rgb(c.get("hair", "#3a2a1f"))
    by = base - int(talk_bob * 6 * s)
    # 胴体（台形）
    body_w, body_h = int(230 * s), int(300 * s)
    d.polygon([(cx - body_w // 2 + 25 * s, by - body_h), (cx + body_w // 2 - 25 * s, by - body_h),
               (cx + body_w // 2, by), (cx - body_w // 2, by)], fill=top, outline=INK, width=lw)
    # 頭
    hr = int(105 * s); hy = by - body_h - int(85 * s)
    style = c.get("hair_style", "short")
    if style in ("ponytail", "bob", "long"):            # 後ろ髪
        if style == "ponytail":
            px = cx + (-1 if face_right else 1) * int(105 * s)
            d.ellipse([px - 45 * s, hy - 10 * s, px + 45 * s, hy + 150 * s], fill=hair, outline=INK, width=lw)
        else:
            d.rounded_rectangle([cx - hr - 12 * s, hy - 20 * s, cx + hr + 12 * s, hy + (150 if style == "long" else 95) * s],
                                radius=int(40 * s), fill=hair, outline=INK, width=lw)
    d.ellipse([cx - hr, hy - hr, cx + hr, hy + hr], fill=SKIN, outline=INK, width=lw)
    # 前髪
    if style == "short":
        d.chord([cx - hr - 6 * s, hy - hr - 18 * s, cx + hr + 6 * s, hy + hr * 0.55], 180, 360, fill=hair, outline=INK, width=lw)
    elif style == "bun":
        d.ellipse([cx - 45 * s, hy - hr - 70 * s, cx + 45 * s, hy - hr + 15 * s], fill=hair, outline=INK, width=lw)
        d.chord([cx - hr - 4 * s, hy - hr - 6 * s, cx + hr + 4 * s, hy + hr * 0.3], 180, 360, fill=hair, outline=INK, width=lw)
    else:
        d.chord([cx - hr - 4 * s, hy - hr - 10 * s, cx + hr + 4 * s, hy + hr * 0.45], 180, 360, fill=hair, outline=INK, width=lw)
    # 目（少し横を向く）
    off = (1 if face_right else -1) * int(14 * s)
    for ex in (cx - int(38 * s) + off, cx + int(38 * s) + off):
        d.ellipse([ex - 20 * s, hy + 8 * s, ex + 20 * s, hy + 36 * s], fill=(255, 255, 255), outline=INK, width=max(3, lw - 3))
        d.ellipse([ex - 9 * s + off * 0.3, hy + 13 * s, ex + 9 * s + off * 0.3, hy + 31 * s], fill=INK)
    if c.get("glasses"):
        for ex in (cx - int(38 * s) + off, cx + int(38 * s) + off):
            d.rounded_rectangle([ex - 30 * s, hy + 2 * s, ex + 30 * s, hy + 42 * s], radius=int(10 * s), outline=INK, width=max(3, lw - 3))
        d.line([cx - 8 * s + off, hy + 20 * s, cx + 8 * s + off, hy + 20 * s], fill=INK, width=max(3, lw - 3))
    # 口（mouth 0〜1 で開く）
    mx, my = cx + off, hy + int(68 * s)
    if mouth > 0.15:
        mh = int((10 + 26 * mouth) * s)
        d.ellipse([mx - 18 * s, my - mh // 2, mx + 18 * s, my + mh // 2], fill=(90, 20, 30), outline=INK, width=max(3, lw - 4))
    else:
        d.line([mx - 16 * s, my, mx + 16 * s, my], fill=INK, width=max(3, lw - 3))
    # 腕と電話
    if phone:
        side = 1 if not face_right else -1
        ax = cx + side * int(hr * 0.95)
        d.line([cx + side * int(body_w * 0.38), by - body_h + 40 * s, ax, hy + 40 * s], fill=top, width=int(38 * s))
        d.rounded_rectangle([ax - 18 * s, hy - 40 * s, ax + 18 * s, hy + 40 * s], radius=int(8 * s), fill=(250, 250, 250), outline=INK, width=lw)


# ---------- 文字 ----------
def caption(img: Image.Image, text: str, cx: int, cy: int, maxw: int, size: int = 76):
    d = ImageDraw.Draw(img); f = ImageFont.truetype(BOLD, size)
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if d.textlength(t, font=f) > maxw and cur:
            lines.append(cur); cur = w
        else:
            cur = t
    lines.append(cur)
    lh = int(size * 1.15); y0 = cy - lh * len(lines) // 2
    for i, ln in enumerate(lines):
        d.text((cx, y0 + i * lh + lh // 2), ln, font=f, fill=INK, anchor="mm", stroke_width=10, stroke_fill=(255, 255, 255))


# ---------- 音 ----------
def voice_line(k, text, c):
    wav, sr = k.create(normalize(text), voice=c["voice"], speed=c.get("speed", 1.12), lang="en-us")
    tmp = Path(tempfile.mkdtemp()); sf.write(tmp / "a.wav", wav, sr)
    p = c.get("pitch", 1.0)          # ボイスチェンジャー風：再生速度で音程を変え、長さだけ元に戻す
    af = f"asetrate={int(SR * p)},aresample={SR},atempo={1 / p:.4f},highpass=f=120,lowpass=f=7500,deesser=i=0.5"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(tmp / "a.wav"), "-af", af, "-ar", str(SR), "-ac", "1", str(tmp / "b.wav")], check=True)
    y, _ = sf.read(tmp / "b.wav")
    idx = np.where(np.abs(y) > 0.02)[0]
    if len(idx):
        y = y[max(0, idx[0] - 240): idx[-1] + 1200]
    return y.astype(np.float32)


def build(a):
    from kokoro_onnx import Kokoro
    data = json.loads(Path(a.input).read_text(encoding="utf-8"))
    k = Kokoro(a.model, a.voices); cast = data["cast"]
    lead, gap = 0.15, 0.12
    segs, t = [], lead
    for ln in data["lines"]:
        y = voice_line(k, ln["text"], cast[ln["who"]])
        segs.append({**ln, "t0": t, "t1": t + len(y) / SR, "wav": y}); t += len(y) / SR + ln.get("pause", gap)
    total = t + 0.6
    voice = np.zeros(int(total * SR), np.float32)
    for sg in segs:
        s0 = int(sg["t0"] * SR); voice[s0:s0 + len(sg["wav"])] += sg["wav"]
    # 口パク用の音量（フレーム単位）
    env = np.array([np.abs(voice[int(i / FPS * SR): int((i + 1) / FPS * SR)]).mean() for i in range(int(total * FPS))])
    env = np.clip(env / (np.percentile(env[env > 0], 90) + 1e-9), 0, 1)

    tmp = Path(tempfile.mkdtemp()); sf.write(tmp / "voice.wav", voice, SR)
    # 効果音
    cues = [(0.05, data.get("opener_sfx", "phone_buzz"), 0.8)] + [(sg["t0"] - 0.05, sg["sfx"], 0.7) for sg in segs if sg.get("sfx")]
    inputs = ["-i", str(tmp / "voice.wav")]; fc = ["[0:a]aformat=channel_layouts=stereo,volume=1.4[v]"]; lab = ["[v]"]
    for j, (t0, name, vol) in enumerate(cues):
        if not (SFX / f"{name}.mp3").exists():
            continue
        inputs += ["-i", str(SFX / f"{name}.mp3")]; n = len(lab)
        ms = max(0, int(t0 * 1000)); fc.append(f"[{n}:a]volume={vol},aformat=channel_layouts=stereo,adelay={ms}|{ms}[s{n}]"); lab.append(f"[s{n}]")
    fc.append("".join(lab) + f"amix=inputs={len(lab)}:duration=first:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11[o]")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex", ";".join(fc), "-map", "[o]",
                    "-ar", "48000", str(tmp / "mix.wav")], check=True)

    # 映像
    names = list(cast)
    left = next((n for n in names if cast[n].get("side") == "left"), names[0])
    right = next((n for n in names if n != left), names[-1])
    tf = ImageFont.truetype(BOLD, 104)
    px0, py0, px1, py1 = PANEL; pw, ph = px1 - px0, py1 - py0

    def frame(i):
        t_ = i / FPS
        cur = next((sg for sg in segs if sg["t0"] - 0.05 <= t_ < (segs[segs.index(sg) + 1]["t0"] if segs.index(sg) + 1 < len(segs) else total)), segs[0])
        speaking = cur["who"] if cur["t0"] <= t_ <= cur["t1"] else None
        m = env[min(i, len(env) - 1)] if speaking else 0.0
        mouth = 1.0 if (m > 0.25 and (i // 3) % 2 == 0) else (0.5 if m > 0.25 else 0.0)
        img = Image.new("RGB", (W, H), (0, 0, 0)); d = ImageDraw.Draw(img)
        d.text((W // 2, TITLE_Y), data.get("title", ""), font=tf, fill=(255, 255, 255), anchor="mm")
        d.rectangle(PANEL, fill=(255, 255, 255))
        if cur.get("layout", "split") == "split":
            d.line([W // 2, py0 + 20, W // 2, py1 - 20], fill=INK, width=9)
            for who, cx, fr in ((left, px0 + pw // 4, True), (right, px0 + 3 * pw // 4, False)):
                draw_char(d, cx, py1 + 60, 1.25, cast[who], mouth if who == speaking else 0, m if who == speaking else 0, True, fr)
            ccx = px0 + (pw // 4 if cur["who"] == left else 3 * pw // 4); maxw = pw // 2 - 50; ccy = py0 + int(ph * 0.86)
        else:
            who = cur["who"]; cxx = px0 + pw // 3 if who == left else px0 + 2 * pw // 3
            draw_char(d, cxx, py1 + 90, 1.6, cast[who], mouth if who == speaking else 0, m if who == speaking else 0, cur.get("phone", True), who == left)
            ccx = px0 + (3 * pw // 4 if who == left else pw // 4) + (20 if who == left else -20); maxw = pw // 2 - 40; ccy = py0 + ph // 2 - 60
        if cur["t0"] - 0.05 <= t_:
            caption(img, cur["text"], ccx, ccy, maxw, 70 if len(cur["text"].split()) <= 6 else 56)
        return img

    n = int(total * FPS)
    p = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
                          "-i", "-", "-i", str(tmp / "mix.wav"), "-map", "0:v", "-map", "1:a", "-t", f"{total:.2f}",
                          "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
                          "-movflags", "+faststart", a.out], stdin=subprocess.PIPE)
    for i in range(n):
        p.stdin.write(frame(i).tobytes())
    p.stdin.close(); p.wait()
    print(f"done: {a.out} ({total:.1f}s, {len(segs)} lines)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("input"); ap.add_argument("--out", required=True)
    ap.add_argument("--model", required=True); ap.add_argument("--voices", required=True)
    build(ap.parse_args())
