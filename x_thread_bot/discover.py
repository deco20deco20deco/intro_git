"""
継続バズモデル探索（週1回）
作成日: 20261129

1. 英語の汎用キーワードで直近7日を検索（relevancy順）し、表示回数の大きい投稿を拾う
2. その投稿者の直近50投稿（返信・RT除く）を取り、「普段の伸び（中央値）」と「10万回超え率」で継続型か一発型かを判定
3. discovery/YYYYMMDD.md にレポート、accounts_db.json に判定結果を蓄積（4週以内に判定済みのアカウントは再取得しない）

費用ガード（X API 従量課金・推定）:
  投稿の読み取り $0.005/件、ユーザー読み取り $0.010/件（推定）
  1回の実行で MAX_READS 件を超えたら打ち切る
使い方: python discover.py [--max-reads 3500] [--queries 20] [--accounts 30]
"""
import argparse, json, os, statistics as st
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tweepy

BASE = Path(__file__).parent
DB = BASE / "accounts_db.json"
OUTDIR = BASE / "discovery"

QUERIES = [
    "my husband", "my wife", "my boyfriend", "my girlfriend", "my mom", "my dad",
    "my coworker", "my boss", "my landlord", "first date", "wedding", "my kids",
    "amazon find", "life hack", "unpopular opinion", "nobody talks about", "story time",
    "red flag", "customer", "my neighbor", "teacher", "roommate", "airport", "restaurant",
    "my sister", "my ex", "my in-laws", "my son", "my daughter", "flight", "hotel", "job interview",
    "grocery", "gym", "plot twist", "just found out", "can't believe", "hot take", "doctor", "my brother",
]
HIT = 100_000
CANDIDATE_MIN_IMP = 100_000
MAX_FOLLOWERS = 300_000   # 企業・大手メディアを除くための目安


class Budget:
    def __init__(self, cap): self.cap, self.posts, self.users = cap, 0, 0
    def ok(self): return self.posts + self.users < self.cap
    def cost(self): return self.posts * 0.005 + self.users * 0.010


def client():
    return tweepy.Client(consumer_key=os.environ["X_API_KEY"], consumer_secret=os.environ["X_API_SECRET"],
                         access_token=os.environ["X_ACCESS_TOKEN"], access_token_secret=os.environ["X_ACCESS_SECRET"])


def fmt_of(d, med):
    mt = [med.get(k) for k in d.get("attachments", {}).get("media_keys", [])]
    if any(x["type"] == "quoted" for x in d.get("referenced_tweets", [])): return "quote"
    if "video" in mt or "animated_gif" in mt: return "video"
    return "photo" if mt else "text"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-reads", type=int, default=3500)
    ap.add_argument("--queries", type=int, default=20)
    ap.add_argument("--accounts", type=int, default=30)
    ap.add_argument("--skip", type=int, default=0, help="キーワードリストの開始位置を追加でずらす")
    a = ap.parse_args()
    x, b = client(), Budget(a.max_reads)
    db = json.loads(DB.read_text()) if DB.exists() else {}
    today = datetime.now(timezone.utc)
    week = (today.isocalendar().week * a.queries + a.skip) % len(QUERIES)
    qs = (QUERIES[week:] + QUERIES[:week])[:a.queries]   # 週ごとにキーワードをずらす

    # 1. 検索
    hits, raw = {}, []
    for q in qs:
        if not b.ok(): break
        r = x.search_recent_tweets(f'"{q}" lang:en -is:retweet -is:reply', max_results=100, sort_order="relevancy",
                                   tweet_fields=["public_metrics", "created_at", "attachments", "referenced_tweets", "author_id", "note_tweet"],
                                   expansions=["attachments.media_keys"], media_fields=["type"], user_auth=True)
        med = {m.media_key: m.type for m in (r.includes or {}).get("media", [])}
        for t in r.data or []:
            b.posts += 1
            d = t.data; imp = d["public_metrics"]["impression_count"]
            raw.append({"query": q, "id": d["id"], "author_id": d["author_id"], "imp": imp, "like": d["public_metrics"]["like_count"],
                        "bm": d["public_metrics"]["bookmark_count"], "reply": d["public_metrics"]["reply_count"],
                        "fmt": fmt_of(d, med), "long": "note_tweet" in d,
                        "text": (d.get("note_tweet") or {}).get("text", d["text"])[:280]})
            if imp >= CANDIDATE_MIN_IMP:
                txt = (d.get("note_tweet") or {}).get("text", d["text"])
                cur = hits.get(d["author_id"])
                if not cur or imp > cur["imp"]:
                    hits[d["author_id"]] = {"imp": imp, "query": q, "fmt": fmt_of(d, med), "id": d["id"], "text": txt[:240]}

    # 2. 投稿者の絞り込み
    ids = sorted(hits, key=lambda k: -hits[k]["imp"])
    users = {}
    for i in range(0, len(ids), 100):
        if not b.ok(): break
        r = x.get_users(ids=ids[i:i + 100], user_fields=["public_metrics", "verified_type", "created_at", "description"], user_auth=True)
        for u in r.data or []:
            b.users += 1; users[str(u.id)] = u
    cands = [k for k in ids if k in users and users[k].public_metrics["followers_count"] <= MAX_FOLLOWERS
             and users[k].verified_type != "business"]
    fresh = [k for k in cands if not (k in db and datetime.fromisoformat(db[k]["checked"]) > today - timedelta(days=28))]

    # 3. 継続判定
    for k in fresh[:a.accounts]:
        if not b.ok(): break
        r = x.get_users_tweets(k, max_results=50, exclude=["replies", "retweets"],
                               tweet_fields=["public_metrics", "created_at", "attachments", "referenced_tweets", "note_tweet"],
                               expansions=["attachments.media_keys"], media_fields=["type"], user_auth=True)
        med = {m.media_key: m.type for m in (r.includes or {}).get("media", [])}
        ps = []
        for t in r.data or []:
            b.posts += 1; d = t.data
            ps.append({"imp": d["public_metrics"]["impression_count"], "ts": d["created_at"], "fmt": fmt_of(d, med),
                       "long": "note_tweet" in d, "text": (d.get("note_tweet") or {}).get("text", d["text"])[:160]})
        if len(ps) < 10: continue
        imps = [p["imp"] for p in ps]
        tss = sorted(datetime.fromisoformat(p["ts"].replace("Z", "+00:00")) for p in ps)
        days = max((tss[-1] - tss[0]).total_seconds() / 86400, 0.5)
        fm = {}
        for p in ps: fm[p["fmt"]] = fm.get(p["fmt"], 0) + 1
        u = users[k]; med_imp = int(st.median(imps)); hit = sum(i >= HIT for i in imps) / len(ps)
        db[k] = {"username": u.username, "followers": u.public_metrics["followers_count"], "since": str(u.created_at.date()),
                 "bio": (u.description or "")[:160], "n": len(ps), "per_day": round(len(ps) / days, 1), "median": med_imp,
                 "hit_rate": round(hit, 2), "max": max(imps), "formats": fm, "long_rate": round(sum(p["long"] for p in ps) / len(ps), 2),
                 "type": "継続型" if med_imp >= 10_000 and hit >= 0.10 else ("安定型" if med_imp >= 10_000 else "一発型"),
                 "trigger_post": hits[k], "top_posts": sorted(ps, key=lambda p: -p["imp"])[:3],
                 "checked": today.isoformat()}
    DB.write_text(json.dumps(db, ensure_ascii=False, indent=1))

    # 4. レポート
    OUTDIR.mkdir(exist_ok=True)
    stamp = today.astimezone(timezone(timedelta(hours=9))).strftime("%Y%m%d")
    done = [db[k] for k in fresh[:a.accounts] if k in db and db[k]["checked"] == today.isoformat()]
    allc = sorted([v for v in db.values() if v["type"] == "継続型"], key=lambda v: -v["median"])
    L = [f"# 継続バズモデル探索 {stamp}", "",
         f"- 検索キーワード: {', '.join(qs)}",
         f"- 読み取り: 投稿{b.posts}件・ユーザー{b.users}件（推定費用 ${b.cost():.2f}）",
         f"- 30万回以上の投稿を出した投稿者: {len(hits)}人 → 個人寄り{len(cands)}人 → 今回判定{len(done)}人", "",
         "## 今回判定したアカウント", "",
         "| 判定 | アカウント | フォロワー | 1日投稿 | 中央値 | 10万超え率 | 最大 | 主な形式 | 長文率 | 拾ったきっかけ |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for v in sorted(done, key=lambda v: -v["median"]):
        top = max(v["formats"], key=v["formats"].get)
        L.append(f"| {v['type']} | @{v['username']} | {v['followers']:,} | {v['per_day']} | {v['median']:,} | {v['hit_rate']:.0%} | {v['max']:,} | {top} | {v['long_rate']:.0%} | \"{v['trigger_post']['query']}\" {v['trigger_post']['imp']:,} |")
    (OUTDIR / f"{stamp}_search.json").write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    L += ["", "## 今週伸びている投稿（検索結果の表示回数上位15）", "", "| 表示 | いいね | 形式 | キーワード | 冒頭 |", "|---|---|---|---|---|"]
    for r in sorted(raw, key=lambda r: -r["imp"])[:15]:
        L.append(f"| {r['imp']:,} | {r['like']:,} | {r['fmt']}{'・長文' if r['long'] else ''} | {r['query']} | {r['text'][:90]} |".replace("\n", " "))
    L += ["", "## 継続型の累計（これまでの全判定）", ""]
    for v in allc:
        L.append(f"### @{v['username']}（フォロワー{v['followers']:,}・中央値{v['median']:,}・10万超え{v['hit_rate']:.0%}・{v['per_day']}本/日）")
        L.append(f"- bio: {v['bio']}")
        for p in v["top_posts"]:
            L.append(f"- {p['imp']:,} [{p['fmt']}{'・長文' if p['long'] else ''}] {p['text'][:140]}".replace("\n", " "))
        L.append("")
    out = OUTDIR / f"{stamp}.md"
    out.write_text("\n".join(L), encoding="utf-8")
    print("\n".join(L)); print(f"\nSAVED {out}")


if __name__ == "__main__":
    main()
