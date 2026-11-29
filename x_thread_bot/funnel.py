"""
スレッド到達率（1本目→2→3→4→5本目のどこまで読まれたか）
作成日: 20261129
使い方: python funnel.py            # posts_log.jsonl の最新の実投稿を集計
       python funnel.py --all      # 実投稿すべて
注意: 無料APIは読み取り回数の上限が小さいため、1スレッドにつき24h後・72h後の2回程度に抑える
"""
import argparse, json, os
from pathlib import Path
import tweepy

LOG = Path(__file__).parent / "posts_log.jsonl"

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--all", action="store_true"); a = ap.parse_args()
    posts = [json.loads(l) for l in LOG.read_text(encoding="utf-8").splitlines() if l.strip()]
    posts = [p for p in posts if p.get("posted") and p.get("tweet_ids")]
    if not a.all: posts = posts[-1:]
    x = tweepy.Client(consumer_key=os.environ["X_API_KEY"], consumer_secret=os.environ["X_API_SECRET"],
                      access_token=os.environ["X_ACCESS_TOKEN"], access_token_secret=os.environ["X_ACCESS_SECRET"])
    for p in posts:
        ids = p["tweet_ids"]
        r = x.get_tweets(ids=ids, tweet_fields=["public_metrics"], user_auth=True)
        m = {str(t.id): t.public_metrics for t in r.data or []}
        base = m.get(ids[0], {}).get("impression_count", 0)
        print(f"\n[{p['ts']}] {p['theme']} | 枠:{p.get('slot') or '-'} | 形式:{p.get('format', 'classic')}")
        print(f"{'本目':>4} {'表示回数':>8} {'1本目比':>8} {'いいね':>6}")
        for i, tid in enumerate(ids, 1):
            imp = m.get(tid, {}).get("impression_count", 0)
            rate = f"{imp / base:.0%}" if base else "-"
            print(f"{i:>4} {imp:>8,} {rate:>8} {m.get(tid, {}).get('like_count', 0):>6}")

if __name__ == "__main__":
    main()
