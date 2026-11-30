# event-aggregator

20代・30代の趣味さがし向けに、首都圏のイベント（スポーツ・グルメ・体験・アート・変わり種）を各サイトから集めるまとめサイト。

- 計画: [plan.md](plan.md)
- 情報源と規約の調査: [sources.md](sources.md)

## 自動更新（GitHub Actions）

`.github/workflows/update.yml` が3日ごとの朝6時（日本時間）に動き、次を行う。手動実行は Actions タブの「update」→「Run workflow」。

1. 収集 → ルールで判定（AI なし）→ 対象外の除外 → 説明文の削除 → サイト生成（`scripts/run_pipeline.sh`）
2. `data/events.db` をコミット
3. GitHub Pages に公開
4. 取得件数が0件・エラーの情報源があれば、実行を失敗扱いにする（GitHub からメールが届く）

## Mac からの手動実行（スポーツエントリー・Peatix）

この2つは GitHub Actions（クラウド）からのアクセスを拒否されるため、自動更新では飛ばしている（`config/sources.yaml` の `local_only`）。
回避はせず、Mac から取得する。

```bash
git pull
bash scripts/run_pipeline.sh          # Mac では local_only の情報源も動く（10分ほど）
git add data/events.db && git commit -m "データ更新（手元）" && git push
```

## 手作業（B: 本文を読む情報源）

こくちーず・PR TIMES・都美術館・Web 検索の候補は、Claude Code で抽出する。

```bash
.venv/bin/python -m extract --export 40                          # data/queue/*.in.jsonl を作る
# Claude Code が読んで data/queue/*.out.jsonl を書く
.venv/bin/python -m extract --import data/queue/<日時>.out.jsonl
.venv/bin/python -m collectors --add-urls data/search/<日付>.tsv  # Web 検索で見つけた URL を追加
```

終わったら `data/events.db` をコミットして push する（次回の自動更新でサイトに反映される）。

## セットアップ（手元）

```bash
/opt/homebrew/bin/python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env   # API を使う場合だけキーを記入
```

## よく使うコマンド

```bash
bash scripts/run_pipeline.sh                 # 自動更新と同じ処理を手元で実行
.venv/bin/python -m collectors --list        # 情報源の一覧と実装状況
.venv/bin/python -m collectors -s peatix     # 1つだけ収集
.venv/bin/python -m extract --recheck        # 対象外の基準を変えたあと、登録済みの分を判定し直す
.venv/bin/python -m sitegen                  # サイトだけ作り直す（sitegen/dist/）
.venv/bin/python scripts/check_run.py        # 直近の収集で失敗した情報源がないか確認
```

## 構成

| フォルダ | 役割 |
|---|---|
| collectors/ | 情報源ごとの取得処理 |
| extract/ | 判定・抽出（rules: ルール / queue: Claude Code / llm: Claude API） |
| sitegen/ | 静的サイトの生成 |
| common/ | 設定の読み込み、通信、データベース |
| config/ | ジャンル表、情報源、判定ルール、検索語 |
| scripts/ | 一括実行と監視 |
| data/ | SQLite（events.db だけ公開リポジトリに入れる。説明文は削除済み） |
