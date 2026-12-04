# 無料での公開・運用・SEO 改善（Gemini Notebook で学んだことの引き継ぎ）

2026-12-04 作成。YouTube 動画と Web 記事を Gemini Notebook（旧 NotebookLM）に読ませ、このサイト向けに質問して得た答えを、Claude が作業で使えるようにまとめたもの。
**Claude へ：SEO・計測・ホスティングの作業をするときは、まずこの文書と [seo.md](seo.md) を読む。** Gemini Notebook の回答はまちがいを含むことがあるので、仕様（Google の構造化データの要件など）は公式ドキュメントで確かめてから実装する。

## ノートブック
- 名前：「首都圏イベントまとめ：無料公開・運用・SEO改善」
- URL：https://notebook.google.com/notebook/03538324-1247-4dd4-9b33-d91023c8f46b
- ソース 18 件（下の一覧）。うち1件は、このサイトの現状を書いたメモ（2026-12-04 時点）
- 追加で質問するとき：notebooklm の MCP は使えない（Gemini Notebook に改名され、新しいアドレスに対応していない）。**Claude in Chrome** で上の URL を開く（ユーザーの Google アカウントでサインイン済み）。質問欄は `クエリボックス` という名前の textbox。回答は生成に1〜2分かかり、終わったら `.chat-panel` の innerText を JavaScript で読む（引用番号だけの行を除く）

## ソース
| 種類 | 題材 | URL |
|---|---|---|
| 記事 | GitHub Pages と Cloudflare Pages の比較（無料枠・上限・用途） | https://smartscope.blog/blog/github-pages-cloudflare-free-hosting/ |
| 公式 | Google SEO スターターガイド | https://developers.google.com/search/docs/fundamentals/seo-starter-guide?hl=ja |
| 公式 | Search Console の使い方（初心者向け） | https://developers.google.com/search/docs/beginner/search-console?hl=ja |
| 公式 | イベント（Event）の構造化データ | https://developers.google.com/search/docs/data-types/event?hl=ja |
| 記事 | Search Console 完全ガイド（LUFT） | https://www.luft.co.jp/media/google-search-console-2/ |
| 記事 | Search Console で初心者が見る3項目（エックスサーバー） | https://www.xserver.ne.jp/blog/how-to-use-searchconsole/ |
| 記事 | GA4 の基本的な使い方（CREX） | https://crexgroup.com/ja/marketing/tools-data/ga4-beginners-guide/ |
| 記事 | プログラマティック SEO の進め方 | https://eastondev.com/blog/ja/posts/media/20260326-programmatic-seo-guide-2025/ |
| 記事 | プログラマティック SEO の品質ゲート | https://gautamkhorana.com/ja/blog/programmatic-seo-quality-gates-2026/ |
| 動画 | 完全初心者向け Cloudflare Workers & Pages | https://www.youtube.com/watch?v=4sNx1HLRqho |
| 動画 | GitHub Pages で無料公開 | https://www.youtube.com/watch?v=oX1xw0sWmB4 |
| 動画 | Search Console の画面解説・見るべき3指標 | https://www.youtube.com/watch?v=KVHDWB0LU1w |
| 動画 | Search Console 実践編（比較機能） | https://www.youtube.com/watch?v=hdzqIaaLgg0 |
| 動画 | GA4 初期設定「まずやるべき3つ」 | https://www.youtube.com/watch?v=CU0fV3ffR_I |
| 動画 | Web サイト改善講座（GA4・Clarity・Search Console） | https://www.youtube.com/watch?v=QNKiSM_VuMg |
| 動画 | Google 公式 SEO スターターガイド解説 | https://www.youtube.com/watch?v=yjvqux258m0 |
| 動画 | テクニカル SEO（内部対策）2026 | https://www.youtube.com/watch?v=r83MlhIhor0 |

## 質問1の答え：6つの柱（要約）

### 1. 無料ホスティング
- **GitHub Pages**：サイト1GBまで、帯域は月100GB（ソフト上限）。github.io のサブパスでは robots.txt を置けない
- **Cloudflare Pages**：帯域・静的リクエストは無制限。無料プランはビルド月500回、1ファイル25MiBまで。Workers で動的処理も足せる
- **収益化するなら**：GitHub Pages は商用・広告・アフィリエイトが主目的のサイト向けではない。ASP の審査や本格的な収益化の前に、**独自ドメイン＋Cloudflare Pages** に移る
- **移行の手順**：ドメインを取る → Cloudflare Pages に GitHub リポジトリをつなぐ（またはActions から公開）→ 同じ成果物を置いて、canonical・画像パス・旧 URL からの転送（301）を確かめる → Search Console と GA4 に新しい住所を登録し直す

### 2. Search Console
- **最初の1か月**：検索パフォーマンスで「クリック数・表示回数・平均 CTR・平均掲載順位」の4つを全部オンにして見る。サイトマップを送り、トップと主要な一覧ページを「URL 検査」してインデックス登録をリクエストする
- **毎月見るもの**：表示回数・クリック数・平均順位・インデックス数の推移
- **改善するページの見つけ方**
  - **平均順位11〜30位で表示回数が多いページ** → 内容を足し、内部リンクを集めて1ページ目へ（最優先）
  - **1〜5位なのに CTR が低いページ**（目安：1〜3位で10%未満、5位前後で3〜5%未満）→ タイトルと説明文を直す
- **サイトマップが「取得できませんでした」**：送信直後はよくある。URL の打ち間違いと、sitemap.xml が正しく出ていることを確かめ、問題なければ数日〜数週間待つ。必要なら再送信

### 3. GA4
- **初期設定の3つ**：①データ保持期間を2か月→**14か月**に ②自分のアクセス（内部トラフィック）を除外 ③Google シグナルを有効に（プライバシーポリシーへの明記が必要）
- **見るレポート**：「トラフィック獲得」（Organic Search の流入）、「ページとスクリーン」（各入口ページの表示回数・平均エンゲージメント時間）、「リアルタイム」（更新直後の動作確認）
- **見る指標**：アクティブユーザー、セッション、エンゲージメント率、表示回数、イベント数
- **キーイベント**：公式ページへのクリック `select_event` をキーイベント（コンバージョン）にする

### 4. 検索の入口ページの自動生成（プログラマティック SEO）
- 地域名やジャンル名を差し替えただけの大量ページは、Google のスパムポリシー（**スケールされたコンテンツの乱用・ドアウェイページ・薄いコンテンツ**）に当たる
- 件数の少ないページを作らない（このサイトの「5件未満は作らない」は有効）。各ページに固有のタイトル・説明文・見出し・パンくず・canonical を出す
- **終了イベント**：放置するとサイト全体の質が下がる。構造化データの `eventStatus` を中止（EventCancelled）・延期（EventRescheduled）に更新する。ページを消すときは、親のエリア・ジャンルページや最新の月ページへ 301 で転送する（GitHub Pages では 301 が使えないので、移行後に）

### 5. 構造化データとテクニカル SEO
- **Event**：JSON-LD。必須は `name`・`startDate`・`location`（Place の `name` と `address`）。推奨は `description`・`endDate`・`image`・`offers`（price・priceCurrency・availability・url）・`organizer`
- **タイトル**：主なキーワードを前の30文字以内に入れ、ページ固有にする（例「東京のグルメイベント一覧｜首都圏イベントまとめ」）。**説明文**は検索結果に出るので具体的に
- **内部リンク**：トップ → エリア・ジャンル → 組み合わせ、の階層。リンクの文字は「こちら」ではなく「渋谷区のスポーツイベント」のように中身を書く。どこからもリンクされないページを作らない
- **スマホと表示速度（最優先）**：PageSpeed Insights で Core Web Vitals（LCP 表示速度・INP 操作の反応・CLS レイアウトのずれ）を測って直す。文字は11px以上、タップ部品の間隔を広く、画像を圧縮

### 6. 月1回の改善サイクル
1. **見る**：Search Console の過去28日を前の期間と比較（11〜30位の候補、1〜5位で低 CTR の候補、インデックスのエラー）。GA4 で自然検索のセッション、主要ページのエンゲージメント率、`select_event` の数
2. **直す**：11〜30位のページは関連ページから具体的な文字で内部リンクを足し、検索意図に合う紹介文を足す。低 CTR のページはタイトルの前半に具体的な数字や利点を入れ、説明文を書き直す。**90日間表示回数がゼロの自動生成ページ**は noindex か転送で整理する
3. **確かめる**：反映に時間がかかるので2〜4週間待ち、Search Console の期間比較（直近28日 vs その前の28日）で順位・表示回数・CTR を比べる

## 質問2の答え：このサイトに足りないこと（効果が大きい順）と、Claude の補足
Gemini Notebook の回答を要約し、**実際のコードと照らした Claude の補足**（→ のあと）を付けた。作業の優先順位は「Claude の判断」の列を見る。

| # | 足りないこと（Gemini Notebook） | 確かめる場所 | Claude の判断 |
|---|---|---|---|
| 1 | Cloudflare Pages へ移行し、独自ドメインと robots.txt を置く（収益化の規約対策も兼ねる） | Search Console「ページのインデックス登録」 | 正しい。広告・アフィリエイトの前にやる。住所変更は1回で済ませる |
| 2 | GA4 の初期設定（保持期間14か月、自分のアクセス除外、Google シグナル）と `select_event` のキーイベント化 | GA4「管理」、「レポート > エンゲージメント > キーイベント」 | 正しい。**すぐできる**（GA4 の管理画面の操作だけ）。シグナルはプライバシーの説明を足してから |
| 3 | Search Console の4指標を常に表示、GA4 と Search Console をリンク | Search Console「検索パフォーマンス」、GA4 の Search Console レポート | 正しい。**すぐできる** |
| 4 | Event 構造化データの必須・推奨項目を満たし、リッチリザルトテストで確かめる | Search Console のリッチリザルト（イベント）レポート | 一部注意。必須の name・startDate・location（name・address）は出している。→ Google のイベントのリッチリザルトは、**1ページに1イベントの詳細ページ**が前提で、一覧ページの ItemList の中の Event では表示されにくい。詳細ページを作らない方針なので、ここに大きな効果は期待しない。`image`（写真の URL）と `eventStatus` を足すくらいにとどめる |
| 5 | 自動生成ページに固有の解説文を足す（薄いコンテンツ・スケールされたコンテンツの乱用の回避） | GA4「ページとスクリーン」の平均エンゲージメント時間、Search Console の表示回数・順位 | 正しく、**重要**。今は紹介文1文と一覧だけ。各ページに、件数の内訳（多いサブジャンル、週末の件数、無料の件数など）や、その地域・ジャンルの傾向を、データから自動で作る文で足す |
| 6 | スマホの表示速度（Core Web Vitals）、画像の WebP 化、alt 属性、文字サイズ11px以上 | Search Console「ウェブに関する主な指標」、PageSpeed Insights | 半分正しい。写真は 480×320 の JPEG（1枚30〜60KB）で遅延読み込み済み。WebP 化は効果あり。alt は飾りの写真なので空（`alt=""`）が正しく、文字を入れる必要はない。トップは HTML が約600KB と重いので、**最初に出す件数を減らす**ほうが効く。まず PageSpeed Insights で測る |
| 7 | 終了イベントの処理ルール（eventStatus、301、canonical） | Search Console「ページのインデックス登録」の 404 | 一部すでにできている：終了したイベントは一覧から自動で消え、イベントごとのページはないので 404 にはならない。→ **ただし月別ページ（`month/2026-12/` など）は、月が終わると消えて 404 になる**。前の月のページを残す（「終了しました」と表示して次の月へ案内する）か、移行後に 301 で転送する対策が要る |
| 8 | ジャンル・エリア・月のページ同士の内部リンクを、具体的な文字で増やす | Search Console「リンク > 内部リンク」、GA4 の回遊 | 一部できている：全ページの下に「ジャンル・エリア・月から探す」がある。→ 足すなら、各ページの上のほうに「この地域の他のジャンル」「同じジャンルの他の地域」の関連リンク |
| 9 | タイトルの前30文字に主なキーワードを入れ、説明文を100〜120字で魅力的に | Search Console のページ別 CTR | おおむねできている。データが貯まってから、CTR の低いページだけ直す。「【2026年最新】」のような飾りは、毎年の更新が要るので入れるなら自動で年を入れる |
| 10 | サイトマップの「取得できませんでした」を切り分け、URL 検査から再送信 | Search Console「サイトマップ」 | sitemap.xml 自体は正しく公開されていることを確認済み（22件、application/xml）。数日待ってから再送信と URL 検査をする |

## 次にやること（Claude の提案順）
1. **GA4 と Search Console の設定**（あなたの画面操作、10分）：GA4 の保持期間14か月、自分のアクセス除外、`select_event` をキーイベントに。Search Console と GA4 をリンク
2. ~~入口ページの固有の文~~ → 2026-12-04 済み（`_page_text()`。多いサブジャンル、エリア・ジャンルの内訳、今度の週末・無料・開催中の件数、次に始まる日を、各ページのデータから文にする）
3. ~~月別ページの 404 対策~~ → 2026-12-04 済み（`_past_month_pages()`。終わった月の直近3か月分のページを「終了しました」と今月以降への案内付きで残す。noindex で、サイトマップには入れない）
4. **トップの軽量化**（コード）：PageSpeed Insights で測り、最初に出す件数を減らす・写真を WebP にする
5. **数日後**：サイトマップの状態を見て、必要なら再送信と URL 検査
6. **広告を貼る前**：独自ドメイン＋Cloudflare Pages へ移行
