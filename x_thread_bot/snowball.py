"""
芋づる式の継続バズモデル探索
作成日: 20261130

1. 種アカウント（継続型・引用の多いアカウント）の直近投稿を読み、引用/返信先の「元投稿」も一緒に取る
2. 元投稿のうち表示10万回以上の作者を候補にし、直近50投稿で継続型か判定（discover.py と同じ基準）
3. 新しく見つかった継続型は次回の種になる（accounts_db.json に蓄積）
使い方: python snowball.py --seeds masvdcss ReviewsPossum --accounts 10 --max-reads 1500
       python snowball.py --accounts 30 --max-reads 3000   # 種は DB の継続型から未使用のものを自動選択
"""
import argparse, json, statistics as st
from datetime import datetime, timedelta, timezone
from discover import DB, OUTDIR, HIT, MAX_FOLLOWERS, Budget, client, fmt_of

MIN_IMP = 100_000


def judge(x, b, uid, user, trigger, today):
    r = x.get_users_tweets(uid, max_results=50, exclude=["replies", "retweets"],
                           tweet_fields=["public_metrics", "created_at", "attachments", "referenced_tweets", "note_tweet"],
                           expansions=["attachments.media_keys"], media_fields=["type"], user_auth=True)
    med = {m.media_key: m.type for m in (r.includes or {}).get("media", [])}
    ps = []
    for t in r.data or []:
        b.posts += 1; d = t.data
        ps.append({"imp": d["public_metrics"]["impression_count"], "ts": d["created_at"], "fmt": fmt_of(d, med),
                   "long": "note_tweet" in d, "text": (d.get("note_tweet") or {}).get("text", d["text"])[:160]})
    if len(ps) < 10: return None
    imps = [p["imp"] for p in ps]
    tss = sorted(datetime.fromisoformat(p["ts"].replace("Z", "+00:00")) for p in ps)
    days = max((tss[-1] - tss[0]).total_seconds() / 86400, 0.5)
    fm = {}
    for p in ps: fm[p["fmt"]] = fm.get(p["fmt"], 0) + 1
    med_imp = int(st.median(imps)); hit = sum(i >= HIT for i in imps) / len(ps)
    return {"username": user.username, "followers": user.public_metrics["followers_count"], "since": str(user.created_at.date()),
            "bio": (user.description or "")[:160], "n": len(ps), "per_day": round(len(ps) / days, 1), "median": med_imp,
            "hit_rate": round(hit, 2), "max": max(imps), "formats": fm, "long_rate": round(sum(p["long"] for p in ps) / len(ps), 2),
            "type": "継続型" if med_imp >= 10_000 and hit >= 0.10 else ("安定型" if med_imp >= 10_000 else "一発型"),
            "trigger_post": trigger, "top_posts": sorted(ps, key=lambda p: -p["imp"])[:3], "checked": today.isoformat()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", nargs="*", help="種アカウントのユーザー名（省略時はDBの継続型から未使用を選ぶ）")
    ap.add_argument("--max-seeds", type=int, default=5)
    ap.add_argument("--accounts", type=int, default=30)
    ap.add_argument("--max-reads", type=int, default=3000)
    ap.add_argument("--lang", default="en", help="元投稿の言語で絞る（空文字で無効）")
    a = ap.parse_args()
    x, b = client(), Budget(a.max_reads)
    db = json.loads(DB.read_text()) if DB.exists() else {}
    today = datetime.now(timezone.utc)

    # 種の決定
    if a.seeds:
        r = x.get_users(usernames=a.seeds, user_fields=["public_metrics"], user_auth=True)
        seeds = [(str(u.id), u.username) for u in r.data or []]; b.users += len(seeds)
    else:
        pool = sorted([(k, v) for k, v in db.items() if v["type"] == "継続型" and not v.get("seeded")
                       and v.get("lang", "en") == "en"], key=lambda kv: -kv[1]["median"])
        seeds = [(k, v["username"]) for k, v in pool[:a.max_seeds]]

    # 1. 種の投稿から元投稿を集める
    found = {}
    for sid, sname in seeds:
        if not b.ok(): break
        r = x.get_users_tweets(sid, max_results=50, exclude=["retweets"],
                               tweet_fields=["public_metrics", "author_id", "attachments", "note_tweet", "referenced_tweets", "lang"],
                               expansions=["referenced_tweets.id", "referenced_tweets.id.author_id", "attachments.media_keys"],
                               media_fields=["type"], user_auth=True)
        b.posts += len(r.data or [])
        med = {m.media_key: m.type for m in (r.includes or {}).get("media", [])}
        for t in (r.includes or {}).get("tweets", []):
            b.posts += 1; d = t.data; aid = d.get("author_id")
            imp = d.get("public_metrics", {}).get("impression_count", 0)
            if a.lang and d.get("lang") not in (a.lang, "zxx", "und", None): continue   # 言語フィルタ（zxx=文字なし動画等）
            if aid and aid != sid and imp >= MIN_IMP and (aid not in found or imp > found[aid]["imp"]):
                found[aid] = {"imp": imp, "query": f"seed:@{sname}", "fmt": fmt_of(d, med), "id": d["id"],
                              "text": (d.get("note_tweet") or {}).get("text", d.get("text", ""))[:240]}
        if sid in db: db[sid]["seeded"] = today.isoformat()

    # 2. 候補の絞り込み
    ids = sorted(found, key=lambda k: -found[k]["imp"])
    users = {}
    for i in range(0, len(ids), 100):
        if not b.ok(): break
        r = x.get_users(ids=ids[i:i + 100], user_fields=["public_metrics", "verified_type", "created_at", "description"], user_auth=True)
        for u in r.data or []:
            b.users += 1; users[str(u.id)] = u
    cands = [k for k in ids if k in users and users[k].public_metrics["followers_count"] <= MAX_FOLLOWERS
             and users[k].verified_type != "business"
             and not (k in db and datetime.fromisoformat(db[k]["checked"]) > today - timedelta(days=28))]

    # 3. 継続判定
    done = []
    for k in cands[:a.accounts]:
        if not b.ok(): break
        v = judge(x, b, k, users[k], found[k], today)
        if v: db[k] = v; done.append(v)
    DB.write_text(json.dumps(db, ensure_ascii=False, indent=1))

    # 4. レポート
    OUTDIR.mkdir(exist_ok=True)
    stamp = today.astimezone(timezone(timedelta(hours=9))).strftime("%Y%m%d")
    L = [f"# 芋づる式探索 {stamp}", "",
         f"- 種: {', '.join('@' + s for _, s in seeds)}",
         f"- 読み取り: 投稿{b.posts}件・ユーザー{b.users}件（推定費用 ${b.cost():.2f}）",
         f"- 10万回以上の元投稿の作者: {len(found)}人 → 個人寄り・未判定{len(cands)}人 → 今回判定{len(done)}人", "",
         "| 判定 | アカウント | フォロワー | 1日投稿 | 中央値 | 10万超え率 | 最大 | 主な形式 | 長文率 | きっかけ |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for v in sorted(done, key=lambda v: -v["median"]):
        top = max(v["formats"], key=v["formats"].get)
        L.append(f"| {v['type']} | @{v['username']} | {v['followers']:,} | {v['per_day']} | {v['median']:,} | {v['hit_rate']:.0%} | {v['max']:,} | {top} | {v['long_rate']:.0%} | {v['trigger_post']['query']} {v['trigger_post']['imp']:,} |")
    L += ["", "## 今回見つかった継続型の中身", ""]
    for v in sorted([v for v in done if v["type"] == "継続型"], key=lambda v: -v["median"]):
        L.append(f"### @{v['username']}（フォロワー{v['followers']:,}・中央値{v['median']:,}・10万超え{v['hit_rate']:.0%}・{v['per_day']}本/日・開設{v['since']}）")
        L.append(f"- bio: {v['bio']}".replace("\n", " "))
        for p in v["top_posts"]:
            L.append(f"- {p['imp']:,} [{p['fmt']}{'・長文' if p['long'] else ''}] {p['text'][:140]}".replace("\n", " "))
        L.append("")
    out = OUTDIR / f"{stamp}_snowball.md"
    with out.open("a", encoding="utf-8") as f: f.write("\n".join(L) + "\n\n")
    print("\n".join(L)); print(f"SAVED {out}")


if __name__ == "__main__":
    main()
