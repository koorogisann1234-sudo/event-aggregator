# SEO と計測（Search Console・Google アナリティクス）

2026-12-03 作成。2026-12-04 に Search Console と GA4 の登録・公開まで完了。

学んだ運用のコツと、次にやることの優先順位は [notebook-site-ops.md](notebook-site-ops.md)（Gemini Notebook で動画・記事から学んだまとめ）にある。

## サイト側でできていること
- **検索の入口になるページ**：トップのほかに、ジャンル別（`genre/sports/` など）、エリア別（`area/saitama/` など）、エリア × ジャンル（`area/saitama/sports/` など）、月別（`month/2027-01/` など）のページを、ビルドのたびに自動で作る
  - 各ページに専用のタイトル・説明文・見出し・紹介文・パンくず・正規 URL（canonical）
  - 5件未満のページと「その他」のページは作らない（中身の薄いページは検索で不利なため）
  - 各ページに、そのページのイベントから作った固有の文（多い種類、内訳、今度の週末・無料・開催中の件数、次に始まる日）と件数のラベルを出す（地域名だけを差し替えたページに見えないように）
  - 終わった月のページは直近3か月分を残す（「終了しました」と今月以降へのリンク、noindex、サイトマップに入れない）。古いリンクから来た人が 404 にならないように
  - すべてのページの下に「ジャンル・エリア・月から探す」のリンクを置き、ページ同士をつなぐ
- **構造化データ**（schema.org）：ページのイベント一覧（ItemList / Event）とパンくず（BreadcrumbList）
- **サイトマップ**：`sitemap.xml` をビルドのたびに作る（全ページ、更新日付き）
- **SNS 共有カード**（OGP）：ページごとのタイトルと説明
- **計測の準備**：`config/site.yaml` にコードを書けば、Search Console の確認タグと GA4 がページに入る。GA4 には、イベントのリンクが押されたこと（`select_event`：イベント名・ジャンル・エリア・一覧かおすすめか）も送る

## あなたにお願いすること

### 1. Google Search Console の登録（15分ほど）
1. https://search.google.com/search-console を開き、Google アカウントでログイン
2. 「プロパティを追加」→ **URL プレフィックス** を選び、次を入力
   `https://koorogisann1234-sudo.github.io/event-aggregator/`
3. 確認方法で **HTML タグ** を選ぶ。`<meta name="google-site-verification" content="……" />` が表示される
4. `content="……"` の **中身の文字列だけ** を `config/site.yaml` の `google_site_verification` に貼る（または、Claude に文字列を伝える）
5. サイトを更新（push して update を動かす）したあと、Search Console で「確認」を押す
6. 確認できたら、左の「サイトマップ」で `sitemap.xml` と入力して送信

### 2. Google アナリティクス 4 の登録（10分ほど）
1. https://analytics.google.com を開き、「測定を開始」→ アカウント名・プロパティ名（例：首都圏イベントまとめ）を入力
2. タイムゾーンは日本、通貨は円
3. 「データストリーム」で **ウェブ** を選び、URL に `koorogisann1234-sudo.github.io/event-aggregator` を入力
4. 表示される **測定 ID**（`G-` で始まる文字列）を `config/site.yaml` の `ga4_measurement_id` に貼る（または、Claude に伝える）
5. Search Console の「設定」→「関連付け」から、GA4 とつなげておくと、検索語とページの動きを一緒に見られる

※ GA4 の ID を入れると、フッターに「Google アナリティクスを使っています」という説明が自動で出る

## 公開後に繰り返すこと（月に1回くらい）
1. Search Console の「検索パフォーマンス」で、**表示回数は多いのにクリック率が低いページ** を探し、そのページのタイトルと説明文を直す（`sitegen/__main__.py` の `_pages()`）
2. 「ページ」で、インデックスされていないページと理由を見る
3. GA4 の「イベント」→ `select_event` で、よく押されるジャンル・エリアを見る。人気のあるエリア × ジャンルのページを足す、「今週末のおすすめ」を人気順にする、の材料にする
4. PageSpeed Insights（https://pagespeed.web.dev/）でスマホの表示速度を測る。トップページは HTML が 600KB 前後と重めなので、悪ければ最初に出す件数を減らす

## まだやっていないこと（必要になったら）
- 独自ドメイン（年1,000〜2,000円）：覚えやすく、robots.txt も置ける。github.io のままだと robots.txt は置けない（サイトマップは Search Console から直接送れるので、今は困らない）
- イベント1件ずつの詳しいページ：中身がほかのサイトの紹介とほぼ同じになり、「独自の内容が薄いページ」と見なされるおそれがあるので作らない
