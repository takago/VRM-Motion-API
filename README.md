# VRM-Motion-API

VRMAの生成と動作認識を1つのURLで利用するためのゲートウェイです．[text-to-vrma](https://github.com/takago/text-to-vrma) と [vrma-to-text](https://github.com/takago/vrma-to-text) は独立したプロセスで動きます．API本体はCPUだけで動作し，生成・認識モデルをロードしません．

OpenAI互換のモデル一覧とBearer認証を採用しています．`/v1/motions/*` は本プロジェクトの独自拡張です．Chat Completionsの代替やLLMへの自動ツール登録は行いません．

## 起動

Linux x86_64，Git，Make，OpenSSL，Docker Compose v2.30以降を想定しています．ローカル生成にはNVIDIA GPUとNVIDIA Container Toolkitが必要です．

```bash
git clone --recurse-submodules https://github.com/takago/VRM-Motion-API.git
cd VRM-Motion-API
make init
make config
make up
make status
make logs
```

`make init` はランダムなAPIキーを含む `.env` とモデル保存先を作成します．既存の設定は上書きしません．初回はバックエンドが重みを取得するため，起動に時間がかかります．ログ表示だけを終了するにはCtrl+Cを押します．生成側のモデルはComposeの名前付きボリュームに，認識側は既定で `./models` に残ります．過去のプロジェクトの生成用ボリュームは自動では引き継がれません．同じGPUで既存サーバーを動かしている場合はメモリ使用量に注意してください．

| コマンド | 起動するサービス |
|---|---|
| `make up` | API，生成（GPU），認識（CPU） |
| `make up GPU=1` | API，生成（GPU），認識（GPU，cu128） |
| `make up-api` | APIのみ．別途設定した既存サーバーに接続 |
| `make up-generation` | APIと生成 |
| `make up-recognition` | APIと認識．GPUを使う場合は `GPU=1` を追加 |
| `make down` | 全サービスを停止・削除．モデルは保持 |
| `make update` | Gitをfast-forwardで更新し，固定先のサブモジュールを取得 |

構成を切り替える場合は先に `make down` を実行します．`make update` 後は希望の構成で起動し直します．

## 設定

- 既定の公開先は `127.0.0.1:28003` です．`MOTION_HOST` と `MOTION_PORT` で変更できます．別マシンから使う場合はTLS終端とアクセス制限を用意してください．
- `MOTION_API_KEY` がクライアント用のキーです．OpenAI-Compat-Gateway経由ではバックエンドキーによるパススルーを想定しています．SSEはプロキシの応答バッファリングを無効にし，WebSocketはUpgrade中継が必要です．
- 内部の2サービスはホストにポートを公開しません．それぞれ別のDockerネットワークでAPIと通信します．内部はキーなしのため，信頼できるコンテナだけ接続してください．モデル取得のため外向き通信は可能です．
- 外部の推論サーバーを使う場合は `.env` の `TEXT_TO_VRMA_URL` と `VRMA_TO_TEXT_URL` にコンテナから到達できるベースURL（末尾の /v1 なし）を設定します．必要に応じて `TEXT_TO_MOTION_API_TOKEN` と `VRMA_TO_TEXT_API_KEY` に各サーバーのキーを設定します．クライアント用のキーはバックエンドに転送しません．コンテナ内のlocalhostはAPIコンテナ自身です．
- 片方を使わない場合はそのURLを明示的に空にしてください．例えば認識だけを使う場合は `TEXT_TO_VRMA_URL=` として `make up-recognition` を実行します．
- 既存の認識用モデルを再利用する場合は `VRMA_MODEL_DIR` に書き込み可能な既存ディレクトリの絶対パスを設定します．`VRMA_MODE` は `m2t`，`m2dt`，`both` から選択できます．`VRMA_OFFLINE=1` は認識側のモデル取得を禁止します．シェルでexport済みの変数は .env より優先されます．

## 動作確認

`GET /livez` はAPIプロセスの生存確認用です．それ以外はBearer認証が必要です．以下は初期設定の例です．

```bash
BASE=http://127.0.0.1:28003
KEY=$(sed -n 's/^MOTION_API_KEY=//p' .env)
curl -fsS -H "Authorization: Bearer $KEY" "$BASE/health"
curl -fsS -H "Authorization: Bearer $KEY" "$BASE/v1/models"
```

`/health` は各バックエンドのHTTP応答を照会し，片方が応答しなくてももう片方を利用できます．全有効サービスが応答すればok，一部のみならdegraded，利用可能なサービスがなければunavailableです．`/v1/models` は応答したサービスのモデルを一覧表示します．生成側はAPIが起動していてもARDYの準備中の場合があるため，`make status` で生成コンテナのhealthy表示も確認してください．

### テキストからVRMAを生成

```bash
curl -fsS -H "Authorization: Bearer $KEY" -H 'Content-Type: application/json' \
  -d '{"model":"ardy","input":"Wave the right hand","duration":4,"steps":4,"seed":42}' \
  "$BASE/v1/motions/generations" -o wave.vrma
```

`input` は必須です．`response_format` は既定の `vrma` または `json` です．`steps` は1〜10，`duration` は秒数です．`low_latency`，`continuous`，`segments`，`initialPose`，`targetPose`，`waypoints` は生成側の仕様に従って中継します．外部LLMによるプランニングとJEVは無効です．

```bash
curl -fsSN -H "Authorization: Bearer $KEY" -H 'Content-Type: application/json' \
  -d '{"input":"Wave the right hand","duration":4,"steps":4,"stream":true}' \
  "$BASE/v1/motions/generations"
```

生成元のNDJSONを1行ずつSSEに変換します．`meta`，`chunk`，`final` の順で，最後は `data: [DONE]` です．途中のchunkは関節トラックです．完成時の `vrma_base64` をデコードしてVRMAに戻せます．JSON指定時は `spec` が届きます．

### VRMAから英文を生成

```bash
curl -fsS -H "Authorization: Bearer $KEY" -F file=@wave.vrma \
  -F model=mg-motionllm-m2t "$BASE/v1/motions/descriptions"

curl -fsSN -H "Authorization: Bearer $KEY" -F file=@wave.vrma \
  -F stream=true -F window=4 -F hop=2 "$BASE/v1/motions/descriptions"
```

認識だけを試す場合は `backends/vrma-to-text/wave.vrma` を使えます．通常版は `mg-motionllm-m2t`，詳細版は `mg-motionllm-m2dt` です．ファイルの上限は16 MiB，通常60秒，SSEは600秒です．SSEはファイル受信後に解析し，captionイベントのstart，end，text，truncatedを順次返します．異常終了時はerrorイベントを返し，正常終了の[DONE]は送りません．

### WebSocketで連続認識

リポジトリ直下から，認識コンテナ内の同梱クライアントを使う例です．

```bash
docker compose --profile recognition exec -e VRMA_TO_TEXT_API_KEY="$KEY" vrma-to-text \
  python realtime_client.py --url 'ws://motion-api:28003/v1/motions/realtime?window=4&hop=2&policy=all'
```

クライアントはAuthorizationヘッダーで認証します．Origin付きのブラウザー接続は拒否します．ready受信後に1メッセージにつき独立したVRMAをバイナリで1本送ります（各10秒，16 MiB以内）．境界姿勢と腰の座標系をそろえてください．生成側の途中のchunkをそのまま送ることはできません．終了時は `{"type":"end"}` をテキストで送信し，doneを待ちます．`policy=latest` は最新優先，`all` は全区間です．`model` はファイル認識と同じ名前をクエリに指定できます．

## テストと開発

両バックエンドの準備が整ったら `make test` を実行します．通常とストリームで各1回生成し，生成したVRMAで通常の認識，SSE，WebSocketを確認します．認識文の正確さは検査しません．

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt pytest
python -m pytest -q
```

単体テストはGPUやモデルを必要としません．モデルと各バックエンドの利用条件はそれぞれの配布元で確認してください．
