# VRM-Motion-API

**v0.9.0: Video-to-VRMA Capture** — ブラウザ Camera / SRT 等の映像からリアルタイムで VRMA を生成します．設定・起動・API・MCP の詳細は [CAPTURE.md](CAPTURE.md) を参照してください．

文章や音声指示からVRMアニメーション（VRMA）を生成し，その動きを英文で説明できます．ブラウザの **Motion Studio** にはアバター「Milo」と手振りのサンプルが付属します．

[クイックスタート](#クイックスタート) · [おまかせ連続](#おまかせ連続) · [起動と停止](#起動と停止) · [困ったとき](#困ったとき) · [認識モデルの切り替え](#認識モデルの切り替え) · [RESTとストリーミング](#restとストリーミング) · [MCP](#mcpサーバー) · [システム構成](#システム構成)

## クイックスタート

Linux x86_64，Git，Make，OpenSSL，Docker Compose v2.30以降を用意します．モーション生成にはNVIDIA GPUとNVIDIA Container Toolkitを使います．

### 1．サーバーで起動する

標準構成は **生成がGPU 0，認識がCPU（M2T）** です．認識にもGPUを使う場合は，下の `make up` の行を `make up GPU=1` に置き換えます．

```bash
git clone --recurse-submodules https://github.com/takago/VRM-Motion-API.git
cd VRM-Motion-API
make init
make config
make up
make status
```

`make init` がAPIキーを含む `.env` とモデル保存先を作成します．既存の設定は保持します．**GPUなしでサンプル再生だけ試す場合**は `make up` の代わりに `make up-api` を実行し，次の手順で再生ボタンを押してください．

GPUを選ぶ場合は，`make init` の後で [GPUの指定](#gpuの指定) を参照してください．

### 2．ブラウザでMiloを動かす

同じPCなら [Motion Studio](http://127.0.0.1:28003/) をWebGL 2対応ブラウザで開きます．別のPCなら，手元のPCで次のコマンドの接続先を書き換えて実行し，SSHを開いたまま同じリンクにアクセスします．

```bash
ssh -N -L 28003:127.0.0.1:28003 ユーザー名@サーバー名
```

再生ボタンを押すとMiloが4秒間手を振ります．このサンプルはAPIキーを入力する前でも再生できます．

### 3．手を振る動作を生成して解析する

> **初回はモデルのダウンロードと読み込みに時間がかかります．** WebUIが開いても準備中の場合があります．サーバーで `make status` を実行し，生成用の `text-to-vrma` と認識用の `vrma-to-text` がそれぞれ `healthy` になるのを待ちます．`make logs` で進捗を確認し，Ctrl+Cでログ表示を終了できます．

サーバーの `VRM-Motion-API` ディレクトリで，次のコマンドを実行してAPIキーを表示します．

```bash
sed -n 's/^MOTION_API_KEY=//p' .env
```

1. 右上の「API接続」にキーを貼り付け，「接続を確認」を押します．キーはページのメモリ内に保持されます．
2. 「文章入力」で `Wave your right hand and then lower it.` を指定し，長さ **4秒**，Steps **4** で「生成して再生」を押します．
3. 再生を確認したら「動作認識」で **M2T · 通常** を選び，「解析する」を押します．生成したVRMAの説明が英文で表示されます．
4. 「VRMAを開く」の隣にあるダウンロードボタンで，生成したファイルを保存できます．

![Motion Studioで右手を振るMilo](docs/motion-studio.png)

## Motion Studio

### おまかせ連続

生成サーバーの準備とAPI接続が済んだら，「モーション生成」で「おまかせ連続」を選び，「おまかせ開始」を押します．8種類の指示からランダムに選び，毎回新しいVRMAを生成します．直前と同じ動作は抽選から外れます．

- 緑は「再生中」，オレンジは「生成中」，青は「予約済み」または「次に再生」です．ボタンを押すと次の動作を指定できます．生成中に予約を変更した場合，進行中のリクエストが終了してから指定した動作を生成します．
- 再生中に次の1件を先行生成します．SSE使用時も各VRMAの完成後に再生します．生成が間に合わない場合は，最後の姿勢で待機します．
- 「連続生成を停止」で再生と受信を止めます．保存と解析の対象はプレーヤーに表示中の1件です．

### ファイルと再生操作

- アバター名を押すと手持ちのVRMに切り替えたり，Miloに戻したりできます．VRMとVRMAはプレビュー領域へのドロップにも対応します．VRMはブラウザ内で処理します．外部のテクスチャを参照するファイルには対応していません．
- ドラッグで回転，ホイールでズーム，右上のボタンで視点を戻します．再生位置，ループ，速度（0.25〜2倍）を変更できます．
- 画面下部の「SSEストリーム」をオンにすると，生成中は受信チャンク数，認識中は区間ごとの英文が表示されます．オフにすると結果をまとめて受け取ります．

## 困ったとき

| 症状 | 確認と対処 |
|---|---|
| ブラウザで開けない | サーバーで `curl -fsS http://127.0.0.1:28003/livez` を実行します．`{"status":"ok"}` が返る場合は，ブラウザ側のSSH転送とポート番号を確認します． |
| サンプルは動くが生成できない | `make status` で `text-to-vrma` を確認します．`starting` なら `make logs` でモデル取得の進捗を確認します．`make up-api` だけで起動した場合は `make up` で両バックエンドも起動します． |
| `401` またはAPIキーのエラー | サーバーの `.env` から `MOTION_API_KEY` の値だけをコピーし，「API接続」で再入力します． |
| M2DTを選ぶと `409 Backend rejected request or unavailable` | 標準設定では **M2T · 通常** を選び直して「解析する」を押します．詳細認識が必要なら[認識モデルを切り替えます](#認識モデルの切り替え)． |
| `unhealthy` や `Restarting` が続く | 下のコマンドで該当サービスのログを確認します．GPUメモリ不足の場合は `nvidia-smi` で他のプロセスの使用量も確認します． |

```bash
docker compose --profile generation logs --tail=80 text-to-vrma
docker compose --profile recognition logs --tail=80 vrma-to-text
```

### GPUの指定

生成と認識でそれぞれ1台のGPUを選べます．生成コンテナには指定したGPUだけを公開します．さらに，text-to-vrma側でもLLM2Vecが推論時にロード先のデバイスを使い続けるようにしています．

v0.7系からの更新では，`make update` でサブモジュールを更新し，従来の構成に合わせて `make up` または `make up GPU=1` で再ビルドしてください．保存済みのモデルはそのまま利用できます．

```bash
nvidia-smi --query-gpu=index,name,memory.total,uuid --format=csv
```

例えば生成にGPU 0，認識にGPU 1を使う場合は，プロジェクト直下の `.env` に以下を設定します．既存の `.env` は `make init` で上書きされないため，項目がなければ追記してください．

```dotenv
GENERATION_GPU=0
RECOGNITION_GPU=1
```

各値はホスト側の番号または `GPU-` で始まるUUIDを1つ指定します．未指定・空欄の場合はどちらもGPU 0です．

| 起動コマンド | 生成 | 認識 |
|---|---|---|
| `make up` | `GENERATION_GPU` | CPU |
| `make up GPU=1` | `GENERATION_GPU` | `RECOGNITION_GPU` |

`GPU=1` は認識のGPU利用を有効にするスイッチです．変更後は希望の起動コマンドを再実行します．再起動だけでは変更は反映されません．コンテナ内のGPU番号は振り直される場合があるので，ホストのUUIDと照合してください．

```bash
docker compose --profile generation exec text-to-vrma nvidia-smi -L
# 認識もGPUで起動した場合のみ
docker compose -f compose.yaml -f compose.gpu.yaml --profile recognition exec vrma-to-text nvidia-smi -L
```

### 認識モデルの切り替え

WebUIの選択欄は，解析に使うモデルを指定します．認識サーバーが起動時に読み込むモデルは，`.env` の `VRMA_MODE` で決まります．

| `VRMA_MODE` | 解析に使えるモデル | APIの `model` |
|---|---|---|
| `m2t`（既定） | M2T · 通常 | `mg-motionllm-m2t` |
| `m2dt` | M2DT · 詳細 | `mg-motionllm-m2dt` |
| `both` | 通常と詳細の両方 | 上記のいずれか |

詳細認識だけを使う例です．`.env` の `VRMA_MODE=m2t` を `VRMA_MODE=m2dt` に変更し，現在の構成に合うコマンドを1つ実行します．

| 現在の認識環境 | 変更を反映するコマンド |
|---|---|
| CPU | `make up-recognition` |
| GPU | `make up-recognition GPU=1` |

初めて使うモデルは起動時にダウンロードされます．`make status` で `vrma-to-text` が `healthy` になったら，「M2DT · 詳細」を選んで解析します．`both` は両モデルを同時に読み込むため，より多くのメモリを使います．

## 起動と停止

| コマンド | 操作 |
|---|---|
| `make up` | API，生成（GPU），認識（CPU） |
| `make up GPU=1` | API，生成（GPU），認識（GPU，cu128） |
| `make up-api` | APIのみ．別途設定した既存サーバーに接続 |
| `make up-generation` | APIと生成 |
| `make up-recognition` | APIと認識．GPUを使う場合は `GPU=1` を追加 |
| `make down` | 全サービスを停止・削除．モデルは保持 |
| `make update` | Gitをfast-forwardで更新し，固定先のサブモジュールを取得 |

起動するサービスを減らす場合は，先に `make down` を実行します．`make update` 後は希望の構成で起動し直します．

生成側のモデルはComposeの名前付きボリュームに，認識側は既定で `./models` に残ります．過去のプロジェクトの生成用ボリュームは自動では引き継がれません．同じGPUで既存サーバーを動かしている場合はメモリ使用量に注意してください．

## 設定

- 既定の公開先は `127.0.0.1:28003` です．`MOTION_HOST` と `MOTION_PORT` で変更できます．別マシンから使う場合はTLS終端とアクセス制限を用意してください．
- `MOTION_API_KEY` がクライアント用のキーです．OpenAI-Compat-Gateway経由ではバックエンドキーによるパススルーを想定しています．SSEはプロキシの応答バッファリングを無効にし，WebSocketはUpgrade中継が必要です．
- 内部の2サービスはホストにポートを公開しません．それぞれ別のDockerネットワークでAPIと通信します．内部はキーなしのため，信頼できるコンテナだけ接続してください．モデル取得のため外向き通信は可能です．
- 外部の推論サーバーを使う場合は `.env` の `TEXT_TO_VRMA_URL` と `VRMA_TO_TEXT_URL` にコンテナから到達できるベースURL（末尾の /v1 なし）を設定します．必要に応じて `TEXT_TO_MOTION_API_TOKEN` と `VRMA_TO_TEXT_API_KEY` に各サーバーのキーを設定します．クライアント用のキーはバックエンドに転送しません．コンテナ内のlocalhostはAPIコンテナ自身です．
- 片方を使わない場合はそのURLを明示的に空にしてください．例えば認識だけを使う場合は `TEXT_TO_VRMA_URL=` として `make up-recognition` を実行します．
- 既存の認識用モデルを再利用する場合は `VRMA_MODEL_DIR` に書き込み可能な既存ディレクトリの絶対パスを設定します．`VRMA_MODE` は `m2t`，`m2dt`，`both` から選択できます．`VRMA_OFFLINE=1` は認識側のモデル取得を禁止します．シェルでexport済みの変数は .env より優先されます．

## RESTとストリーミング

OpenAI互換のモデル一覧とBearer認証を採用しています．`/v1/motions/*` は本プロジェクトの独自拡張です．Chat Completionsの代替やLLMへの自動ツール登録は行いません．

以下のcurl例はリポジトリ直下で同じシェルを使い，最初に `BASE` と `KEY` を設定してから実行します．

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

認識だけを試す場合は 上の `file=@wave.vrma` を `file=@motion_api/ui/wave.vrma` に変更すると，同梱サンプルを使えます．通常版は `mg-motionllm-m2t`，詳細版は `mg-motionllm-m2dt` です．ファイルの上限は16 MiB，通常60秒，SSEは600秒です．SSEはファイル受信後に解析し，captionイベントのstart，end，text，truncatedを順次返します．異常終了時はerrorイベントを返し，正常終了の[DONE]は送りません．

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

## MCPサーバー

MCPクライアントから生成・認識・音声指示による生成を呼び出せます．接続方式は **Streamable HTTP**，URLは `http://127.0.0.1:28003/mcp`，HTTPヘッダーは `Authorization: Bearer <MOTION_API_KEYの値>` です．同じホスト上のクライアントを想定しています．別コンテナから接続する場合は到達可能なホスト名を指定してください．APIキーはクライアントの認証設定にのみ登録してください．Originヘッダー付きのブラウザからの直接接続は拒否します．

既存環境は `make up-api` でAPIを再ビルドし，`make test-mcp` で初期化，ツール一覧，バックエンドの状態を確認できます．このテストは推論を実行しません．生成・認識にはそれぞれのバックエンドを起動してください．

| ツール | 引数 | 戻り値 |
|---|---|---|
| `motion_status` | なし | 両バックエンドの状態とモデル一覧 |
| `generate_motion` | 英語の `prompt`，任意で `duration`（秒，既定4，最大60），`steps`（1〜10，既定4），`seed` | `motion_id`，`download_url`，`expires_in`，`download_path`，`bytes` |
| `describe_motion` | `motion_id`，任意で `detailed`（既定false，trueはM2DTが必要） | 動作の説明とモデル情報 |

例えばツール呼び出しに対応したLLMに「右手を振る動作を4秒生成し，生成した動きを認識して日本語で説明して」と依頼します．クライアントが `generate_motion` の結果の `motion_id` を `describe_motion` に渡します．MCPは完了結果を返します．途中経過の取得には既存のSSEを利用してください．アバターの自動再生は行いません．

### ブラウザでVRMAをダウンロードする

`generate_motion`，`generate_motion_from_voice` と `POST /v1/motions/files` は，署名付きの `download_url` を返します．「生成したVRMAのダウンロードリンクも表示して」と依頼するときは，クエリを含むURL全体をそのまま使います．リンクを持つ人は有効期間中，その1ファイルをAPIキーなしで繰り返し取得できます．URLの共有範囲に注意し，リバースプロキシのアクセスログにクエリを残さないようにしてください．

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

VRMAの生成と動作認識を1つのURLで利用するためのゲートウェイです．[text-to-vrma](https://github.com/takago/text-to-vrma) と [vrma-to-text](https://github.com/takago/vrma-to-text) は独立したプロセスで動きます．API本体はCPUだけで動作し，生成・認識モデルをロードしません．3つの関連プロジェクトは `backends/` 以下のGit submoduleとして管理します．voice-to-vrmaのみAPIコンテナ内のPythonライブラリとしてインストールし，別のサービスは起動しません．

標準構成でホストに公開するのは **VRM-Motion-APIの28003番ポート** だけです．クライアントは同じ接続先とAPIキーで生成・認識・音声指示を使えます（音声機能は任意）．

### 論理構成

```mermaid
flowchart TB
    client["VRMアプリ・Unity・外部クライアント"] --> api
    subgraph stack["VRM-Motion-API"]
        api["REST API / MCP / WebUI"]
        api --> gen["text-to-vrma<br/>テキスト → VRMA"]
        api --> rec["vrma-to-text<br/>VRMA → テキスト"]
        api --> voice["voice-to-vrma<br/>音声 → VRMA"]
    end
```

3つは対等な機能モジュールです．音声指示はASR・LLMで英語の動作記述に変換した後，API内部の既存の生成処理を経由してtext-to-vrmaを利用します．この処理にvrma-to-textは関与しません．

```mermaid
flowchart LR
    audio["音声"] --> voice["voice-to-vrma"]
    voice -->|英語プロンプト| dispatch["API内部の生成処理"]
    dispatch --> gen["text-to-vrma"] --> vrma["VRMA"]
    voice <-->|音声認識・英語変換| external["外部ASR / LLM"]
```

### 実行構成

```mermaid
flowchart TB
    client["クライアント"] --> api
    client -.-> gateway["OpenAI-Compat-Gateway（任意）"] -.-> api
    subgraph stack["Docker Compose"]
        subgraph core["APIコンテナ · CPU"]
            api["VRM-Motion-API · 28003"]
            api --- voice["voice-to-vrma · Pythonライブラリ"]
        end
        api -->|生成用ネットワーク| gen["text-to-vrma · 8787<br/>ARDY · GPU"]
        api -->|認識用ネットワーク| rec["vrma-to-text · 28002<br/>MG-MotionLLM · CPU / GPU"]
        gen --- weights[("生成モデル・Dockerボリューム")]
        rec --- files[("認識モデル・ホストの models/")]
    end
    voice --> external["外部ASR / LLM API"]
```

内部の2サービスはそれぞれ専用ネットワークでAPIと通信します．外部の推論サーバーを利用する場合は，[設定](#設定)で接続先と認証キーを指定します．

## テストと開発

両バックエンドの準備が整ったら `make test` を実行します．通常とストリームで各1回生成し，生成したVRMAで通常の認識，SSE，WebSocketを確認します．認識文の正確さは検査しません．

```bash
python3.12 -m venv .venv
source .venv/bin/activate
make modules
python -m pip install -r requirements.txt pytest
python -m pip install ./backends/voice-to-vrma
python -m pytest -q
```

単体テストはGPUやモデルを必要としません．モデルと各バックエンドの利用条件はそれぞれの配布元で確認してください．

WebUI用のJavaScript，モデル，サンプルはリポジトリに収録しているため，起動時にNode.jsや外部CDNは必要ありません．開発時はNode.js 22以降で `cd web && npm ci && npm run build` を実行すると，描画用スクリプトとMiloを再生成できます．[依存ライブラリのライセンス](motion_api/ui/NOTICE.txt) も同梱しています．

## 音声指示（Voice-to-VRMA）

独立版 [voice-to-vrma](https://github.com/takago/voice-to-vrma) v0.4.1 のASR・英語動作記述変換を利用します．生成は既存のサーバ内部関数を呼び出します．音声処理用GPUは不要です．

ソースは `backends/voice-to-vrma` のGit submoduleから取得します．初期固定先は v0.4.1（`b72e12a0083cfddada0d5c75c956afe1389c2bc2`）です．通常のGitクローンでは `make modules` が固定済みコミットを取得し，DockerビルドでPythonパッケージをインストールします．マイク用の追加依存関係はAPIコンテナにはインストールしません．

### v0.8.3 開発ZIPからの初回移行

ZIPにはGitのgitlink（サブモジュールの参照情報）が含まれないため，既存のGitクローンにソースを適用した後，一度だけ `make register-voice` を実行してください．これは公開タグのコミットを照合し，submoduleを登録して `.gitmodules` とgitlinkをステージします．`make modules` と `make up-api` でビルドできます．既存の2つのsubmoduleは変更しません．v0.8.0開発版から移行する場合は，旧 `vendor/voice-to-vrma` を確認して削除してください．


### 音声機能の設定（.env）

`make init` で新規 `.env` を作成するか，既存の `.env` に `.env.example` の音声設定を追記します．既存の設定を上書きする必要はありません．

```dotenv
VOICE_ENABLED=1
ASR_BASE_URL=https://asr.example.org/v1
ASR_API_KEY=your-asr-key
ASR_MODEL=whisper
ASR_LANGUAGE=auto
LLM_BASE_URL=https://llm.example.org/v1
LLM_API_KEY=your-llm-key
LLM_MODEL=gemma4
LLM_REASONING_EFFORT=none
```

ASRとLLMのURL，モデル，APIキーは独立版で動作確認済みの値に変更してください．認証不要のAPIではキーを空欄にできます．`LLM_REASONING_EFFORT` は未対応のモデルでは空欄にします．`VOICE_DURATION` は指示で時間を指定しなかった場合の既定値（4秒）です．`ASR_TIMEOUT`，`LLM_TIMEOUT`（秒），`ASR_RETRIES`，`LLM_RETRIES`，`LLM_COMMAND_ONLY`，`LLM_JSON_MODE` も `.env.example` を参照してください．

`VOICE_ENABLED=0`（既定）では音声機能を無効にし，従来の生成・認識は利用できます．v0.8.1以前の `voice-config/config.yaml` は読み込まれません．既に利用している場合は設定値を `.env` に移し，古い設定ファイルは不要になってから削除してください．旧ディレクトリも秘密情報保護のためGit管理対象外のままにしています．

外部APIのURLはコンテナから到達可能なものを指定します（127.0.0.1はコンテナ自身）．TLS検証はホストのCAバンドルを使い，無効化しません．詳細は次の項目を参照してください．`.env` はGit管理対象外です．`chmod 600 .env` を推奨します．Composeではシェルでexport済みの同名変数が `.env` より優先される点に注意してください．

```bash
make config
make up-api
```

`make config` は設定の妥当性を確認します（外部APIへの接続試験は行いません）．設定内容やAPIキーは表示しません．`make up-api` でAPIコンテナを再構築します．モーションバックエンドは別途起動済みである必要があります．新規環境では `make up` を利用してください．


### TLS証明書と接続エラー（v0.8.3以降）

標準ではDockerホストの `/etc/ssl/certs/ca-certificates.crt` をAPIコンテナの同じパスに読み取り専用でマウントし，`SSL_CERT_FILE` を設定します．ASR・LLMの両方で使用します．Ubuntu・Linux Mint・Debianでは通常追加設定不要です．別のCAバンドルを利用する場合のみ，`.env` でホスト上の絶対パスを指定してください．

```dotenv
MOTION_CA_CERT_FILE=/etc/ssl/certs/ca-certificates.crt
```

ファイルは公開CAと必要な独自CAを含むPEM形式のバンドルで，コンテナのUID 1000から読み取り可能である必要があります．存在しないパスは自動作成されません．音声機能を無効にした場合もAPIコンテナの起動にはこのファイルが必要です．Dockerがリモートホストで動く場合はそのホスト上のパスです．証明書の更新・パス変更後は `make up-api` または `docker compose up -d --no-deps --force-recreate motion-api` を実行してください．手動で追加済みのマウントと環境変数は重複させないでください．

接続エラーが発生した場合は次のログを確認してください．

```bash
docker compose logs --tail=100 motion-api
```

ログにはASR/LLMの段階，例外の種類，TLS証明書検証コード，DNS/OSエラー番号，HTTPステータスなどを記録します．APIキー，生の例外メッセージ，音声，認識文，レスポンス本文は記録しません．例えば `SSLCertVerificationError -> certificate_verify_code=20` は発行元証明書を確認できなかったことを示します．ブラウザへのエラー応答は従来どおり簡潔に保ちます．TLS設定自体が不正な場合は503を返します．


WebUIではAPI接続後にマイク入力または音声ファイルを選ぶと，認識結果と英語プロンプトが表示され，生成・再生が行われます．マイク入力はHTTPSまたはlocalhostで，ブラウザのRMS閾値による単発の発声検出を行います．Pre-roll 1000 ms，Post-roll 200 ms，無音600 ms，最大発声30秒です．Silero VADではありません．音声ファイル入力はブラウザのマイク許可不要です．

REST API（既存のMOTION_API_KEYで認証）：

```bash
curl -fS http://127.0.0.1:28003/v1/motions/voice \
  -H "Authorization: Bearer $MOTION_API_KEY" \
  -F 'file=@input.wav' -F steps=4 -o output.vrma
```

`POST /v1/motions/voice` は既存生成と同じVRMA，JSONまたはSSEを返します．`stream=true` を指定すると既存形式のSSEになります．`POST /v1/motions/voice/prepare` は認識結果・英語プロンプト・動作時間・処理時間・指示判定をJSONで返します（生成なし）．`GET /v1/motions/voice/status` は音声機能の有効化と設定の妥当性のみを確認します．実際の接続性は確認しません．

音声ファイルは最大16 MiB（既存のリクエスト制限に合わせた設定）．ASR・LLMのキーはサーバ内にのみ保持します．

### MCPから音声指示

`generate_motion_from_voice` は音声をBase64で受け取り，認識結果・英語プロンプト・署名付きVRMAダウンロードURLを返します．音声は最大1 MiBです．大きいファイルはRESTを利用してください．

### WebUI開発

配布済みの `motion_api/ui/app.js` を使用する場合はNode.js不要です．ソース変更後は `cd web && npm ci && npm exec -- esbuild app.js --bundle --minify --legal-comments=inline --outfile=../motion_api/ui/app.js` で再生成できます．ブラウザ側の音声入力は単発RMS検出です．Silero VADや常時連続音声入力は独立CLI版を利用してください．
