"""
一言系の短尺動画（8秒前後・ループ前提）
作成日: 20261202

型:
  walk : 夜道の映像（AI画像＋前進するようなゆっくりズーム＋手ブレ）に、白い一文を中央に
  sign : 絵文字を敷き詰めた白背景に、黒い大きな一文（「This is your sign to …」系）
使い方:
  python make_sign_video.py --kind walk --text "..." --bg night.jpg --out out.mp4
  python make_sign_video.py --kind sign --text "..." --emoji 👀 --out out.mp4
"""
import argparse, subprocess, tempfile
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H, FPS = 1080, 1920, 30
SANS_B = "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"
EMOJI = "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf"
run = lambda c: subprocess.run(c, check=True)


def wrap(d, text, f, maxw):
    lines, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if d.textlength(t, font=f) > maxw and cur:
            lines.append(cur); cur = w
        else:
            cur = t
    return lines + [cur]


def text_layer(text, size, color, shadow, maxw, y_center):
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    f = ImageFont.truetype(SANS_B, size); lines = wrap(d, text, f, maxw); lh = int(size * 1.18)
    y0 = y_center - lh * len(lines) // 2
    if shadow:
        sh = Image.new("RGBA", (W, H), (0, 0, 0, 0)); sd = ImageDraw.Draw(sh)
        for i, ln in enumerate(lines):
            sd.text((W / 2, y0 + i * lh + lh / 2 + 3), ln, font=f, fill=(0, 0, 0, 200), anchor="mm")
        im = Image.alpha_composite(im, sh.filter(ImageFilter.GaussianBlur(6))); d = ImageDraw.Draw(im)
    for i, ln in enumerate(lines):
        d.text((W / 2, y0 + i * lh + lh / 2), ln, font=f, fill=color, anchor="mm")
    return im


def emoji_bg(ch):
    """Noto Color Emoji は 109px 固定で描いてから拡大する"""
    f = ImageFont.truetype(EMOJI, 109)
    tile = Image.new("RGBA", (136, 128), (0, 0, 0, 0))
    ImageDraw.Draw(tile).text((0, 0), ch, font=f, embedded_color=True)
    tile = tile.resize((200, 188), Image.LANCZOS)
    bg = Image.new("RGB", (W, H), (255, 255, 255))
    for r, y in enumerate(range(-40, H, 250)):
        for x in range(-60 + (r % 2) * 110, W, 220):
            bg.paste(tile, (x, y), tile)
    veil = Image.new("RGBA", (W, H), (255, 255, 255, 120))     # 文字が読めるよう薄く白をかける
    return Image.alpha_composite(bg.convert("RGBA"), veil).convert("RGB")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kind", choices=["walk", "sign"], required=True); ap.add_argument("--text", required=True)
    ap.add_argument("--bg"); ap.add_argument("--emoji", default="👀"); ap.add_argument("--dur", type=float, default=8.0)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    tmp = Path(tempfile.mkdtemp()); n = int(a.dur * FPS)
    if a.kind == "walk":
        bg = Image.open(a.bg).convert("RGB")
        s = max(W / bg.width, H / bg.height); bg = bg.resize((int(bg.width * s) * 2, int(bg.height * s) * 2), Image.LANCZOS)
        bg.save(tmp / "bg.png")
        text_layer(a.text, 74, (240, 240, 240), True, W - 260, int(H * 0.47)).save(tmp / "t.png")
        vf = (f"[0:v]zoompan=z='1.0+0.10*on/{n}':x='iw/2-(iw/zoom/2)+6*sin(on/5)':y='ih/2-(ih/zoom/2)+9*sin(on/3.3)':"
              f"d={n}:s={W}x{H}:fps={FPS},eq=brightness=-0.16:saturation=0.75:contrast=1.05,noise=alls=6:allf=t[b];[b][1:v]overlay=0:0,format=yuv420p[v]")
    else:
        emoji_bg(a.emoji).save(tmp / "bg.png")
        text_layer(a.text, 132, (15, 15, 15), False, W - 220, int(H * 0.47)).save(tmp / "t.png")
        vf = f"[0:v]scale={W}:{H},zoompan=z='1.0+0.03*sin(on/12)':d={n}:s={W}x{H}:fps={FPS}[b];[b][1:v]overlay=0:0,format=yuv420p[v]"
    run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-i", str(tmp / "bg.png"), "-loop", "1", "-i", str(tmp / "t.png"),
         "-f", "lavfi", "-i", f"anoisesrc=color=brown:amplitude=0.03:d={a.dur}:r=48000",
         "-filter_complex", vf, "-map", "[v]", "-map", "2:a", "-t", str(a.dur),
         "-c:v", "libx264", "-preset", "medium", "-crf", "22", "-c:a", "aac", "-ac", "2", "-movflags", "+faststart", a.out])
    print("done", a.out)


if __name__ == "__main__":
    main()
