"""
冒頭の「掴み」（最初の2〜5秒）を作って本編の前に付ける
作成日: 20261202

種類（--kind）:
  question  : 大きな問いかけの文字＋画面が手前に寄る（パンチイン）＋低い衝撃音
  cold_open : 結末の一言を先に見せる（最後の場面＋読み上げ）→「12 hours earlier…」で本編へ
  tease     : 後半の場面を0.3秒ずつフラッシュで見せる＋上昇音＋「Wait for the end…」
  buzz      : スマホの通知バナーが降りてくる＋バイブ音＋画面の揺れ
queue の JSON に使う項目: hook_question / climax_line / climax_scene(場面番号) / notification {app, text}
使い方:
  python hooks.py queue/xxx.json --kind buzz --scene-dir <場面画像> --main <本編mp4> --out out.mp4 \
      --model kokoro.onnx --voices voices.bin [--main-seconds 6]
"""
import argparse, json, subprocess, tempfile
from pathlib import Path

import numpy as np
import soundfile as sf
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H, FPS = 1080, 1920, 30
BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
REG = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
run = lambda c: subprocess.run(c, check=True)


def cover(img_path, zoom=1.0):
    im = Image.open(img_path).convert("RGB")
    s = max(W / im.width, H / im.height) * zoom
    im = im.resize((int(im.width * s), int(im.height * s)), Image.LANCZOS)
    x, y = (im.width - W) // 2, (im.height - H) // 2
    return im.crop((x, y, x + W, y + H))


def text_png(path, text, size=96, color=(255, 255, 255), box=None, y=None):
    """縁取り付きの大きな中央テキスト（透明PNG）"""
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    f = ImageFont.truetype(BOLD, size)
    text = text.replace(" AM", "\u00a0AM").replace(" PM", "\u00a0PM")   # 「2 AM」を改行で分けない
    words, lines, cur = text.split(" "), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if d.textlength(t, font=f) > W - 140 and cur:
            lines.append(cur); cur = w
        else:
            cur = t
    lines.append(cur)
    lh = int(size * 1.2); y0 = (y if y is not None else H // 2) - lh * len(lines) // 2
    if box:
        d.rounded_rectangle((60, y0 - 40, W - 60, y0 + lh * len(lines) + 30), radius=36, fill=box)
    for i, ln in enumerate(lines):
        d.text((W / 2, y0 + i * lh + lh / 2), ln, font=f, fill=color, anchor="mm", stroke_width=8, stroke_fill=(0, 0, 0))
    im.save(path)


EMOJI = __import__("re").compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200d]")


def notif_png(path, app, text):
    """iPhone風の通知バナー（汎用デザイン）。絵文字はフォントに無いので除く"""
    text = EMOJI.sub("", text).replace("  ", " ").strip()
    im = Image.new("RGBA", (W, 300), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.rounded_rectangle((40, 20, W - 40, 260), radius=48, fill=(245, 245, 247, 236))
    d.rounded_rectangle((80, 70, 180, 170), radius=24, fill=(255, 59, 48))
    d.text((130, 120), "31", font=ImageFont.truetype(BOLD, 52), fill="white", anchor="mm")
    d.text((210, 78), app.upper(), font=ImageFont.truetype(REG, 34), fill=(110, 110, 115))
    d.text((W - 90, 78), "now", font=ImageFont.truetype(REG, 34), fill=(110, 110, 115), anchor="ra")
    d.text((210, 130), text, font=ImageFont.truetype(BOLD, 46), fill=(20, 20, 22))
    im.save(path)


def sfx(path, kind, dur):
    """効果音をffmpegで合成（著作権フリー）"""
    expr = {
        "impact": "0.95*sin(2*PI*(70-45*t)*t)*exp(-5*t)+0.25*(random(0)-0.5)*exp(-18*t)",
        "buzz": "0.55*sin(2*PI*165*t)*(0.6+0.4*sin(2*PI*28*t))*between(mod(t,0.75),0,0.42)",
        "riser": "0.5*sin(2*PI*(180*t+260*t*t))*(t/%.2f)" % dur,
        "whoosh": "0.6*(random(0)-0.5)*sin(PI*t/%.2f)" % dur,
        "ding": "0.45*(sin(2*PI*1318*t)+0.6*sin(2*PI*1760*t))*exp(-7*t)",
    }[kind]
    run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"aevalsrc='{expr}':s=48000:d={dur}",
         "-af", "lowpass=f=6000" if kind != "whoosh" else "bandpass=f=1200:w=900", "-ac", "2", str(path)])


def still_clip(out, img, dur, zoom_from=1.0, zoom_to=1.0, shake=False, flash=False, overlays=(), audio=None):
    """静止画→動きのある短い映像（パンチイン/揺れ/フラッシュ）＋重ねる画像＋音"""
    tmp = Path(tempfile.mkdtemp())
    big = cover(img, 1.0).resize((W * 2, H * 2), Image.LANCZOS); big.save(tmp / "b.png")
    n = int(dur * FPS)
    z = f"if(lt(on,8),{zoom_from}+({zoom_to}-{zoom_from})*on/8,{zoom_to})"
    vf = f"zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={n}:s={W}x{H}:fps={FPS},eq=brightness=-0.12"
    if shake:
        vf += f",scale={W + 60}:{H + 60},crop={W}:{H}:'30+18*sin(t*70)*between(mod(t,0.75),0,0.42)':'30+14*cos(t*61)*between(mod(t,0.75),0,0.42)'"
    if flash:
        vf += ",fade=t=in:st=0:d=0.12:color=white"
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-i", str(tmp / "b.png")]
    fc, last = f"[0:v]{vf}[v0]", "v0"
    for i, (png, x, y, t0, t1, slide) in enumerate(overlays, start=1):
        cmd += ["-loop", "1", "-i", str(png)]
        ypos = f"'if(lt(t-{t0},0.25),{y}-300+300*(t-{t0})/0.25,{y})'" if slide else str(y)
        fc += f";[{last}][{i}:v]overlay={x}:{ypos}:enable='between(t,{t0},{t1})'[v{i}]"; last = f"v{i}"
    if audio:
        cmd += ["-i", str(audio)]; amap = ["-map", f"{len(overlays) + 1}:a"]
    else:
        cmd += ["-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo"]; amap = ["-map", f"{len(overlays) + 1}:a"]
    cmd += ["-filter_complex", fc, "-map", f"[{last}]", *amap, "-t", f"{dur}", "-r", str(FPS),
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-ar", "48000", "-ac", "2", str(out)]
    run(cmd)


def mix(out, parts, dur):
    """[(wavパス, 開始秒, 音量)] を dur 秒に重ねる"""
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo:d={dur}"]
    fc = []
    for i, (p, st, vol) in enumerate(parts, start=1):
        cmd += ["-i", str(p)]; fc.append(f"[{i}:a]volume={vol},adelay={int(st * 1000)}|{int(st * 1000)}[a{i}]")
    fc.append("[0:a]" + "".join(f"[a{i}]" for i in range(1, len(parts) + 1)) + f"amix=inputs={len(parts) + 1}:normalize=0:duration=first[o]")
    run(cmd + ["-filter_complex", ";".join(fc), "-map", "[o]", "-t", f"{dur}", str(out)])


def tts(k, text, path, voice="af_nicole", speed=1.05):
    wav, sr = k.create(text, voice=voice, speed=speed, lang="en-us")
    sf.write(path, wav, sr)
    run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(path), "-af", "aecho=0.85:0.6:28|55:0.16|0.09,volume=1.8",
         "-ar", "48000", "-ac", "2", str(path).replace(".wav", "_48.wav")])
    return Path(str(path).replace(".wav", "_48.wav")), len(wav) / sr


def build_intro(kind, data, scene_dir, model, voices, out):
    tmp = Path(tempfile.mkdtemp())
    scenes = sorted(Path(scene_dir).glob("scene_*.jpg"))
    clips = []
    if kind == "question":
        sfx(tmp / "imp.wav", "impact", 1.6); mix(tmp / "a.wav", [(tmp / "imp.wav", 0, 1.0)], 2.6)
        text_png(tmp / "q.png", data["hook_question"], size=100, y=H // 2 - 120)
        still_clip(tmp / "c0.mp4", scenes[0], 2.6, 1.35, 1.0, flash=True, overlays=[(tmp / "q.png", 0, 0, 0, 2.6, False)], audio=tmp / "a.wav")
        clips.append(tmp / "c0.mp4")
    elif kind == "cold_open":
        from kokoro_onnx import Kokoro
        k = Kokoro(str(model), str(voices))
        v, d = tts(k, data["climax_line"], tmp / "cl.wav", speed=0.95)
        dur = d + 1.0
        sfx(tmp / "imp.wav", "impact", 1.6); mix(tmp / "a.wav", [(tmp / "imp.wav", 0, 0.9), (v, 0.35, 1.0)], dur)
        text_png(tmp / "c.png", data["climax_line"], size=84, y=H // 2 + 380)
        still_clip(tmp / "c0.mp4", scenes[data["climax_scene"]], dur, 1.3, 1.05, flash=True, overlays=[(tmp / "c.png", 0, 0, 0.3, dur, False)], audio=tmp / "a.wav")
        sfx(tmp / "wh.wav", "whoosh", 1.0); mix(tmp / "b.wav", [(tmp / "wh.wav", 0, 0.8)], 1.1)
        text_png(tmp / "e.png", "12 hours earlier…", size=76, color=(230, 230, 230))
        blk = tmp / "black.png"; Image.new("RGB", (W, H), (5, 5, 8)).save(blk)
        still_clip(tmp / "c1.mp4", blk, 1.1, overlays=[(tmp / "e.png", 0, 0, 0.1, 1.1, False)], audio=tmp / "b.wav")
        clips += [tmp / "c0.mp4", tmp / "c1.mp4"]
    elif kind == "tease":
        picks = [scenes[i] for i in (7, 9, 11, 8) if i < len(scenes)]
        if len(picks) < 3:                      # 場面が少ない台本型は、背景以外を順に使う
            picks = (scenes[1:] or scenes)[:4]
        sfx(tmp / "r.wav", "riser", 1.6); mix(tmp / "a.wav", [(tmp / "r.wav", 0, 0.8)], 1.6)
        text_png(tmp / "w.png", "Wait for the end…", size=88, y=H - 520)
        for i, p in enumerate(picks):
            still_clip(tmp / f"t{i}.mp4", p, 0.4, 1.15, 1.0, flash=True, overlays=[(tmp / "w.png", 0, 0, 0, 0.4, False)])
            clips.append(tmp / f"t{i}.mp4")
        # 音は連結後に重ねるため、最初のクリップだけ音付きにはしない（下で差し替え）
        (tmp / "tease_audio.wav").write_bytes((tmp / "a.wav").read_bytes())
    elif kind == "buzz":
        n = data["notification"]
        notif_png(tmp / "n.png", n["app"], n["text"])
        sfx(tmp / "bz.wav", "buzz", 1.5); sfx(tmp / "dg.wav", "ding", 0.8)
        mix(tmp / "a.wav", [(tmp / "bz.wav", 0, 1.0), (tmp / "dg.wav", 0.15, 0.7)], 2.4)
        still_clip(tmp / "c0.mp4", scenes[1] if len(scenes) > 1 else scenes[0], 2.4, 1.0, 1.0, shake=True,
                   overlays=[(tmp / "n.png", 0, 260, 0.15, 2.4, True)], audio=tmp / "a.wav")
        clips.append(tmp / "c0.mp4")
    (tmp / "l.txt").write_text("".join(f"file '{c}'\n" for c in clips))
    run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(tmp / "l.txt"), "-c", "copy", str(out)])
    if kind == "tease":
        run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(out), "-i", str(tmp / "tease_audio.wav"), "-map", "0:v", "-map", "1:a",
             "-c:v", "copy", "-c:a", "aac", "-ar", "48000", "-ac", "2", "-shortest", str(out) + ".m.mp4"])
        Path(str(out) + ".m.mp4").replace(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input"); ap.add_argument("--kind", required=True, choices=["question", "cold_open", "tease", "buzz"])
    ap.add_argument("--scene-dir", required=True); ap.add_argument("--main", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--model"); ap.add_argument("--voices"); ap.add_argument("--main-seconds", type=float, default=0)
    a = ap.parse_args()
    data = json.loads(Path(a.input).read_text(encoding="utf-8"))
    tmp = Path(tempfile.mkdtemp())
    build_intro(a.kind, data, a.scene_dir, a.model, a.voices, tmp / "intro.mp4")
    main_in = ["-i", a.main] if not a.main_seconds else ["-t", str(a.main_seconds), "-i", a.main]
    run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(tmp / "intro.mp4"), *main_in, "-filter_complex",
         "[0:v]fps=30,setsar=1[v0];[1:v]fps=30,scale=1080:1920,setsar=1[v1];[0:a]aresample=48000[a0];[1:a]aresample=48000[a1];"
         "[v0][a0][v1][a1]concat=n=2:v=1:a=1[v][a]", "-map", "[v]", "-map", "[a]",
         "-c:v", "libx264", "-preset", "medium", "-crf", "23", "-maxrate", "8M", "-bufsize", "16M", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", a.out])
    print("done", a.out)


if __name__ == "__main__":
    main()
