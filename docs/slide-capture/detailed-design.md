# 詳細設計：時刻付き文字起こしと画面キャプチャ

状態：設計案。画面検出・候補選別の閾値と精度は暫定であり、代表動画で検証後に本書を更新する。基準ソース：`869ad21f99e4d05d66a1b1432d7eebd25d756435`。基本設計・テスト仕様と併読する。

## 1. 既存資産と変更境界

| 既存箇所 | 現状 | 方針 |
|---|---|---|
| `lib/transcriber.py::transcribe` | 文字列を返し TXT にセグメントの strip 結果を改行連結して保存。`segment.end` で進捗を通知 | 既存署名・返却値・TXT 内容・既定の推論設定を維持し、同じ推論の `start/end/text` も収集。既存呼び出しは JSON を作らない |
| `lib/video_processor.py::_run_ffmpeg` | FFmpeg の進捗・中止・終了を扱う内部関数 | 動作を参考に専用 adapter を設ける。内部関数を安易に公開契約にしない |
| `lib/ffmpeg_utils.py` | 実行ファイル解決とメディア情報の取得 | 既存解決処理を利用 |
| `lib/cancel.py` | `CancelToken` と `CancelledError`、`JobError` | 既存の通知・中止規約を利用。推論中断は協調的 |
| `app.py` | Tkinter、ワーカー、UI キュー、バッチ | UI の追加点として利用。解析ロジックや JSON 構築は置かない |

## 2. モジュールと依存

配置は実装時の名前であり、既存ファイルの全面移動はしない。

| モジュール | 責務 |
|---|---|
| `lib/lecture/models.py` | 時刻、セグメント、候補、結果、設定のデータ型と不変条件 |
| `lib/lecture/use_case.py` | 入力検査、文字起こし、画面検出、候補保存、成果物公開を逐次制御 |
| `lib/lecture/selection.py` | 候補から選定結果・引継ぎ開始時刻を決める純粋処理 |
| `lib/lecture/ports.py` | 必要な処理境界の型定義。複数実装が不要な箇所に抽象クラスを増やさない |
| `lib/lecture/adapters/` | FFmpeg・文字起こし・JSON 出力の接続 |
| `app.py` | オプションとジョブ起動、進捗表示、キャンセル、エラー表示 |

依存方向は GUI → ユースケース → ドメインとポート、adapter → ポート。Tkinter、Windows API、FFmpeg の具体的呼び出しをドメインに持ち込まない。今回は Windows GUI のみ提供し、CLI・外部ライブラリ API と Linux の配布・動作保証は対象外。

## 3. 呼び出し契約

以下は実装用の提案契約。既存公開関数の契約とは別に設ける。時刻はすべて動画の共通時間軸上の有限な秒数。

```python
@dataclass(frozen=True)
class TranscriptSegment:
    id: str
    start_time: float
    end_time: float
    text: str

@dataclass(frozen=True)
class CaptureCandidate:
    id: str
    start_time: float
    capture_time: float
    image_file: str

@dataclass(frozen=True)
class LectureOptions:
    write_transcript_json: bool
    capture_slides: bool
    detector: str  # 初期 PoC: ffmpeg または pyscenedetect

@dataclass(frozen=True)
class LectureResult:
    output_dir: Path
    transcript_json: Path | None
    images_json: Path | None

def run_lecture_job(input_path: Path, output_dir: Path, options: LectureOptions,
                    progress_cb: ProgressCb = None,
                    cancel: CancelToken | None = None) -> LectureResult: ...
```

入力が存在しない、動画ストリームがない、duration または時刻原点を確定できない、出力先が不正な場合は処理開始前に `JobError` を送出する。文字起こしのみは既存の動画・音声入力に対応し、キャプチャ有効時は動画ストリームを必須とする。処理失敗は成功として返さず、中止は `CancelledError` で呼び出し側に通知する。コールバックは既存の `(ratio, key, **kwargs)` を踏襲し、UI の更新は既存キューに委譲する。

## 4. 時刻の基準と同期

共通原点は **選択した動画ストリームの再生開始時点を 0 秒とした経過時間**。音声のみの入力では選択した音声ストリームの再生開始を原点とする。保存時間は小数秒、内部変換でフレーム番号による fps 固定換算を使わず PTS/time base を使う。動画と音声に開始オフセットがある場合、FFprobe のタイムスタンプと実際のデコード結果を使い同一軸に写像する。WAV 生成時に音声先頭の遅れが消える場合は写像オフセットを記録・加算する。音声が映像より先に始まる場合を含め、原点との対応を検証できないメディアは同期済みと称して出力しない。VFR、非ゼロ開始 PTS、音声遅延・無音を含む実例で検証する。同期誤差の許容値と FFmpeg コマンドは PoC で確定し、成果物に検証済み方式を記録する。

文字起こしセグメントは `0 <= start_time <= end_time`、開始時刻順。認識時刻は推定値である。画像側の `start_time` は説明への対応開始、`capture_time` は実フレームの時刻であり、両者を混同しない。再生時間内の採用画像を start 時刻順に並べ、区間は `[start_time, 次の start_time)`、最後は `[start_time, duration)` とする。最初の start より前と採用画像がゼロの場合は対応画像なし。重複 start は不正として公開前に拒否する。字幕区間が画像境界を跨ぐ場合は重なる各画像と対応させ、文字起こし自体を分割・変更しない。

## 5. 成果物契約

既存 TXT の保存先・上書き動作は変更しない。拡張処理は利用者が選択した出力先直下の専用ディレクトリを使用する。ファイル名の衝突は事前に通知し、拡張成果物を無条件上書きしない。並行実行時の同一出力先は拒否する。具体的な GUI 表示名は基本設計に従う。

```text
<output>/<入力名>_lecture/
  transcript.json
  images.json
  images/c000001.png
  images/c000002.png
```

JSON は UTF-8、`schema_version` を必須とする。パスは JSON のあるフォルダーからの相対パス、`..` や絶対パスを許さない。入力の識別には元ファイル名のほか、衝突防止と再実行検証用の内容ハッシュを保存する。未知の追加フィールドは読み手が無視できる設計とし、互換性のない変更は schema のメジャーバージョンを更新する。

`transcript.json`（認識済みセグメントの例）：

```json
{
  "schema_version": "1.0",
  "source": {"file_name": "lecture.mp4", "sha256": "<sha256>"},
  "time_unit": "seconds",
  "time_origin": "video_start",
  "segments": [{"id": "t000001", "start_time": 12.4, "end_time": 18.7, "text": "説明文"}]
}
```

`images.json`（候補と選定を一緒に保存。文字起こしを参照・更新しない）：

```json
{
  "schema_version": "1.0",
  "source": {"file_name": "lecture.mp4", "sha256": "<sha256>", "duration": 60.0},
  "time_unit": "seconds",
  "time_origin": "video_start",
  "detector": {"name": "ffmpeg", "version": "<version>", "parameters": {}},
  "candidates": [
    {"id": "c000001", "file": "images/c000001.png", "start_time": 10.0, "capture_time": 10.5, "status": "excluded", "reason": "merged", "merged_into": "c000002"},
    {"id": "c000002", "file": "images/c000002.png", "start_time": 13.0, "capture_time": 14.0, "status": "selected", "reason": null, "merged_into": null}
  ],
  "selected": [{"candidate_id": "c000002", "start_time": 10.0}]
}
```

`candidates` の全画像を保持し、選択行は実在する selected 候補を一意に参照する。`merged_into` は統合先の選択候補 ID、`reason` は `duplicate` / `merged` / `user_excluded` のいずれか、選択候補では null。統合候補の最も早い対応開始時刻を選択画像の `start_time` に引き継ぐ。複数段階の統合でも履歴を保持し、循環参照を禁止する。手動編集 UI は今回必須とせず、手動選定に伴う時刻再計算機能は今後の設計対象とする。生成された画像を手動削除した場合は参照不整合として検出し、自動修復しない。

## 6. 処理手順と暫定アルゴリズム

1. 入力・出力・必要な FFmpeg フィルターを検査し、ソースのハッシュとストリーム情報を取得する。
2. 利用者の選択に従い、既存文字起こしを 1 回実行する。各セグメントから既存 TXT と JSON を作る。文字起こしの言語・モデル・VAD などは既存設定を維持する。
3. 画面検出は FFmpeg と PySceneDetect を代表動画で比較し、採用エンジンを確定する。PoC まではエンジン・閾値・安定待ち時間を暫定扱いとする。検出は縮小フレームを使い、冒頭画像と画面変化時の候補を生成する。間引き、最小表示時間、変化のしきい値は見逃し率と負荷の実測で決める。
4. 候補が落ち着いた時点の元解像度フレームを PNG 保存する。`capture_time` は要求時刻でなく、実際に得たフレームの PTS に由来する時刻を記録する。回転・アスペクト比・色空間は表示結果と保存結果を比較して確定する。
5. 重複の候補を事後選別する。完成状態の自動判定を保証しない。PoC で誤統合が許容できる基準が得られない場合、自動統合を無効にして全候補を採用する。選定手順と検出パラメータは images.json に記録する。
6. 各 JSON の検査後に成果物を公開する。文字起こしと画像は同じ時刻軸を共有するだけで互いの ID を持たない。

保存画像の解像度は原則として入力の表示解像度に合わせ、検出用縮小画像を成果物に転用しない。入力自体より細かい文字は復元できない。

## 7. 失敗・中止・再実行

- 出力先と同じボリューム上の新規一時ディレクトリに拡張成果物を書き、完全性を検査後、最終名が存在しないことを再確認してディレクトリ単位で公開する。別ボリュームを跨ぐ原子的移動に依存しない。公開失敗は失敗として報告する。
- 失敗・中止時はジョブ自身が作成した一時ディレクトリだけを削除する。既存の TXT の動作・取消規約は変更しない。OS 停止などで残った一時領域は未完成と判別できる名前にし、次回勝手に成果物として扱わない。
- 再実行は部分再開を行わず、新規出力先に最初から処理する。同名の完成成果物がある場合は処理開始を拒否し、別名を選べるようにする。既存成果物を削除・上書きしない。
- ディスク不足、破損動画、外部プロセス失敗、PNG または JSON 書込失敗、同期判定不可は失敗としてユーザーに通知する。片方だけ正常終了した場合も拡張ジョブ全体を成功扱いにしない。
- FFmpeg 子プロセスの停止には既存 `CancelToken` の仕組みを使う。モデル読込・推論中は即時停止を保証しない。進捗は処理段階を識別して表示する。

## 8. 設計判断と検証事項

- JSON を正本にする理由：バージョン、選定履歴、検出条件を保持できる。CSV の同時出力は対象外。
- 採用候補も除外候補も残す理由：段階表示の誤統合を後から検証できる。候補数や容量は実測する。
- 差分検出の固定方式は採用前に評価する。顔や字幕の動き、短時間表示、小さなコード変更を含む代表動画で漏れ・誤検出と処理時間を測定する。
- UI のオプション、同名出力時の導線、検出パラメータの公開範囲、時刻同期の実装・許容誤差は実動画による検証後に確定する。推定処理時間・精度目標は未確定。
- 実装前に Windows の配布 FFmpeg の機能、依存追加時のライセンス・インストーラー、同時実行・ファイルロック、非 ASCII パス、可変フレームレートを確認する。

## 9. 候補の復元と整合

候補の `start_time` は検出時に記録した元の対応開始時刻であり、selected の `start_time` は統合後の対応開始時刻である。復元する際は候補の元の時刻を用いて選定集合を再計算し、重複開始時刻を検査する。今回、復元用の GUI は対象外であり、履歴と画像を保持することまでを必須とする。手作業での JSON 編集は提供機能として保証しない。

選択順序、重複、候補 ID、画像ファイル、全時刻の有限値と媒体範囲、統合先の整合を公開前に検証する。成功した TXT は既存動作に従い既に保存され得るため、拡張ジョブ失敗時も削除・巻戻しせず、拡張成果物が未公開であることを表示する。

## 実装・検証状況

文字起こしのセグメント時刻出力、FFmpeg の scene 差分による候補抽出、画像管理 JSON、GUI オプションを実装した。検出しきい値 0.15 は暫定で、候補はすべて採用する。実 FFmpeg・Windows GUI・実動画の同期・精度・性能は未検証。Linux で GUI テストを除く単体テストを実施した。

## 10. 処理モードと依存関係

- 処理モードはリサイズ、音声抽出、文字起こし、スライドキャプチャ。
- 文字起こしモードには時刻付き JSON の選択を置き、画像保存は行わない。
- スライドキャプチャモードは単独実行し、同時文字起こし選択時のみモデル・言語を有効にする。同時実行では TXT と時刻付き JSON と画像管理 JSON を生成する。
- バッチに失敗がある場合は成功完了を表示しない。
- faster-whisper の音声デコードとの互換性のため PyAV は 19 未満に制限し、配布ランタイムで検証する。
