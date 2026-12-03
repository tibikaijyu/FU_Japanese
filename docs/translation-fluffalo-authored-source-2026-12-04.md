# フラッファローの餌説明と原文側の不一致

2026年12月4日。通常・雷・炎・氷・毒の仔フラッファロー5個体と、FU独自の `fufluffalobaby` について、説明・名前の英文と日本語12欄を読み直しました。既存訳「生まれたばかりのフラッファローがどの種類に成長するかは、食べる餌で決まる。」は、英文の意味を正しく訳しているため保持します。

一方、今回の実装で確認した成長先は、通常 `fluffalo`、雷 `electricfluffalo`、炎 `firefluffalo`、氷 `icefluffalo`、毒 `poisonfluffalo` と各個体に固定され、各卵もそれぞれの仔個体を指定しています。FUの共通餌処理は成長時刻のオフセットを増やします。

FU独自個体は共通の成長先が `fufluffalo` で、追加スクリプトの進化設定も1件だけです。落ちた `cattlefeed` を3個消費する経路は同じ `fufluffalo` を生成します。資源の表示名が `Raw steak` でも、照合に使うIDは `cattlefeed` です。今回確認した経路では、餌によって成長後の種類を選ぶ分岐はありません。

これは翻訳の取り違えと区別し、原文側の不一致として保存しました。別種の名前が流用されていた仔ムーシ2欄の修正（別の日本語本体プロジェクト）は維持し、フラッファローの英文・訳文・動作を一括で置き換えることはしません。

[全対象とソース記録](../source/source/fluffalo_authored_source_review.json)のSHAは `61e2d4943ef31091b7d6bc7ed15ad8e895dbeb22a14ed90ea4739de4b9827e81`。23ソースの通常パッチを、最終の完全アセットへ指定順に適用して照合。Lua 5.3/5.4で各5種類の元ゲーム/FUの成長と、FU独自個体の餌ID・数量による分岐を計26ケース実行しました。APIは制御した代替であり、実ゲームの全経路・描画の確認ではありません。

翻訳・コード・生成物・監査122,868行・台帳は不変、新規意味承認0件。読み取りと記録だけのため単体テストは再実行せず、既存の本体310テスト・FU144テストのコードSHAを照合します。原調査16欄、原文不在16画像、FU保留・未抽出などの調査は継続します。新しいゲーム起動・全FUビルド・PAK生成・CI・公開は行っていません。

ローカル証拠は `.local/translation-audit-20261128/` の `japanese-fluffalo-evolution-context-r485.json`、`japanese-fluffalo-growth-sources-r485.json`、`japanese-fluffalo-r485-runtime-verification.json` と `checkpoint-consistency-r485-precommit.json`。現在の生成ステージと監査・台帳はr484のままです。
