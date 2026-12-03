# 武器説明8欄の改行差による日本語化漏れを修復

2026年12月4日。[全体照合](translation-current-source-survey-2026-12-04.md)で見つけた武器説明8欄は、現在の原文がCRLF、カタログの原文がLFで、既存の条件に一致していませんでした。原文・アセット・表示位置を個別に照合し、審査済みの日本語へ置換する完全一致ガードを追加しました。

対象は `ancientbroadsword`、`ancientquarterstaff`、`curvestaff`、`lavaspear`、`fustingergun`、`mobiuspistol`、`mobiusrifle`、`mobiusrailgun` の `/description` です。既存のLF用ガードと日本語訳は保持し、英語原文や武器の挙動を変更していません。[全対象と入力・出力SHA](../source/source/weapon_crlf_guard_repair_r488.json)

`native_source_variants.json` は既存1,220件を同じ順序・内容で保持し、CRLF8件だけを追加した1,228件（LF/CRLF1,224・ASCII大文字小文字4）です。通常の意味補正処理で8パッチへ各1組を追加し、以前の全ガードを保持。改行を無差別に正規化する処理は追加していません。参照する日本語は従来どおり手動審査データが正本です。

生成MOD14,527ファイルは8変更・14,519保持、追加・削除0。144テスト、審査データの不正4例、対象原文を変更する8例の拒否確認が成功しました。8欄すべてでCRLFに既存訳が適用され、従来のLFでも同じ訳が使われます。表示以外の全値・型・配列を逆置換で照合し、適用済みの再実行は変更0件でした。通常補正の23,434原文・34,154カタログ位置の検査も通っています。

現在の23ソースを全体再合成し、62,894位置中、変更は対象の説明8欄だけ。他62,886位置の値と分類、他14,321アセットの入力記録は保持しました。静的値が英語の対象8欄は0となり、これらは既存全文証拠との改行差の分類へ移りました。そのため再確認候補の合計は1,417のままですが、内訳は改行差1,246・英文位置なし141・訳文差/既存部分26・原文差4です。この件数を誤訳数とはしません。

手動審査の訳文・翻訳カタログ・監査122,917行・台帳は全バイト保持、新規意味承認0件。現在の本体40,279/40,291組、FU42,230/42,250組、RPG3,398/3,398組は変わりません。本体・クエスト・表示補正のステージも保持しています。原調査12欄、原文不在16画像、残るFUのソース照合・未抽出などは継続。ゲームでの表示・動作、全FUビルド・PAK生成・CI・公開は行っていません。

ローカル証拠は `.local/translation-audit-20261128/` の `fu-weapon-crlf-plan-r488.json`、`fu-weapon-crlf-independent-verification-r488.json`、`fu-weapon-crlf-applied-r488.json`、`fu-weapon-crlf-tests-r488.json`、`fu-weapon-crlf-post-source-verification-r488.json`。再照合は `fu-current-source-survey-r488/`、サマリーSHA `64a433f8a1453384fb9911ec0cbccb7a9ac96023d640586fc2a4562917fc3fe8`。再監査は `checkpoint-r488-weapon-guards/corpus.jsonl`、SHA `dbe77a46248671870911d991d4a3deedb1972fe388be2df8f6f4c875c86dbb52`。各過去の照合結果・配布物は書き換えていません。
