import os, json, statistics, sys, tweepy
OUT = sys.argv[1]
c = tweepy.Client(consumer_key=os.environ['X_API_KEY'], consumer_secret=os.environ['X_API_SECRET'],
                  access_token=os.environ['X_ACCESS_TOKEN'], access_token_secret=os.environ['X_ACCESS_SECRET'])
names = ["majidayo_majide","epichan77","makimakidesun","dexerto","BattleByrd","BenjaminDEKR","Pinakisser","splorg8","FrankyVerse",
         "ReviewsPossum","zackomondijr","lifewithtosyn","itssthyherinme","BowesChay","TheRealClementM","centregoals","Lucayou7",
         "shashankasrao","jarta_revenge","Rothmus","Inspirenaire","0xjmori","KalmPC"]
res = {}
for n in names:
    try:
        u = c.get_user(username=n, user_fields=['public_metrics'], user_auth=True).data
        r = c.get_users_tweets(u.id, max_results=50, exclude=['replies','retweets'],
                               tweet_fields=['public_metrics','created_at','attachments','referenced_tweets','note_tweet'],
                               expansions=['attachments.media_keys'], media_fields=['type'], user_auth=True)
        med = {m.media_key: m.type for m in (r.includes or {}).get('media', [])}
        posts = []
        for t in r.data or []:
            d = t.data
            mt = [med.get(k) for k in d.get('attachments', {}).get('media_keys', [])]
            q = any(x['type'] == 'quoted' for x in d.get('referenced_tweets', []))
            fmt = 'quote' if q else ('video' if 'video' in mt else ('photo' if mt else 'text'))
            posts.append({'ts': d['created_at'], 'imp': d['public_metrics']['impression_count'],
                          'like': d['public_metrics']['like_count'], 'bm': d['public_metrics']['bookmark_count'],
                          'fmt': fmt, 'long': 'note_tweet' in d, 'text': (d.get('note_tweet') or {}).get('text', d['text'])[:200]})
        res[n] = {'followers': u.public_metrics['followers_count'], 'posts': posts}
        print(n, len(posts), flush=True)
    except Exception as e:
        print(n, 'ERR', e, flush=True)
        if '429' in str(e): break
json.dump(res, open(OUT, 'w'), ensure_ascii=False)
