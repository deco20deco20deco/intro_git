# 規約メモ（YouTube / TikTok）と台本・制作ルール
作成日: 20261204

## 1. 読んだ原文と要点

### YouTube（チャンネル収益化ポリシー：support.google.com/youtube/answer/1311392、20261204取得）
- 収益化の前提：「オリジナルで本物（authentic）」であること。
  原文: "Not be mass-produced, generic, repetitive, or manipulative. It should be made for the enjoyment or education of viewers, rather than for the sole purpose of getting views."
- **Generic or Repetitive（収益化不可の例）**
  - "Videos where characters are put in the same situation over and over again with the same outcome (i.e., using a highly similar storyline template across multiple videos)"
  - "Image slideshows, templated storylines, or scrolling text with minimal or no narrative, commentary, or educational value"
  - "AI-generated content made with generic or unoriginal templates giving the impression of mass production without adding the creator's original, authentic insights or perspective"
- **収益化してよい例**
  - "Same intro and outro for your videos, but the bulk of your content is different"
  - "a series following a set of characters across episodes ... in which each video has a distinct storyline, focus, or concept"
  - "using AI to visualize a unique character and narrative you invented"
- **Unsatisfying or Off-putting（収益化不可）**
  - "relies heavily on emotionally manipulative formulas, mimics existing formats or stories to a degree that the videos feel interchangeable, or appears designed to shock or surprise viewers for the sole purpose of getting views"
  - "Content that repeatedly uses disturbing themes (such as violence or loss) without building a cohesive narrative"
  - "Content that uses deceptive or misleading imagery or narratives, such as realistic visuals tricking viewers into believing a fake celebrity death or natural disaster has occurred"
- **Reused content**：他人の素材を大きな改変・付加価値なしで使うのは不可。

### YouTube（改変・合成コンテンツの開示：support.google.com/youtube/answer/14328491、20261204取得）
- 開示が必要："content that is generated or meaningfully altered with AI when it appears realistic"
- 開示が不要："non-realistic content that's made with AI"（例：完全なアニメーション内の表現）、台本作成・字幕作成などの制作補助

### TikTok（AI生成コンテンツ：support.tiktok.com の該当ページは画面描画型で本文を取得できず。公式ニュースと外部記事の引用で確認）
- 写実的な画像・音声・映像を含むAI生成コンテンツはラベル必須。写実的でないものは推奨（任意）
- TikTok が自動でラベルを付けることがあり、付いたラベルは外せない
- Creator Rewards（外部記事経由・未検証）：1分超えのオリジナル動画が対象。デュエット・ステッチ・写真投稿・最小限の改変の再投稿は対象外

## 2. 当チャンネルの対応ルール

| 規約上のリスク | 対応 |
|---|---|
| 同じ状況・同じオチの繰り返し | `twist_type` を毎回変える（下の6種を順番に回す）。「疑ったら実はサプライズだった」は連続で使わない |
| テンプレの量産に見える | 話・登場人物・舞台・小道具・オチを毎回変える。同じなのは冒頭の型と締めの署名だけ（＝規約上OKの "Same intro and outro"） |
| ショックだけを狙う | 冒頭の衝撃は、必ず本編の筋とつながる一文にする（結末の先出しなど）。筋のない衝撃映像は使わない |
| 不穏なテーマの繰り返し | 暴力・死・喪失をオチにしない。NGワードチェック（safe_words.py）で機械的に止める |
| 実在の出来事と誤認させる | 実在の人物・企業・事件・災害を扱わない。写実的な映像にはAIの開示を付ける |
| 他人の素材の流用 | 台本・画像・キャラ・効果音はすべて自作（または生成）。他人の動画・音源・キャラの絵柄はまねない |
| 1分以下は収益化対象外（TikTok） | 品質検査（qc.py）で 61秒未満は投稿しない |
| AIの開示 | 写実的な映像型（scene）は YouTube で開示あり。2Dアニメ型（anime）は写実的でないので開示なし（規約上不要）。TikTok では写実型は必ずラベル |
| 「Fiction」表記 | 画面には出さない（ユーザー判断）。ただし実在の出来事として語らない（実名・実在の場所・日付を使わない） |

### twist_type（6種を順番に）
1. 誤解だった（相手は善意だった）
2. 自分が悪かった
3. 全員グルだった（サプライズ・計画）
4. 意外な第三者が真相を握っていた
5. コメディのオチ（深刻に見えて実はくだらない）
6. 本当にクロだったが、主人公の対応が意外

## 3. 冒頭1〜2秒の型（毎回いずれか）
- 結末の一言を先に見せる（白フラッシュ＋寄り＋割れる音）→ 巻き戻し音 → 本編
- 前置きなしで最も劇的な一文（0.3秒以内に効果音）
- 通知が光る（バイブ音）
