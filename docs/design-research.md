# デザイン改善の調査メモ（2026-12-01）

YouTube で、Claude Code や Claude Design を使ったサイト制作の解説動画のうち、再生数が多いものを12本選んだ。それを Gemini Notebook（旧 NotebookLM）に読ませて、ノウハウを整理させた結果をまとめる。サイトのデザインを直すときは、まずこのファイルを読む。

- ノートブック：「Claude Codeで脱AIっぽいWebデザイン（イベントまとめサイト用）」
  https://notebook.google.com/notebook/7bbb23f8-b6e4-4493-b6b1-83ae2820a44e
- 追加で質問するときは、Claude in Chrome でこの URL を開き、チャット欄に送る。回答は JavaScript で `.chat-panel` の innerText から読み取る。

## ソースにした動画（再生数は 2026-12-01 時点の YouTube 検索結果の表示）

| 再生数 | チャンネル | 動画 |
|---|---|---|
| 21万 | いまにゅのAIプログラミング塾 | [Claude Code超入門 Webサイト作成](https://www.youtube.com/watch?v=X32pPFe5EIU) |
| 16万 | プログラミングチュートリアル | [外注なら30万のWebサイト、Claude Design × GPT image 2](https://www.youtube.com/watch?v=dvk3rm24mrk) |
| 8.1万 | セイト先生（SiiD） | [Claude Design × gpt image 2 で100万レベルのWebサイト](https://www.youtube.com/watch?v=1NwxkPllmLc) |
| 4.9万 | あやか（Webデザイナー） | [Claude Designで「AIっぽくない」Webサイトを作る全手順](https://www.youtube.com/watch?v=tT1aJ6O7azc) |
| 3.7万 | セイト先生（SiiD） | [なぜAIでWebサイトを作ってもダサくなるのか](https://www.youtube.com/watch?v=PF2yL51Ov2A) |
| 2.7万 | KEITO【AI&WEB ch】 | [脱・AIデザイン 30パターン徹底検証](https://www.youtube.com/watch?v=KYPBtcGBVS4) |
| 2.7万 | チャエン【AI研究所】 | [Claude Designが便利すぎる](https://www.youtube.com/watch?v=OPW57IceMsk) |
| 2.2万 | セイト先生（SiiD） | [AIで30万円のWeb制作案件を即日完了](https://www.youtube.com/watch?v=3Y2lg1c_UTE) |
| 1.1万 | いまにゅのAIプログラミング塾 | [AI感のないプロ級Webサイト（Pencil）](https://www.youtube.com/watch?v=Yxg2AcXJ9Qk) |
| 9千 | ジェネトピ | [Claude Design × Claude Code で AIっぽくないサイト](https://www.youtube.com/watch?v=aopxnuj0dyk) |
| 967 | AI勉強会 | [公式スキル frontend-design の有無で作り比べ](https://www.youtube.com/watch?v=rQLw6tST9ew) |
| 748 | 久保直樹 AI先生 | [脱AIっぽさ Claude Code のWebサイト制作](https://www.youtube.com/watch?v=JCwhGqxnjlo) |

最後の2本は再生数は少ないが、frontend-design の比較と画像の入れ方という、このサイトに直接関係する内容なので入れた。

## 1. 「AIっぽい」デザインの特徴
指示なしで作らせると、学習データの平均的な見た目になる。よく出る癖は次のとおり。
- クリーム色の背景にテラコッタ（赤茶）、または紫のグラデーション
- 同じ形の角丸カードを単調に並べる（3列の繰り返し）
- 見出しの上に英語の小さいラベル（NEWS、OUR STORY など）
- 絵文字アイコンの多用（🚀 ✨）
- 順序のない3項目に 01・02・03 と番号を振る
- 抽象的なコピー（「革新的な体験を届ける」など）
- 実物の写真がなく、ありがちなフリー素材や AI イラストを貼る

## 2. 作業の流れ
1. **md ファイルを先に作る**
   - `DESIGN.md`：配色・フォント・余白・角丸・影のルール
   - `CONTENT.md`：構成、見出し、文言、画像を置く場所（`[画像: 〇〇]` の仮置き）
   - `CLAUDE.md`：プロジェクトのルール。`/init` で作り、`docs/` のデザインルールも引き継がせる
2. **参考サイトを集める**
   - MUUUUU.ORG、Web Design Clip、SANKOU! などのギャラリーサイトから2〜3サイトを選ぶ
   - 同業のコピーは避け、雰囲気が近い他業種から選ぶ
   - PC とスマホのファーストビューのスクリーンショットと URL を両方渡す。スクショで見た目を伝え、URL から構造や動きを読ませる
3. **案を出して絞る**
   - いきなり全体を作らせない。ファーストビュー（画面の上半分）だけを、いちばん性能の高いモデルで3案作らせる
   - 「案1の配置＋案2の配色」のように良い部分を組み合わせてから、全体を作る
   - プロンプト例：「CONTENT.md と DESIGN.md と参考スクショを読んで、ファーストビューだけを異なるテイストで3案作って。テキストは省略しない」

## 3. DESIGN.md に書く項目（例の数値）
- **配色**：Primary・Secondary・Accent・Neutral の色コードを決め、クリーム＋テラコッタや紫グラデーションは禁止と書く
- **フォント**：Noto Sans JP などの書体名と、h1 32px、本文 15px、行間 1.7。見出し上の英語ラベルは禁止
- **余白**：8px 刻み（8・16・24・32）。セクション間はPC 96px、スマホ 48px
- **角丸**：部品ごとに変える。カード 8px、ボタン 9999px（カプセル型）、タグ 4px
- **影**：例 `0 4px 20px rgba(0,0,0,0.06)`。フラットにするならそう明記する
- **雰囲気**：「20〜30代向け」「アクティブでモダン」「見やすく信頼できる」などの言葉で決める

## 4. スキル・ツール
- **frontend-design**（Anthropic 公式プラグイン）：AI っぽい癖を避ける。**入れただけでは使われないことがある**ので、指示の頭で明示的に呼ぶ
- **Claude Design**：キャンバス上でデザインし、デザインシステムを作れる。上限に達したら「Hand off to Claude Code」で Claude Code に引き継ぐ
- **Pencil**（pencil.dev）：Figma に近いキャンバスツールで、Claude Code と MCP で連携できる
- **UI Pro Max**（スキル）：用途別の UI パターン集
- **GSAP**：スクロールに合わせた動き
- **Playwright**：ブラウザを自動で動かし、スマホでの崩れやリンク切れを確かめる

## 5. 画像・ロゴ・素材
- ありがちなフリー素材（握手するビジネスマンなど）や雑な AI 画像は、かえって信用を落とす
- 生成 AI（GPT image 2、Gemini）で、カテゴリのアイコンや背景の図形を1枚のシートにまとめて作り、Claude や Canva で切り分けて背景を透過する
- 四角い画像をそのまま貼らず、丸い切り抜きや波形と組み合わせる

## 6. スマホ対応と仕上げ
- 閲覧者の7〜9割はスマホ。スマホの表示から先に作る
- 横にはみ出さない。タップする場所は44px以上
- **favicon は必須**。無いと一目で素人っぽく見える
- title、description、OGP（`og:image` など SNS で共有したときの表示）を設定する
- リリース前にチェックリストを渡して、AI に検品させる（SEO、OGP、表示崩れ、表示速度（Lighthouse）、アクセシビリティ、リンク切れ）

## 7. このサイトの現状との照らし合わせ（Claude が確認）
`sitegen/static/style.css` と `sitegen/templates/index.html.j2` を見た結果。

| 項目 | 今のサイト | 調査結果から見た評価 |
|---|---|---|
| 配色 | 背景 `#f7f6f2`（クリーム）、アクセント `#d2491e`（テラコッタ） | **AI っぽさの典型そのもの**。最優先で変える |
| カード | 全部同じ形、角丸 14px | 単調。注目イベントだけ大きくするなど、メリハリが必要 |
| 文字 | OS の標準書体 | 見出し用の書体を決めると印象が変わる |
| favicon・OGP | なし | 入れる（素人っぽさの原因） |
| 画像 | なし（文字だけのカード） | カテゴリごとのアイコンかイラストで、見た目の手がかりを足す |
| コピー | 「首都圏イベントまとめ」 | 「今週末、手ぶらで行ける〇〇」のように具体的な言い方を検討する |
| フィルタ | ジャンルのチップと期間 | 方向は合っている。「今週末」「手ぶらOK」などのタグ型を増やす案がある |

## 注意
- 数値や手順は、動画の主張を Gemini Notebook が要約したもの。動画は講座やプレゼントの宣伝を兼ねたものが多い
- 「Lighthouse 50〜90点以上」「48項目のチェックリスト」は特定の動画の独自基準
- 2026-12-01 時点の情報。ツールの状況は変わりやすい
