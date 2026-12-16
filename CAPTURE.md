# Video-to-VRMA — キャプチャ詳細

[READMEに戻る](README.md) · [導入と設定](docs/setup.md)

VRM-Motion-Engine の Capture バックエンドは `backends/video-to-vrma` の
v0.1.3 を利用します．Git サブモジュールとして管理し，別コンテナで稼働します．
既存の generation / recognition / voice 機能は従来どおりです．

## 開発ZIPからの移行（通常のGitクローンには不要）

公開リポジトリからの通常の更新は [更新手順](docs/setup.md#既存環境の更新) を使用してください．

この更新 ZIP は git archive を元にしており，`.git` とサブモジュール本体を含みません．
**既存の Git clone に更新パッチを適用してください．** サブモジュールを削除・上書きしないでください．

```sh
git status
git submodule status
# backends/video-to-vrma が未登録の場合だけ：
# git submodule add https://github.com/takago/video-to-vrma.git backends/video-to-vrma
# 動作確認済みのタグを使用する場合：
git submodule update --init --recursive -- backends/video-to-vrma
git -C backends/video-to-vrma fetch --tags
git -C backends/video-to-vrma checkout --detach v0.1.3
git add backends/video-to-vrma
```

すでに v0.1.3 の gitlink が記録済みなら変更は不要です．
`git apply --check` で更新パッチの適用を確認してから `git apply` します．

## 設定

新規環境では以下の値が既定値であり，編集は不要です．既存の `.env` は維持されます．
旧版で `VIDEO_TO_VRMA_URL=` が空欄の場合は，キャプチャを使用するときだけ下記のURLを設定してください．
GPUやSRT受信先を変更する場合は `.env` を編集してください．重複行は作らないでください．

```dotenv
VIDEO_TO_VRMA_URL=http://video-to-vrma:28004
CAPTURE_GPU=0
CAPTURE_BIND_IP=127.0.0.1
CAPTURE_SRT_PORT=9001
```

`CAPTURE_API_KEY` を未設定または空にすると既存の `MOTION_API_KEY` が使われます．
異なるバックエンドキーを指定することもできます．ブラウザに渡すのは常に `MOTION_API_KEY` です．
Capture を無効にする場合は `VIDEO_TO_VRMA_URL=` とします．

同じホストで単体版 video-to-vrma が起動中の場合，そのままでは UDP 9001 が競合します．
単体版のディレクトリで `make down` を実行するか，`CAPTURE_SRT_PORT` を変更してください．
後者では内部の受信ポート 9001 はそのままです．LAN から SRT を受信する場合は
`CAPTURE_BIND_IP` をサーバの LAN IP に設定し，UDP のアクセスを制限してください．

`CAPTURE_SOURCES` は管理者が登録する JSON マッピングです．既定では `camera` が
SRT 受信ソース（WebUI 表示名は `SRT-stream`）です．RTSP 等も登録できます．
RTP/UDP を追加する場合，コンテナに必要な UDP ポートを個別に公開してください．
ユーザが API リクエストで任意の URL を指定することはできません．

## 起動

```sh
make config
make up-capture      # API と capture のみ追加・更新
make status
make logs
# generation/recognition/capture を全部起動する場合
make up-all
# 認識も GPU を使用する場合
make up-all GPU=1
```

`make up` は従来どおり generation と recognition を起動します．
`make down` は Capture を含む統合コンテナを停止します．
Capture のモデルは `capture-data` ボリュームに保持されます．単体版の `model-cache`
とは別ボリュームなので，初回は重みの再取得が発生する可能性があります．

統合版の WebUI は `http://127.0.0.1:28003/` です．
video-to-vrma の 28004/TCP は Compose ネットワーク内だけで公開し，
単体版 WebUI は統合利用時にはアクセスさせません．

## WebUI

1. API接続で `MOTION_API_KEY` を入力します．
2. `Capture` タブを開きます．Camera / SRT-stream / 登録済みストリームが表示されます．
3. Camera はブラウザのカメラを選択します（HTTPS または localhost が必要）．
4. FPS / チャンク秒 / 最大秒 / 録画 / 空間移動を設定し，開始・再接続を押します．
5. SRT-stream の場合は送信を開始します．Camera の場合はブラウザの許可を承認します．
6. 終了後「録画VRMAを読み込む」で既存プレイヤーに取り込み，保存または認識できます．

ライブ表示には最新のボーン回転・腰位置を取得する pose API を利用します．
VRMAチャンクは従来通りバックエンドが生成し，外部クライアントは SSE で取得できます．
ブラウザのカメラ映像は JPEG バイナリで送信し，ACK を受け取ってから次のフレームを送ります．
既存のキャプチャを再開する場合は「開始・再接続」を使用してください．
既存セッションが別ブラウザで Camera を使用中の場合，停止してから開始し直します．
キャプチャ中にページを閉じるとローカルカメラは停止しますが，サーバ側ジョブは残ることがあります．
再接続または停止が可能です．新規開始時には直前の録画が置き換わるので必要なファイルは保存してください．

## API

共通 Bearer 認証付きの `http://127.0.0.1:28003/v1/motions/captures` を使用します．
バックエンドの認証情報はゲートウェイが付与します．

| Method | Suffix | Function |
|---|---|---|
| GET | `/health` | readiness, sources |
| GET | `/current` | latest session or null |
| POST | (none) | start |
| GET | `/{id}` | status |
| POST | `/{id}/stop` | stop |
| GET | `/{id}/pose` | latest pose |
| GET | `/{id}/preview` | JPEG |
| GET | `/{id}/stream` | SSE (VRMA chunks) |
| GET | `/{id}/file` | recorded VRMA |
| WS | `/{id}/camera` | JPEG input |

Camera WebSocket の最初のテキストメッセージは `{"api_key":"MOTION_API_KEYの値"}` です．
`ready` / `ack` を待ち，次の JPEG を送ります（最大 2 MiB）．URL にキーは含めません．
ブラウザの Origin は同一ホストに制限しています．リバースプロキシは公開 Host を維持し，
WebSocket Upgrade と SSE の非バッファリングを許可してください．既存認識 WebSocket の認証は変更していません．

### MCP

`capture_sources`, `start_capture`, `capture_status`, `stop_capture`, `download_capture` を追加しました．
MCP から開始できるのは登録済みネットワーク映像ソースのみです．
録画完了後の `download_capture` は既存の一時署名付きURL（16 MiB上限）を返します．
より大きな録画は REST の `/file` を使用してください．

## 検証状況

- Capture REST / SSE / WebSocket 中継の模擬バックエンドテストを実施．
- video-to-vrma v0.1.3 の既存単体テストを実施．
- GPU，Docker，ブラウザの実表示，MCP / voice 依存関係を含む全体テストは実機で確認が必要です．
- WebUI のビルド済み `motion_api/ui/app.js` は既存 bundle にビューア連携部を追加し，
  同じ変更を `web/app.js` に反映しています．npm 依存関係を取得できなかったため再バンドルは未検証です．
  次に WebUI を編集する際は `cd web && npm ci && npm run build` を実行してください．
