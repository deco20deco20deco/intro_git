"""
毎日の縦型動画パイプライン（話 → 場面画像 → 動画 → 投稿）
作成日: 20261202

前提: 話（hook/replies）と場面（scenes）は queue/YYYYMMDD_<slug>.json に Claude が書く。
  1. Kokoro の音声モデルが無ければ GitHub から取得（約120MB）
  2. gen_scenes.py で場面画像を生成（Cloudflare Workers AI・無料枠）
  3. make_video.py で動画を生成（1本約6分）
  4. --post 指定時のみ Upload-Post で TikTok / YouTube（/ Instagram）へ投稿。未指定はドライラン
  5. videos_log.jsonl に記録
使い方:
  CLOUDFLARE_ACCOUNT_ID=... python daily_video.py queue/xxx.json [--post] [--platforms tiktok youtube]
"""
import argparse, json, os, subprocess, sys, urllib.request
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).parent
CACHE = Path(os.environ.get("VIDEO_CACHE", "/tmp/confess_cache"))
MODEL_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
LOG = BASE / "videos_log.jsonl"
UPLOAD_URL = "https://api.upload-post.com/api/upload"   # 仕様は初回投稿時に公式ドキュメントで再確認する


def ensure_models():
    CACHE.mkdir(parents=True, exist_ok=True)
    for name, url in (("kokoro.onnx", "kokoro-v1.0.int8.onnx"), ("voices.bin", "voices-v1.0.bin")):
        f = CACHE / name
        if not f.exists():
            print("download", url); urllib.request.urlretrieve(MODEL_URL + url, f)
    return CACHE / "kokoro.onnx", CACHE / "voices.bin"


def upload(video: Path, title: str, user: str, platforms: list[str]) -> dict:
    """Upload-Post へ multipart で送る（認証ヘッダーは環境のプロキシが付与）"""
    cmd = ["curl", "-sS", "-X", "POST", UPLOAD_URL, "-H", "Authorization: Apikey dummy",
           "-F", f"video=@{video}", "--form-string", f"title={title}", "--form-string", f"user={user}"]
    for p in platforms:
        cmd += ["--form-string", f"platform[]={p}"]
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    try:
        return json.loads(out.stdout)
    except json.JSONDecodeError:
        return {"raw": out.stdout[:500], "stderr": out.stderr[:500]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("--post", action="store_true")
    ap.add_argument("--platforms", nargs="*", default=["tiktok", "youtube"])
    ap.add_argument("--user", default="confess_at_2am", help="Upload-Post 側のプロフィール名")
    a = ap.parse_args()

    q = Path(a.input); slug = q.stem
    data = json.loads(q.read_text(encoding="utf-8"))
    if not data.get("scenes"):
        sys.exit("scenes がありません（文番号ごとの場面説明を queue に追加してください）")
    model, voices = ensure_models()
    scene_dir = CACHE / "scenes" / slug
    subprocess.run([sys.executable, str(BASE / "gen_scenes.py"), str(q), "--outdir", str(scene_dir)], check=True)
    out = BASE / "videos" / f"{slug}.mp4"; out.parent.mkdir(exist_ok=True)
    subprocess.run([sys.executable, str(BASE / "make_video.py"), str(q), "--out", str(out), "--model", str(model),
                    "--voices", str(voices), "--scene-dir", str(scene_dir)], check=True)
    title = data.get("video_title") or data["hook"].split("\n")[0][:90]
    res = upload(out, title, a.user, a.platforms) if a.post else {"dry_run": True}
    rec = {"ts": datetime.now().strftime("%Y%m%d%H%M%S"), "slug": slug, "video": str(out.relative_to(BASE)),
           "title": title, "platforms": a.platforms, "posted": a.post, "result": res}
    with LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(json.dumps(rec, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
