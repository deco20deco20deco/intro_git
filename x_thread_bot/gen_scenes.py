"""
動画の場面画像を生成（Cloudflare Workers AI / flux-1-schnell・無料枠）
作成日: 20261201
queue/*.json の "scenes": [{"at": 文番号, "prompt": 場面の説明}] から1枚ずつ作る。
使い方: CLOUDFLARE_ACCOUNT_ID=... python gen_scenes.py queue/xxx.json --outdir scenes/xxx
"""
import argparse, base64, json, os, sys, time
from pathlib import Path
import urllib.request

MODEL = "@cf/black-forest-labs/flux-1-schnell"
STYLE = ("cinematic film still, vertical composition with the subject centered, moody low-key lighting, "
         "shallow depth of field, 35mm film grain, muted colors, realistic, no text, no watermark")


def gen(account: str, prompt: str) -> bytes:
    req = urllib.request.Request(
        f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/{MODEL}",
        data=json.dumps({"prompt": f"{prompt}, {STYLE}", "steps": 8}).encode(),
        headers={"Authorization": "Bearer dummy", "Content-Type": "application/json"})  # 実際の認証はプロキシが付与
    with urllib.request.urlopen(req, timeout=120) as r:
        d = json.load(r)
    if not d.get("success"):
        raise RuntimeError(d.get("errors"))
    return base64.b64decode(d["result"]["image"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input"); ap.add_argument("--outdir", required=True)
    a = ap.parse_args()
    account = os.environ.get("CLOUDFLARE_ACCOUNT_ID") or sys.exit("CLOUDFLARE_ACCOUNT_ID が未設定")
    data = json.loads(Path(a.input).read_text(encoding="utf-8"))
    out = Path(a.outdir); out.mkdir(parents=True, exist_ok=True)
    for i, s in enumerate(data["scenes"]):
        f = out / f"scene_{i:02d}.jpg"
        if f.exists():
            continue
        for attempt in range(3):
            try:
                f.write_bytes(gen(account, s["prompt"])); print("ok", f); break
            except Exception as e:
                print("retry", i, e); time.sleep(3)


if __name__ == "__main__":
    main()
