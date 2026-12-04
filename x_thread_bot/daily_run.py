"""
毎日の縦型動画を1本作ってYouTubeショートへ投稿する（自動実行用）
作成日: 20261202

ローテーション（N = これまでの自動投稿の本数）:
  型   : scene（場面画像型）のみ（台本スクロール型は 20261202 に停止。--type script で手動実行は可）
  掴み : HOOKS[N % 4]  … 4種類の掴みを毎日順番に回す
入力（Claude が毎回書く）:
  scene  : queue/YYYYMMDD_<slug>.json        hook / replies / scenes / hook_question / climax_line / climax_scene / notification / video_title
  script : scripts_queue/YYYYMMDD_<slug>.json title / lines / scenes(先頭=背景) / hook_question / climax_line / climax_scene / notification / video_title
手順: 音声モデル準備 → 場面画像 → 本編 → 掴みを先頭に付ける → Upload-Post で投稿（AI生成の表示つき） → videos_log.jsonl に記録
使い方:
  python daily_run.py next                     # 次に作る型と掴みを表示（Claude が台本を書く前に確認）
  python daily_run.py run <json> [--post]      # 生成（--post で投稿）
"""
import argparse, json, os, subprocess, sys, urllib.request
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).parent
CACHE = Path(os.environ.get("VIDEO_CACHE", "/tmp/confess_cache"))
LOG = BASE / "videos_log.jsonl"
HOOKS = ["none", "buzz", "none", "cold_open"]   # 20261203: 前置きなし（本編の山場の一文から即開始）を主軸に、通知・結末型と比較
MODEL_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
CF_ACCOUNT_DEFAULT = "40f393deafb7b6f502ba98f1c2047fcb"   # 秘密情報ではない（認証はプロキシが付与）
UPLOAD_URL = "https://api.upload-post.com/api/upload"
DESC_TAIL = "\n\nA new late-night confession every day.\n#shorts #storytime #confession #relationships"


def posted_count() -> int:
    if not LOG.exists():
        return 0
    return sum(1 for l in LOG.read_text(encoding="utf-8").splitlines()
               if l.strip() and json.loads(l).get("auto") and json.loads(l).get("posted"))


def plan(n: int) -> tuple[str, str]:
    # 20261204: 写実（scene）と2Dアニメ会話劇（anime）を1日ずつ交互（ユーザー判断A案）。
    # scene の掴みは scene 同士で順番に回す。anime は冒頭に「結末→巻き戻し」を必ず入れる（台本側 cold_open）
    if n >= 3 and (n - 3) % 2 == 0:
        return "anime", "cold_open"
    k = n if n < 3 else 3 + (n - 3) // 2
    return "scene", HOOKS[k % 4]


def ensure_models():
    CACHE.mkdir(parents=True, exist_ok=True)
    for name, url in (("kokoro.onnx", "kokoro-v1.0.int8.onnx"), ("voices.bin", "voices-v1.0.bin")):
        f = CACHE / name
        if not f.exists():
            print("download", url); urllib.request.urlretrieve(MODEL_URL + url, f)
    return CACHE / "kokoro.onnx", CACHE / "voices.bin"


def sh(*cmd):
    subprocess.run([str(c) for c in cmd], check=True)


def upload(video: Path, title: str, desc: str, synthetic: bool = True) -> dict:
    cmd = ["curl", "-sS", "-m", "900", "-X", "POST", UPLOAD_URL, "-H", "Authorization: Apikey proxy-injected",
           "-F", f"video=@{video}", "--form-string", "user=default", "--form-string", "platform[]=youtube",
           "--form-string", f"title={title}", "--form-string", f"youtube_description={desc}",
           "--form-string", "privacyStatus=public", "--form-string", f"containsSyntheticMedia={'true' if synthetic else 'false'}",
           "--form-string", "selfDeclaredMadeForKids=false"]
    for t in ("storytime", "confession", "relationships", "shorts"):
        cmd += ["--form-string", f"tags[]={t}"]
    out = subprocess.run(cmd, capture_output=True, text=True)
    try:
        return json.loads(out.stdout)
    except json.JSONDecodeError:
        return {"raw": out.stdout[:500], "stderr": out.stderr[:500]}


def run(path: str, post: bool, kind_override=None, hook_override=None):
    os.environ.setdefault("CLOUDFLARE_ACCOUNT_ID", CF_ACCOUNT_DEFAULT)
    n = posted_count(); kind, hook = plan(n)
    kind, hook = kind_override or kind, hook_override or hook   # テスト用の上書き
    q = Path(path); data = json.loads(q.read_text(encoding="utf-8")); slug = q.stem
    from safe_words import sanitize
    data, replaced, blocked = sanitize(data)
    if blocked:
        sys.exit(f"NGワードのため投稿中止（台本を書き直してください）: {blocked}")
    safe_q = CACHE / "safe" / q.name; safe_q.parent.mkdir(parents=True, exist_ok=True)
    safe_q.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print("NGワード言い換え:", replaced or "なし", "/ 要確認:", data["_safe_words"]["warn"] or "なし")
    q = safe_q                                                                      # 以降は言い換え後の台本で作る
    if kind == "anime":
        return run_anime(q, data, slug, n, post)
    need = ["scenes", "hook_question", "climax_line", "climax_scene", "notification", "video_title"]
    missing = [k for k in need if k not in data]
    if missing:
        sys.exit(f"JSON に不足: {missing}")
    model, voices = ensure_models()
    scene_dir = CACHE / "scenes" / slug
    sh(sys.executable, BASE / "gen_scenes.py", q, "--outdir", scene_dir)
    if kind == "scene":
        subprocess.run([sys.executable, str(BASE / "gen_motion.py"), str(q), "--scene-dir", str(scene_dir)])   # 失敗しても静止画で続行
    main_mp4, final = CACHE / f"{slug}_main.mp4", BASE / "videos" / f"{slug}.mp4"
    final.parent.mkdir(exist_ok=True)
    if kind == "scene":
        sh(sys.executable, BASE / "make_video.py", q, "--out", main_mp4, "--model", model, "--voices", voices, "--scene-dir", scene_dir)
    else:
        sh(sys.executable, BASE / "make_script_video.py", q, "--out", main_mp4, "--model", model, "--voices", voices,
           "--bg", scene_dir / "scene_00.jpg")
    sh(sys.executable, BASE / "hooks.py", q, "--kind", hook, "--scene-dir", scene_dir, "--main", main_mp4,
       "--out", final, "--model", model, "--voices", voices)
    from qc import check
    qc_ok, qc_res = check(str(final)); print("QC:", qc_res)
    if post and not qc_ok:
        sys.exit(f"品質検査NGのため投稿中止: {qc_res}")
    title = data["video_title"][:95]
    desc = data.get("description", data["video_title"]) + DESC_TAIL
    res = upload(final, title, desc) if post else {"dry_run": True}
    yt = (res.get("results") or {}).get("youtube") or {}
    rec = {"ts": datetime.now().strftime("%Y%m%d%H%M%S"), "slug": slug, "type": kind, "hook": hook, "n": n,
           "title": title, "safe_words": data["_safe_words"], "qc": qc_res, "auto": True, "posted": bool(post and yt.get("success")),
           "youtube_url": yt.get("url"), "request_id": res.get("request_id"), "error": None if yt.get("success") or not post else res}
    with LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(json.dumps(rec, ensure_ascii=False, indent=1))
    if rec["posted"]:
        final.unlink(missing_ok=True); main_mp4.unlink(missing_ok=True)   # 容量節約（元データはJSONから再生成できる）


def run_anime(q, data, slug, n, post):
    """2Dアニメ会話劇。YouTube 規約上、写実的でないアニメは合成メディアの表示不要（付けても可）"""
    model, voices = ensure_models()
    final = BASE / "videos" / f"{slug}.mp4"; final.parent.mkdir(exist_ok=True)
    sh(sys.executable, BASE / "make_dialog_anime.py", q, "--out", final, "--model", model, "--voices", voices)
    from qc import check
    qc_ok, qc_res = check(str(final)); print("QC:", qc_res)
    if post and not qc_ok:
        sys.exit(f"品質検査NGのため投稿中止: {qc_res}")
    title = data["video_title"][:95]
    desc = data.get("description", data["video_title"]) + DESC_TAIL
    res = upload(final, title, desc, synthetic=False) if post else {"dry_run": True}
    yt = (res.get("results") or {}).get("youtube") or {}
    rec = {"ts": datetime.now().strftime("%Y%m%d%H%M%S"), "slug": slug, "type": "anime", "hook": "cold_open", "n": n,
           "title": title, "safe_words": data["_safe_words"], "qc": qc_res, "auto": True, "posted": bool(post and yt.get("success")),
           "youtube_url": yt.get("url"), "request_id": res.get("request_id"), "error": None if yt.get("success") or not post else res}
    with LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(json.dumps(rec, ensure_ascii=False, indent=1))
    if rec["posted"]:
        final.unlink(missing_ok=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("next")
    r = sub.add_parser("run"); r.add_argument("input"); r.add_argument("--post", action="store_true")
    r.add_argument("--type", choices=["scene", "script", "anime"]); r.add_argument("--hook", choices=HOOKS)
    a = ap.parse_args()
    if a.cmd == "next":
        n = posted_count(); k, h = plan(n)
        print(json.dumps({"n": n, "type": k, "hook": h, "dir": {"scene": "queue", "anime": "dialog"}.get(k, "scripts_queue")}))
    else:
        run(a.input, a.post, a.type, a.hook)
