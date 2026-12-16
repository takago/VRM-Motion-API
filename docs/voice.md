# 音声指示の設定とAPI

[READMEに戻る](../README.md)

## 音声指示（Voice-to-VRMA）

独立版 [voice-to-vrma](https://github.com/takago/voice-to-vrma) v0.4.1 のASR・英語動作記述変換を利用します．生成は既存のサーバ内部関数を呼び出します．音声処理用GPUは不要です．

ソースは `backends/voice-to-vrma` のGit submoduleから取得します．初期固定先は v0.4.1（`b72e12a0083cfddada0d5c75c956afe1389c2bc2`）です．通常のGitクローンでは `make modules` が固定済みコミットを取得し，DockerビルドでPythonパッケージをインストールします．マイク用の追加依存関係はAPIコンテナにはインストールしません．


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
KEY=$(sed -n 's/^MOTION_API_KEY=//p' .env)
curl -fS http://127.0.0.1:28003/v1/motions/voice \
  -H "Authorization: Bearer $KEY" \
  -F 'file=@input.wav' -F steps=4 -o output.vrma
```

`POST /v1/motions/voice` は既存生成と同じVRMA，JSONまたはSSEを返します．`stream=true` を指定すると既存形式のSSEになります．`POST /v1/motions/voice/prepare` は認識結果・英語プロンプト・動作時間・処理時間・指示判定をJSONで返します（生成なし）．`GET /v1/motions/voice/status` は音声機能の有効化と設定の妥当性のみを確認します．実際の接続性は確認しません．

音声ファイルは最大16 MiB（既存のリクエスト制限に合わせた設定）．ASR・LLMのキーはサーバ内にのみ保持します．

### MCPから音声指示

`generate_motion_from_voice` は音声をBase64で受け取り，認識結果・英語プロンプト・署名付きVRMAダウンロードURLを返します．音声は最大1 MiBです．大きいファイルはRESTを利用してください．
