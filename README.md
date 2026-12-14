# VRM-Motion-API

VRMAの生成と動作認識を1つのURLで利用するためのゲートウェイです．[text-to-vrma](https://github.com/takago/text-to-vrma) と [vrma-to-text](https://github.com/takago/vrma-to-text) は独立したプロセスで動きます．API本体はCPUだけで動作し，生成・認識モデルをロードしません．

OpenAI互換のモデル一覧とBearer認証を採用しています．`/v1/motions/*` は本プロジェクトの独自拡張です．Chat Completionsの代替やLLMへの自動ツール登録は行いません．

## Motion Studio

ブラウザからVRMを動かし，生成結果と動作認識を同じ画面で確認できます．

![Motion Studioで右手を振るMilo](docs/motion-studio.png)

### サンプルを再生する

初回は `make init` を実行し，`make up-api` でAPIだけを起動します．すでに全サービスを起動している場合はそのまま使えます．[Motion Studio](http://127.0.0.1:28003/) をWebGL 2対応のブラウザで開き，再生ボタンを押します．同梱のロボット型VRM「Milo」と4秒の手振り動作はAPIキーやGPU推論サーバーがなくてもプレビューできます．サーバー起動には従来どおり `.env` のキー設定が必要です．

- アバター名を押すと手持ちのVRMに切り替えたり，Miloに戻したりできます．VRMとVRMAはプレビュー領域へのドロップにも対応します．VRMはブラウザ内で処理します．外部のテクスチャを参照するファイルには対応していません．
- ドラッグで回転，ホイールでズーム，右上のボタンで視点を戻します．再生位置，ループ，速度（0.25〜2倍）を変更できます．
- 「VRMAを開く」の横のダウンロードボタンで，現在読み込んでいるVRMAを保存できます．

### 生成・認識をテストする

1. [起動](#起動)の手順で必要なサービスを起動します．右上の「API接続」で `.env` の `MOTION_API_KEY` の値を入力します．キーはページのメモリ内だけに保持し，サーバーから自動取得しません．
2. 初回は[モデルのダウンロードと読み込み](#初回起動時のモデル準備)が完了するまで待ちます．動作の指示，長さ，Stepsを指定して「生成して再生」を押します．SSE有効時は受信したチャンク数を表示し，最終VRMAを受信すると再生します．
3. 「解析する」で現在のVRMAファイル全体を送信します．SSE有効時は解析区間ごとに結果を表示します．M2DTを使う場合は認識サーバーの設定を `VRMA_MODE=both` または `m2dt` にしてください．
4. 画面下部のSSEをオフにすると通常のREST応答を試せます．WebSocketは[連続認識のテスト](#websocketで連続認識)を利用してください．

### おまかせ連続

生成サーバーの準備とAPI接続が済んだら，「モーション生成」で「おまかせ連続」を選び，「おまかせ開始」を押します．8種類の指示からランダムに選び，毎回新しいVRMAを生成します．直前と同じ動作は抽選から外れます．

- 緑は「再生中」，オレンジは「生成中」，青は「予約済み」または「次に再生」です．ボタンを押すと次の動作を指定できます．生成中に予約を変更した場合，進行中のリクエストが終了してから指定した動作を生成します．
- 再生中に次の1件を先行生成します．SSE使用時も各VRMAの完成後に再生します．生成が間に合わない場合は，最後の姿勢で待機します．
- 「連続生成を停止」で再生と受信を止めます．保存と解析の対象はプレーヤーに表示中の1件です．

WebUI用のJavaScript，モデル，サンプルはリポジトリに収録しているため，起動時にNode.jsや外部CDNは必要ありません．開発時はNode.js 22以降で `cd web && npm ci && npm run build` を実行すると，描画用スクリプトとMiloを再生成できます．[依存ライブラリのライセンス](motion_api/ui/NOTICE.txt) も同梱しています．

## MCPサーバー

MCPクライアントから生成・認識を呼び出せます．接続方式は **Streamable HTTP**，URLは `http://127.0.0.1:28003/mcp`，HTTPヘッダーは `Authorization: Bearer <MOTION_API_KEYの値>` です．同じホスト上のクライアントを想定しています．別コンテナから接続する場合は到達可能なホスト名を指定してください．APIキーはクライアントの認証設定にのみ登録してください．Originヘッダー付きのブラウザからの直接接続は拒否します．

既存環境は `make up-api` でAPIを再ビルドし，`make test-mcp` で初期化，ツール一覧，バックエンドの状態を確認できます．このテストは推論を実行しません．生成・認識にはそれぞれのバックエンドを起動してください．

| ツール | 引数 | 戻り値 |
|---|---|---|
| `motion_status` | なし | 両バックエンドの状態とモデル一覧 |
| `generate_motion` | 英語の `prompt`，任意で `duration`（秒，既定4，最大60），`steps`（1〜10，既定4），`seed` | `motion_id`，`download_url`，`expires_in`，`download_path`，`bytes` |
| `describe_motion` | `motion_id`，任意で `detailed`（既定false，trueはM2DTが必要） | 動作の説明とモデル情報 |

例えばツール呼び出しに対応したLLMに「右手を振る動作を4秒生成し，生成した動きを認識して日本語で説明して」と依頼します．クライアントが `generate_motion` の結果の `motion_id` を `describe_motion` に渡します．MCPは完了結果を返します．途中経過の取得には既存のSSEを利用してください．アバターの自動再生は行いません．

### ブラウザでVRMAをダウンロードする

`generate_motion` と `POST /v1/motions/files` は，署名付きの `download_url` を返します．「生成したVRMAのダウンロードリンクも表示して」と依頼するときは，クエリを含むURL全体をそのまま使います．リンクを持つ人は有効期間中，その1ファイルをAPIキーなしで繰り返し取得できます．URLの共有範囲に注意し，リバースプロキシのアクセスログにクエリを残さないようにしてください．

Composeの既定は `http://127.0.0.1:28003`（ポートは `MOTION_PORT` に連動）です．別のPCやスマートフォンから開く場合は，**ブラウザからアクセスできる**公開ベースURLを `.env` に設定し，`make up-api` で反映してください．設定だけでは外部に公開されません．例として次の設定では，HTTPSプロキシで `/motion/v1/motions/files/` へのGETをAPIの `/v1/motions/files/` にクエリ付きで転送します．プロキシ側でもBearer認証を必須にするとリンク単独では取得できません．署名はAPI側が検証します．

```dotenv
MOTION_PUBLIC_BASE_URL=https://example.org/motion
```

署名の有効期間は600秒（`expires_in`）です．保存件数超過や再起動で先に無効になることがあります．`download_path` は従来どおりBearer認証で取得できます．

### 手持ちのVRMAを登録する

手持ちのVRMAを認識する場合は，先に次のコマンドで登録し，返された `motion_id` を使います．生成・登録したファイルは `GET` で `download_path` を同じAPIのベースURLに続け，Bearer認証で取得できます．

```bash
KEY=$(sed -n 's/^MOTION_API_KEY=//p' .env)
curl -fsS -H "Authorization: Bearer $KEY" -F file=@motion_api/ui/wave.vrma \
  http://127.0.0.1:28003/v1/motions/files
```

一時IDは発行から10分間有効です．1件最大16 MiB，APIプロセス全体で直近8件まで保持し，超過時は古い順に破棄します．期限切れのデータは次の保存・取得時に解放します．同じキーを利用するクライアント間で共有され，プロセス再起動で失われます．標準の単一ワーカーで運用してください．通常のREST生成・認識はこの一時保存を利用しません．

## システム構成

標準構成でホストに公開するのは **VRM-Motion-APIの28003番ポート** だけです．クライアントは同じ接続先とAPIキーで生成・認識の両方を使えます．

```mermaid
flowchart TB
    mcp["MCPクライアント"] -->|/mcp| api
    client["VRMアプリ・curl"] -->|直接接続| api
    client -.->|任意| gateway["OpenAI-Compat-Gateway"]
    gateway -.->|パススルー| api
    subgraph stack["Docker Compose"]
        api["VRM-Motion-API · 28003<br/>Bearer認証・リクエスト振り分け"]
        api -->|生成用ネットワーク| gen["text-to-vrma · 8787<br/>ARDY · GPU"]
        api -->|認識用ネットワーク| rec["vrma-to-text · 28002<br/>MG-MotionLLM · CPU / GPU"]
        gen --- weights[("生成モデル<br/>Dockerボリューム")]
        rec --- files[("認識モデル<br/>ホストの models/")]
    end
```

実線は直接接続，破線は既存のゲートウェイを経由する場合の経路です．内部の2サービスはそれぞれ専用ネットワークでAPIと通信します．外部の推論サーバーを利用する場合は，[設定](#設定)で接続先と認証キーを指定します．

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

`make init` はランダムなAPIキーを含む `.env` とモデル保存先を作成します．既存の設定は上書きしません．ログ表示だけを終了するにはCtrl+Cを押します．生成側のモデルはComposeの名前付きボリュームに，認識側は既定で `./models` に残ります．過去のプロジェクトの生成用ボリュームは自動では引き継がれません．同じGPUで既存サーバーを動かしている場合はメモリ使用量に注意してください．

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

### 初回起動時のモデル準備

**初回は生成・認識用モデルのダウンロードと読み込みに時間がかかります．** 所要時間は回線速度などによって変わります．Motion Studioが開けても，ARDYが準備中は「生成して再生」がバックエンドに接続できず，エラーが出ることがあります．

別のターミナルで `make status` を実行し，`text-to-vrma` が `healthy` になってから生成を試してください．`starting` の間は，`make logs` で進行状況を確認できます．保存先に取得済みのモデルが残っていれば，次回起動時に再利用されます．

## 設定

- 既定の公開先は `127.0.0.1:28003` です．`MOTION_HOST` と `MOTION_PORT` で変更できます．別マシンから使う場合はTLS終端とアクセス制限を用意してください．
- `MOTION_API_KEY` がクライアント用のキーです．OpenAI-Compat-Gateway経由ではバックエンドキーによるパススルーを想定しています．SSEはプロキシの応答バッファリングを無効にし，WebSocketはUpgrade中継が必要です．
- 内部の2サービスはホストにポートを公開しません．それぞれ別のDockerネットワークでAPIと通信します．内部はキーなしのため，信頼できるコンテナだけ接続してください．モデル取得のため外向き通信は可能です．
- 外部の推論サーバーを使う場合は `.env` の `TEXT_TO_VRMA_URL` と `VRMA_TO_TEXT_URL` にコンテナから到達できるベースURL（末尾の /v1 なし）を設定します．必要に応じて `TEXT_TO_MOTION_API_TOKEN` と `VRMA_TO_TEXT_API_KEY` に各サーバーのキーを設定します．クライアント用のキーはバックエンドに転送しません．コンテナ内のlocalhostはAPIコンテナ自身です．
- 片方を使わない場合はそのURLを明示的に空にしてください．例えば認識だけを使う場合は `TEXT_TO_VRMA_URL=` として `make up-recognition` を実行します．
- 既存の認識用モデルを再利用する場合は `VRMA_MODEL_DIR` に書き込み可能な既存ディレクトリの絶対パスを設定します．`VRMA_MODE` は `m2t`，`m2dt`，`both` から選択できます．`VRMA_OFFLINE=1` は認識側のモデル取得を禁止します．シェルでexport済みの変数は .env より優先されます．

## 動作確認

`GET /livez` はAPIプロセスの生存確認用です．WebUIの画面と同梱素材も認証なしで取得できます．ヘルスチェック，モデル一覧，生成・認識APIにはBearer認証が必要です．以下は初期設定の例です．

```bash
BASE=http://127.0.0.1:28003
KEY=$(sed -n 's/^MOTION_API_KEY=//p' .env)
curl -fsS -H "Authorization: Bearer $KEY" "$BASE/health"
curl -fsS -H "Authorization: Bearer $KEY" "$BASE/v1/models"
```

`/health` は各バックエンドのHTTP応答を照会し，片方が応答しなくてももう片方を利用できます．全有効サービスが応答すればok，一部のみならdegraded，利用可能なサービスがなければunavailableです．`/v1/models` は応答したサービスのモデルを一覧表示します．生成側はAPIが起動していてもARDYの準備中の場合があるため，`make status` で生成コンテナのhealthy表示も確認してください．

### 生成した動きを再認識する流れ

生成と認識は別々に呼び出せます．両方を組み合わせる場合は，クライアントが生成結果を受け取り，認識したいVRMAを次のリクエストで送ります．

```mermaid
sequenceDiagram
    participant C as クライアント
    participant A as VRM-Motion-API
    participant G as text-to-vrma
    participant R as vrma-to-text
    C->>A: POST /v1/motions/generations
    A->>G: POST /v1/motions
    G-->>A: VRMAバイナリ
    A-->>C: wave.vrma
    C->>A: POST /v1/motions/descriptions
    A->>R: POST /v1/motions/describe
    R-->>A: 動作の英文と区間情報
    A-->>C: JSON（text，duration，segmentsなど）
```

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

### ストリームの選び方

```mermaid
flowchart TD
    task{"何を処理する？"}
    task -->|テキストから動作を生成| gen["POST /v1/motions/generations<br/>stream=true"]
    task -->|動作を認識| input{"入力は完成済み？"}
    gen -->|SSE| result["meta → chunk → final<br/>完成版はfinalから取得"]
    input -->|完成したファイル| file["POST /v1/motions/descriptions<br/>stream=true"]
    input -->|順次届くVRMA| live["WebSocket<br/>/v1/motions/realtime"]
    file -->|SSE| captions["区間ごとの英文 → [DONE]"]
    live -->|双方向通信| updates["VRMAを送信しながら英文を受信<br/>endを送信 → doneを受信"]
```

生成側の `chunk` は関節トラックのJSONです．認識側のWebSocketには，単独で再生できるVRMAを送ります．生成結果をファイルとして再認識する場合は，`final.vrma_base64` をデコードして使います．

## テストと開発

両バックエンドの準備が整ったら `make test` を実行します．通常とストリームで各1回生成し，生成したVRMAで通常の認識，SSE，WebSocketを確認します．認識文の正確さは検査しません．

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt pytest
python -m pytest -q
```

単体テストはGPUやモデルを必要としません．モデルと各バックエンドの利用条件はそれぞれの配布元で確認してください．
