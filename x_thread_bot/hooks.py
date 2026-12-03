"""
冒頭の「掴み」（最初の2〜5秒）を作って本編の前に付ける
作成日: 20261202 / 改訂: 20261202（直線的なフェードを廃止し、光・ピント・音で止める演出に）

演出の考え方:
  - 動きはすべてイージング（ゆっくり始まり、すっと止まる）。一定速度のフェードは使わない
  - 「ピントが合う」「部屋が光る」「心音」「机の上のバイブ」など、現実の知覚に近い変化で目を止める
  - 文字は単語ごとに浮かび上がる。広告的な煽り文句（Wait for the end 等）は使わず、話そのものの一文で引く
種類（--kind）:
  question  : 暗闇からピントが合ってくる場面＋心音2拍＋問いの文が単語ごとに浮かぶ
  cold_open : 結末の場面に手書き風カード（“本文” ＋ — 署名）が置かれる＋ささやきで読み上げ → 暗転して「Twelve hours earlier」
  tease     : 後半の場面が心音に合わせて一瞬ずつ見える（暖色の光漏れ）＋話の核心に触れる一文（tease_line）
  buzz      : 暗い部屋 → 通知で画面が点灯し部屋がふわっと明るくなる＋机の上のバイブ音＋通知バナーが降りてくる
JSON で使う項目: hook_question / climax_line / climax_scene / climax_card{message, signature} / tease_line / notification{app, text}
"""
import argparse, json, math, subprocess, tempfile
from pathlib import Path

import numpy as np
from tts_text import normalize
from layout import SAFE_W, SAFE_CX, TITLE_Y, CAPTION_Y, LOWER_Y
import soundfile as sf
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont

W, H, FPS, SR = 1080, 1920, 30, 48000
SANS_B = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
SANS = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
SERIF_I = "/usr/share/fonts/truetype/liberation/LiberationSerif-Italic.ttf"
SERIF_BI = "/usr/share/fonts/truetype/liberation/LiberationSerif-BoldItalic.ttf"
run = lambda c: subprocess.run([str(x) for x in c], check=True)
EMOJI = __import__("re").compile("[\U0001F000-\U0001FAFF☀-➿️‍]")


# ---------- イージング ----------
def ease_out(x): x = min(max(x, 0), 1); return 1 - (1 - x) ** 3
def ease_in_out(x): x = min(max(x, 0), 1); return x * x * (3 - 2 * x)
def ease_back(x, s=1.4):
    x = min(max(x, 0), 1); x -= 1
    return x * x * ((s + 1) * x + s) + 1


# ---------- 画像 ----------
def cover(path, scale=1.18):
    im = Image.open(path).convert("RGB")
    s = max(W / im.width, H / im.height) * scale
    return im.resize((int(im.width * s), int(im.height * s)), Image.LANCZOS)


def view(big, zoom, cx=0.5, cy=0.5):
    """大きめの画像から、zoom(1.0=全体)で切り出して W×H に"""
    w, h = big.width / zoom, big.height / zoom
    w, h = min(w, big.width), min(h, big.height)
    sc = min(w / W, h / H); w, h = W * sc, H * sc
    x = (big.width - w) * cx; y = (big.height - h) * cy
    return big.crop((int(x), int(y), int(x + w), int(y + h))).resize((W, H), Image.BILINEAR)


def grade(im, bright=1.0, blur=0.0, warm=0.0):
    if blur > 0.3:
        im = im.filter(ImageFilter.GaussianBlur(blur))
    im = ImageEnhance.Brightness(im).enhance(bright)
    if warm > 0:
        global LEAK
        if LEAK is None:   # 右上からにじむ柔らかい暖色の光（硬い境目が出ないよう大きくぼかす）
            g = Image.radial_gradient("L").resize((W * 2, H * 2)).point(lambda v: 255 - v)
            LEAK = g.crop((W // 2, 0, W // 2 + W, H)).filter(ImageFilter.GaussianBlur(80))
        leak = Image.new("RGB", (W, H), (255, 160, 80))
        im = Image.composite(leak, im, LEAK.point(lambda v: int(v * warm)))
    return im


def vignette():
    v = Image.radial_gradient("L").resize((W, H)).point(lambda p: int(min(255, p * 1.15)))
    return v


VIG = None
LEAK = None


def finish(im):
    global VIG
    if VIG is None:
        VIG = vignette()
    black = Image.new("RGB", (W, H), (0, 0, 0))
    return Image.composite(black, im, VIG.point(lambda p: int(p * 0.55)))


# ---------- 文字 ----------
class Words:
    """単語ごとに浮かび上がる文字（ソフトな影つき）"""
    def __init__(self, text, size=86, y_center=None, font=SANS_B, color=(248, 248, 248), maxw=SAFE_W):
        self.f = ImageFont.truetype(font, size); self.color = color
        d = ImageDraw.Draw(Image.new("RGB", (10, 10)))
        text = text.replace(" AM", " AM").replace(" PM", " PM")
        lines, cur = [], []
        for w in text.split(" "):
            t = " ".join(cur + [w])
            if cur and d.textlength(t, font=self.f) > maxw:
                lines.append(cur); cur = [w]
            else:
                cur.append(w)
        lines.append(cur)
        lh = int(size * 1.22); y0 = (y_center or H // 2) - lh * len(lines) // 2
        sp = d.textlength(" ", font=self.f); self.items = []
        for i, ln in enumerate(lines):
            lw = sum(d.textlength(w, font=self.f) for w in ln) + sp * (len(ln) - 1); x = SAFE_CX - lw / 2
            for w in ln:
                self.items.append((x, y0 + i * lh, w)); x += d.textlength(w, font=self.f) + sp

    def draw(self, im, t, start=0.0, stagger=0.09, dur=0.35, rise=14):
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0)); sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        dl, ds = ImageDraw.Draw(layer), ImageDraw.Draw(sh)
        for k, (x, y, w) in enumerate(self.items):
            p = ease_out((t - start - k * stagger) / dur)
            if p <= 0:
                continue
            a = int(255 * p); dy = rise * (1 - p)
            ds.text((x, y + dy + 4), w, font=self.f, fill=(0, 0, 0, int(a * 0.85)))
            dl.text((x, y + dy), w, font=self.f, fill=self.color + (a,))
        base = im.convert("RGBA")
        base = Image.alpha_composite(base, sh.filter(ImageFilter.GaussianBlur(7)))
        return Image.alpha_composite(base, layer).convert("RGB")


def note_card(message, signature):
    """クリーム色の手書き風カード：引用符つきの本文（イタリック）＋右寄せの — 署名"""
    cw, ch = 760, 420
    card = Image.new("RGBA", (cw, ch), (0, 0, 0, 0)); d = ImageDraw.Draw(card)
    d.rounded_rectangle((0, 0, cw - 1, ch - 1), radius=18, fill=(244, 236, 220, 255))
    noise = Image.effect_noise((cw, ch), 18).convert("L").point(lambda v: int(v * 0.10))
    card.paste((120, 100, 70, 255), (0, 0), noise)
    d.text((cw / 2, 150), f"“{message}”", font=ImageFont.truetype(SERIF_I, 64), fill=(40, 30, 25), anchor="mm")
    d.text((cw - 70, 290), f"— {signature}", font=ImageFont.truetype(SERIF_BI, 60), fill=(90, 20, 20), anchor="rm")
    return card.rotate(-4, expand=True, resample=Image.BICUBIC)


def notif_banner(app, text):
    text = EMOJI.sub("", text).replace("  ", " ").strip()
    im = Image.new("RGBA", (W, 300), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.rounded_rectangle((40, 20, W - 40, 260), radius=48, fill=(245, 245, 247, 238))
    d.rounded_rectangle((80, 70, 180, 170), radius=24, fill=(255, 59, 48))
    d.text((130, 120), "31" if app.lower() == "calendar" else app[:1].upper(), font=ImageFont.truetype(SANS_B, 52), fill="white", anchor="mm")
    d.text((210, 78), app.upper(), font=ImageFont.truetype(SANS, 34), fill=(110, 110, 115))
    d.text((W - 90, 78), "now", font=ImageFont.truetype(SANS, 34), fill=(110, 110, 115), anchor="ra")
    d.text((210, 130), text, font=ImageFont.truetype(SANS_B, 46), fill=(20, 20, 22))
    return im


# ---------- 音（すべて合成） ----------
def t_axis(d): return np.arange(int(d * SR)) / SR


def heartbeat(d, at=(0.0,), vol=0.9):
    out = np.zeros(int(d * SR))
    for t0 in at:
        for off, amp in ((0.0, 1.0), (0.2, 0.7)):         # lub-dub
            s = int((t0 + off) * SR); n = int(0.35 * SR)
            if s >= len(out):
                continue
            tt = np.arange(min(n, len(out) - s)) / SR
            out[s:s + len(tt)] += amp * np.sin(2 * np.pi * (58 - 18 * tt) * tt) * np.exp(-14 * tt) * (1 - np.exp(-400 * tt))
    return out * vol


def vibration(d, start=0.0, pulses=2, vol=0.8):
    """机の上で震えるスマホ：低いうなり＋表面のビリつき"""
    out = np.zeros(int(d * SR)); rng = np.random.default_rng(1)
    for k in range(pulses):
        s = int((start + k * 0.62) * SR); n = int(0.4 * SR)
        if s >= len(out):
            break
        tt = np.arange(min(n, len(out) - s)) / SR
        env = np.minimum(1, tt / 0.02) * np.minimum(1, (0.4 - tt) / 0.04)
        motor = np.sin(2 * np.pi * 150 * tt) + 0.5 * np.sin(2 * np.pi * 300 * tt) + 0.25 * np.sign(np.sin(2 * np.pi * 150 * tt))
        rattle = rng.standard_normal(len(tt)) * (0.5 + 0.5 * np.sin(2 * np.pi * 150 * tt)) * 0.35
        out[s:s + len(tt)] += (motor * 0.5 + rattle) * env
    return out * vol


def air(d, start, length, vol=0.35, bright=False):
    """やわらかい空気音（ホワイトノイズを丸めたもの）"""
    out = np.zeros(int(d * SR)); s = int(start * SR); n = min(int(length * SR), len(out) - s)
    if n <= 0:
        return out
    x = np.random.default_rng(2).standard_normal(n)
    k = 6 if bright else 40
    x = np.convolve(x, np.ones(k) / k, mode="same")
    env = np.sin(np.pi * np.arange(n) / n) ** 2
    out[s:s + n] = x * env * vol * (3 if not bright else 1.5)
    return out


def drone(d, vol=0.12):
    t = t_axis(d)
    return (np.sin(2 * np.pi * 55 * t) + 0.7 * np.sin(2 * np.pi * 58.3 * t)) * vol * np.minimum(1, t / 0.6)


def write_audio(path, sig, extra=None):
    sig = sig / max(1.0, np.abs(sig).max() / 0.9)
    st = np.stack([sig, sig], axis=1).astype(np.float32)
    sf.write(path, st, SR)


# ---------- フレーム描画 → mp4 ----------
def render(frames_fn, dur, audio_path, out):
    n = int(dur * FPS)
    p = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
                          "-i", "-", "-i", str(audio_path), "-map", "0:v", "-map", "1:a", "-t", f"{dur}",
                          "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
                          "-c:a", "aac", "-ar", str(SR), "-ac", "2", str(out)], stdin=subprocess.PIPE)
    for i in range(n):
        p.stdin.write(frames_fn(i / FPS).tobytes())
    p.stdin.close(); p.wait()


def tts(model, voices, text, path, speed=0.92):
    """ブランドの声：耳元のささやき（高域の息っぽさを足し、低域を削り、声の後ろに息のノイズを薄く敷く）"""
    from kokoro_onnx import Kokoro
    k = Kokoro(str(model), str(voices))
    wav, sr = k.create(normalize(text), voice="af_nicole", speed=speed, lang="en-us")
    wav = np.interp(np.arange(0, len(wav), sr / SR), np.arange(len(wav)), wav)   # 48kHz に
    idx = np.where(np.abs(wav) > 0.02)[0]                                          # 前後の無音を詰める
    if len(idx):
        wav = wav[max(0, idx[0] - 480): idx[-1] + 2400]
    # 20261203: 高域強調＋息ノイズはガサガサの原因だったので廃止。歯擦音を抑え、高域を丸めて近い距離の残響を薄く
    raw = Path(tempfile.mkdtemp()) / "v.wav"; sm = raw.with_name("s.wav")
    sf.write(raw, wav.astype(np.float32), SR)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw), "-af",
                    "deesser=i=0.6,highpass=f=120,lowpass=f=5500,aecho=0.8:0.5:20:0.12", "-ar", str(SR), "-ac", "1", str(sm)], check=True)
    y, _ = sf.read(sm)
    y = y / (np.abs(y).max() + 1e-9) * 0.8
    return y, len(y) / SR


def place(sig, voice, start, vol=1.5):
    out = sig.copy(); s = int(start * SR); n = min(len(voice), len(out) - s)
    if n > 0:
        out[s:s + n] += voice[:n] * vol
    return out


def build_intro(kind, data, scene_dir, model, voices, out):
    tmp = Path(tempfile.mkdtemp())
    scenes = sorted(Path(scene_dir).glob("scene_*.jpg"))

    if kind == "question":
        big = cover(scenes[0]); words = Words(data["hook_question"], 84, CAPTION_Y)
        voice, vd = tts(model, voices, data["hook_question"], tmp / "v.wav", speed=1.0); dur = max(2.2, 0.1 + vd + 0.3)
        def f(t):
            p = ease_out(t / 1.1)
            im = grade(view(big, 1.18 - 0.10 * p), bright=0.25 + 0.55 * p, blur=26 * (1 - p))
            return words.draw(finish(im), t, start=0.05, stagger=0.07)
        sig = heartbeat(dur, at=(0.05,), vol=1.0) + drone(dur) * 0.6
        write_audio(tmp / "a.wav", place(sig, voice, 0.1)); render(f, dur, tmp / "a.wav", out); return

    if kind == "cold_open":
        big = cover(scenes[data["climax_scene"]])
        cc = data.get("climax_card")
        card = note_card(cc["message"], cc["signature"]) if cc else None
        line = Words(data["climax_line"], 72, LOWER_Y, font=SERIF_BI) if not cc else None
        voice, vd = tts(model, voices, data["climax_line"], tmp / "v.wav")
        d1 = max(3.2, vd + 1.4)
        later = Words("Twelve hours earlier", 58, CAPTION_Y, font=SERIF_I, color=(225, 220, 210)); d2 = 1.1
        dur = d1 + d2
        def f(t):
            if t < d1:
                p = ease_out(t / 1.2)
                im = grade(view(big, 1.22 - 0.12 * ease_in_out(t / d1)), bright=0.35 + 0.45 * p, blur=18 * (1 - p))
                im = finish(im)
                if card is not None:
                    q = ease_back((t - 0.35) / 0.7, 1.1)
                    if q > 0:
                        c = card.resize((max(1, int(card.width * (0.9 + 0.1 * q))), max(1, int(card.height * (0.9 + 0.1 * q)))))
                        a = c.split()[3].point(lambda v: int(v * min(1, q)))
                        y = int(CAPTION_Y - 40 + 60 * (1 - q))
                        im.paste(c, (SAFE_CX - c.width // 2, y), a)
                elif line:
                    im = line.draw(im, t, start=0.4)
                return im
            u = t - d1
            dark = Image.new("RGB", (W, H), (6, 6, 9))
            return later.draw(dark, u, start=0.15, stagger=0.12, dur=0.5, rise=6)
        sig = heartbeat(dur, at=(0.05,), vol=0.9) + drone(dur) * 0.5 + air(dur, d1 - 0.25, 0.9, 0.35)
        sv = np.zeros_like(sig); s = int(0.1 * SR); sv[s:s + len(voice)] = voice[:len(sv) - s] * 1.6
        write_audio(tmp / "a.wav", sig + sv); render(f, dur, tmp / "a.wav", out); return

    if kind == "tease":
        idx = [i for i in (7, 9, 11, 8) if i < len(scenes)]
        picks = [cover(scenes[i]) for i in idx] if len(idx) >= 3 else [cover(s) for s in (scenes[1:] or scenes)[:4]]
        line = Words(data.get("tease_line") or data["hook_question"], 74, LOWER_Y, font=SERIF_BI)
        beat = 0.42; t_line = 0.1
        voice, vd = tts(model, voices, data.get("tease_line") or data["hook_question"], tmp / "v.wav")
        dur = max(beat * len(picks) + 0.8, t_line + vd + 0.2)
        def f(t):
            k = min(int(t / beat), len(picks) - 1); u = (t - k * beat) / beat
            last = t >= beat * len(picks)
            if last:
                k, u = len(picks) - 1, 1.0
            pulse = math.exp(-((u * beat) / 0.12) ** 2) if not last else 0      # 心音の瞬間に光る
            im = grade(view(picks[k], 1.12 - 0.06 * ease_out(u)), bright=0.38 + 0.35 * pulse, blur=6 * (1 - ease_out(u * 2)), warm=0.45 * pulse)
            im = finish(im)
            return line.draw(im, t, start=0.05)
        sig = heartbeat(dur, at=tuple(beat * i for i in range(len(picks))), vol=1.0) + drone(dur) * 0.6
        write_audio(tmp / "a.wav", place(sig, voice, t_line)); render(f, dur, tmp / "a.wav", out); return

    if kind == "buzz":
        n = data["notification"]; big = cover(scenes[1] if len(scenes) > 1 else scenes[0]); ban = notif_banner(n["app"], n["text"])
        t_on = 0.0
        import re as _re
        wtxt = n.get("whisper") or _re.split(r"[\d,.:;!?]", EMOJI.sub("", n["text"]))[0].strip() or n["text"]   # 通知の頭だけを短くささやく
        voice, vd = tts(model, voices, wtxt, tmp / "v.wav", speed=1.02)
        t_v = 0.25
        dur = max(2.0, t_v + vd + 0.15)
        glow = Image.radial_gradient("L").resize((W, H)).point(lambda v: 255 - v)
        def f(t):
            on = ease_out((t - t_on) / 0.5) if t >= t_on else 0
            im = view(big, 1.10 - 0.04 * ease_in_out(t / dur), cx=0.5, cy=0.55)
            im = grade(im, bright=0.16 + 0.42 * on)                          # 画面の光で部屋が明るくなる
            light = Image.new("RGB", (W, H), (150, 190, 255))
            im = Image.composite(light, im, glow.point(lambda v: int(v * 0.22 * on)))
            im = finish(im)
            q = ease_back((t - t_on - 0.05) / 0.55)
            if q > 0:
                y = int(-280 + (300 + 280) * q)
                im.paste(ban, (0, y), ban)
            return im
        sig = vibration(dur, start=t_on, pulses=2, vol=0.9) + drone(dur) * 0.35 + air(dur, t_on, 0.25, 0.25, bright=True)
        write_audio(tmp / "a.wav", place(sig, voice, t_v, 1.3)); render(f, dur, tmp / "a.wav", out); return


SIGNATURE = "Some secrets come out at 2AM."


def build_outro(model, voices, out, handle="@confessat2am"):
    """毎回同じ締め：暗闇に署名の一文が浮かび、ささやきで読む（ブランドの音のロゴ）"""
    tmp = Path(tempfile.mkdtemp())
    voice, vd = tts(model, voices, SIGNATURE, tmp / "v.wav", speed=0.88)
    dur = max(3.0, 0.5 + vd + 1.0)
    line = Words(SIGNATURE, 60, CAPTION_Y - 30, font=SERIF_I, color=(232, 226, 214))
    tag = Words(handle, 38, CAPTION_Y + 80, font=SANS, color=(150, 150, 155))
    def f(t):
        im = Image.new("RGB", (W, H), (5, 5, 8))
        im = line.draw(im, t, start=0.35, stagger=0.1, dur=0.6, rise=6)
        return tag.draw(im, t, start=0.35 + vd, stagger=0, dur=0.6, rise=0)
    sig = drone(dur) * 0.35 + heartbeat(dur, at=(0.1,), vol=0.5)
    write_audio(tmp / "a.wav", place(sig, voice, 0.5)); render(f, dur, tmp / "a.wav", out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input"); ap.add_argument("--kind", required=True, choices=["none", "question", "cold_open", "tease", "buzz"])
    ap.add_argument("--scene-dir", required=True); ap.add_argument("--main", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--model"); ap.add_argument("--voices"); ap.add_argument("--main-seconds", type=float, default=0)
    ap.add_argument("--no-outro", action="store_true")
    a = ap.parse_args()
    data = json.loads(Path(a.input).read_text(encoding="utf-8"))
    tmp = Path(tempfile.mkdtemp())
    main_in = ["-i", a.main] if not a.main_seconds else ["-t", str(a.main_seconds), "-i", a.main]
    if a.kind == "none":                       # 20261203: 前置きなしで本編の一番強い一文から始める（トレンドの型）
        parts = [main_in]
    else:
        build_intro(a.kind, data, a.scene_dir, a.model, a.voices, tmp / "intro.mp4")
        parts = [["-i", tmp / "intro.mp4"], main_in]
    if not a.no_outro:
        build_outro(a.model, a.voices, tmp / "outro.mp4"); parts.append(["-i", tmp / "outro.mp4"])
    n = len(parts)
    fc = "".join(f"[{i}:v]fps=30,scale=1080:1920,setsar=1[v{i}];[{i}:a]aresample=48000[a{i}];" for i in range(n))
    fc += "".join(f"[v{i}][a{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=1[v][a]"
    run(["ffmpeg", "-y", "-loglevel", "error", *[x for p_ in parts for x in p_], "-filter_complex", fc, "-map", "[v]", "-map", "[a]",
         "-c:v", "libx264", "-preset", "medium", "-crf", "23", "-maxrate", "8M", "-bufsize", "16M", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", a.out])
    print("done", a.out)


if __name__ == "__main__":
    main()
