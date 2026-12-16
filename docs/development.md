# システム構成と開発

[READMEに戻る](../README.md) · [既存環境の設定](setup.md) · [過去の統合メモ](../INTEGRATION-NOTES.md)

## 実行構成

APIはCPUで動作します．4バックエンドをGitサブモジュールで管理し，voice-to-vrmaはAPI内のPythonライブラリ，他の3つは独立コンテナとして動きます．

```mermaid
flowchart TB
    client["VRMアプリ / Unity / Web / MCP"] --> api["VRM-Motion-Engine :28003"]
    subgraph stack["Docker Compose"]
      api --> gen["text-to-vrma :8787 / GPU"]
      api --> rec["vrma-to-text :28002 / CPU or GPU"]
      api --> cap["video-to-vrma :28004 / GPU"]
      api --- voice["voice-to-vrma / Python library"]
      voice --> gen
    end
    voice --> external["ASR / LLM API"]
    camera["SRT / network video"] --> cap
```

生成・認識・キャプチャのHTTP APIは専用Composeネットワーク内にあり，ブラウザはゲートウェイに接続します．SRTはキャプチャに直接届きます．音声指示はASR・LLMで英語の指示へ変換し生成側へ渡します．キャプチャはLLMを使いません．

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

WebUI用のJavaScript，モデル，サンプルはリポジトリに収録しているため，起動時にNode.jsや外部CDNは必要ありません．開発時はNode.js 22以降で `cd web && npm ci && npm run build` を実行すると，描画用スクリプトとMiloを再生成できます．[依存ライブラリのライセンス](../motion_api/ui/NOTICE.txt) も同梱しています．

## 旧開発ZIPからの移行（通常のGitクローンには不要）

### v0.8.3 開発ZIPからの初回移行

ZIPにはGitのgitlink（サブモジュールの参照情報）が含まれないため，既存のGitクローンにソースを適用した後，一度だけ `make register-voice` を実行してください．これは公開タグのコミットを照合し，submoduleを登録して `.gitmodules` とgitlinkをステージします．`make modules` と `make up-api` でビルドできます．既存の2つのsubmoduleは変更しません．v0.8.0開発版から移行する場合は，旧 `vendor/voice-to-vrma` を確認して削除してください．

video-to-vrmaの開発ZIPからの移行は [CAPTURE.md](../CAPTURE.md) を参照してください．
