# Frackin' Universe 日本語化MOD

> [!IMPORTANT]
> このMODは、生成AI（ChatGPTなど）を用いて実装しています。翻訳の確認・補完にも生成AIを使用しており、コードや訳文に誤り・不具合が含まれる可能性があります。

Starboundの大型MOD **Frackin' Universe（FU）6.5.8** 向けの非公式日本語化です。MODの版は **0.2.4-fu6.5.8**、最新の配布は **0.2.4-public.5** の修復版です。日本語の狂気文字演出のUTF-8分断を修正しました。実機未確認のPre-releaseであり、性能最適化は行っていません。

アイテム、研究、クエスト、会話、ガイド、種族情報などを日本語化します。FuguMTによる機械翻訳を基礎に、用語や表示文を個別に補完しています。変更範囲と残る本体差分・他MODとの競合は [今回のReleaseノート](docs/releases/v0.2.4-public.5.md) を参照してください。

## 導入

Starbound本体、FU 6.5.8、日本語を表示できるフォントが必要です。このリポジトリにはゲーム本体とFU本体を含めていません。

1. [v0.2.4-public.5のPre-release](https://github.com/tibikaijyu/FU_Japanese/releases/tag/v0.2.4-public.5) から `FU_Japanese_0.2.4-public.5-pak.2-install.zip` を取得して展開してください。Release本文のSHA-256と照合してください。導入用ZIPはPAK版1種類です。
2. Starboundを完全に終了します。
3. 更新時は旧版の `Starbound/mods/FU_Japanese` フォルダと `Starbound/mods/FU_Japanese.pak` をmodsの外へ移動します。
4. ZIP内の `mods/FU_Japanese.pak` を `Starbound/mods` へコピーします。
5. すでに使っている日本語フォントMODはそのまま使用してください。日本語が四角になる環境では、ZIP内の `optional/FU_Japanese_Font.pak` を追加できます。

正しい配置は `Starbound/mods/FU_Japanese.pak` です。展開した外側のフォルダや `source` をゲームへコピーする必要はありません。導入にPythonやpak化は不要です。詳細は [限定修復版の導入手順](docs/limited-repair/INSTALL_JA_public5.md) にあります。

## 収録内容

| パス | 内容 |
| --- | --- |
| `mods/FU_Japanese/` | Git上の開発用MODソース。配布ZIPには入らず、公式packerで `mods/FU_Japanese.pak` にします |
| `optional/FU_Japanese_Font/` | Git上の任意フォントソース。ZIPでは独立した `optional/FU_Japanese_Font.pak` として収録 |
| `docs/` | 導入・開発手順、互換性の説明、翻訳・検証資料。[文書一覧](docs/README.md) |
| `source/source/` | 翻訳カタログ、用語集、手動補完データ |
| `source/tools/` | 抽出、ビルド、検査ツール |
| `source/compat/`・`source/tests/` | 互換処理、固定した原文フィクスチャ、回帰検査 |
| `source/reports/` | 既存の検査記録。過去版の記録を含む |
| `SHA256SUMS.txt` | このリポジトリの公開対象ファイルのSHA-256 |

調査用の `source/reports/scope/`、実行ログ、ローカルの開発資料はGitの対象外です。Gitリポジトリが開発用ソースの配布先です。今回のZIPは `mods/FU_Japanese.pak`、任意フォントPAK、導入説明、ライセンス資料を収録します。リリース識別子は `0.2.4-public.5`、PAK識別子は `0.2.4-public.5-pak.2` です。フォルダ版・ソースZIPはリリースに含めません。

## 開発・検査

GitとPython 3.11以降を用意し、リポジトリのルートで実行します。公開ファイルの検査には追加のPythonパッケージは不要です。

```sh
python source/tools/check_public_repo.py --release-profile particle-repair
```

公開対象のファイル名・容量、典型的な認証情報のパターン、JSON構文、SHA-256、既存のMODハッシュ、キャラクター名生成用の空パッチを検査します。ゲームの起動、全翻訳の品質、秘密情報の完全な検出を保証する検査ではありません。

再ビルドには `source/requirements-build.txt` の依存パッケージと、基準コミット `17868d86c9bb7bc00f92038fb78b48cebd1b41b8` のFUソースが別途必要です。[開発・再生成手順](docs/BUILDING.md)と[翻訳修正の案内](CONTRIBUTING.md)を参照してください。通常の再ビルドで機械翻訳モデルを再実行する必要はありません。

開発中のLua表示の改訳は `source/source/lua_literal_semantic_review.json` が正本です。対象の全呼出し元と元・生成ファイルのSHAを固定し、`source/tools/lua_literal_semantic_review.py` で辞書と生成Luaを一緒に照合します。通常のLua生成とcurated辞書の再生成もこの正本を適用します。公開版のチェックサムや過去の動作確認は、これらの開発中の修正を検証した記録ではありません。

通常の文章の修正は `source/source/manual_semantic_review.json` と生成カタログ・パッチへ反映します。[調理台の説明2欄](docs/translation-kitchen-2026-12-03.md)では、道具の数量を示す表現を「束」とした訳を直し、旧生成物からの意味補正でも修正後の内容を再現することを確認しました。

[プロテオンの通貨・研究表示](docs/translation-protheon-2026-12-04.md)は、同じIDの2欄をガイド・物語などの既存表記へそろえました。これは開発中の修正で、公開済みの配布物を更新したものではありません。

[意味補正の再適用](docs/translation-semantic-guard-fields-2026-12-04.md)では、同じ英文を複数の欄が使っていても、各アセット・出力位置の原文ガードを個別に確認します。実MODの34,154位置を検証し、翻訳や生成物を変えずに検査を強化しました。

動的表示用の `fujp/lua_display.config` は、`source/source/lua_dynamic_translations.json` と、現在の翻訳カタログ内のペット状態文から生成します。辞書だけを作り直すには `source/tools/lua_localization.py dictionary --project source --output <新規出力先> --report <新規レポート>` を使います。生成元を修正した後も、実際の辞書へ反映されたかを照合してください。

配布リリースはPAK版だけです。Windows版Starboundの公式 `asset_packer.exe` と `asset_unpacker.exe` が必要です。生成には [PAK配布手順](docs/PAK_DISTRIBUTION.md) を使い、`release-artifacts-0.2.4-public.5.json` の `upload_allowlist` にあるZIPだけを公開します。ソースはGitリポジトリで提供し、フォルダ版ZIP・source ZIPは添付しません。[限定修復用のCI・証跡](docs/limited-repair/REPOSITORY_CHECKS.md) は、過去版の全体検証記録と分けて管理します。

[フラッファロー類の餌説明](docs/translation-fluffalo-authored-source-2026-12-04.md)は、6個体の説明・名前12欄と成長経路を照合しました。訳は英文の意味に合うため保持し、餌で種類が変わるという原文と実装の不一致を別に記録しています。

[現在の23ソースとの全体照合](docs/translation-current-source-survey-2026-12-04.md)では、既存カタログの62,894位置を調べ、61,477位置が既存の全文審査と完全一致しました。改行差・原文不在・既知の保留などを分け、続く[武器説明8欄の修正](docs/translation-weapon-crlf-guards-2026-12-04.md)でCRLFの完全一致ガードを補いました。

[現在値の証拠と非現行位置の整理](docs/translation-current-source-qualification-2026-12-04.md)では、改行差1,246位置と材料名4欄を既存の全文証拠・再読へ結び付け、現行対象がない138位置を別枠にしました。訳文を変えず、再確認を続ける位置は29です。

[旧Quickstartと場所名の全文確認](docs/translation-quickstart-2026-12-04.md)で7組・11使用先を再読し、旧案内6欄を修正しました。現在の構成では旧クエストの完全定義がないため、非現行として区別しています。

[呼称と状態名の再確認](docs/translation-sefton-thorns-2026-12-04.md)で、Seftonの3組・13使用先と現在表示の「トゲ」を確認し、現訳を保持しました。FUの全文審査の保留は10組、現行位置の再確認キューは12です。

[原文の不備を踏まえた訳文修正](docs/translation-source-typos-2026-12-04.md)で、6組・8欄を修正しました。原文の欠落を文脈で補った箇所は、編集上の解釈として理由を記録しています。

[長い種族説明の全文確認](docs/translation-long-species-2026-12-04.md)で3組・6使用先を確認し、武器のエネルギー増加と食べ物への免疫を明確にしました。原文にない能力名や、未確認の実機動作は補っていません。

[食堂の台詞の修正](docs/translation-fastfood-2026-12-04.md)で、既存のFU監査データ42,250組・66,215使用先の全文確認が一巡しました。現在のパス差3位置や動的・未抽出の表示形式は、引き続き調査します。

[パスの大小文字3位置の照合](docs/translation-casefold-2026-12-04.md)では、参照実装の規則に合わせた静的モデルで既存訳を保持しました。FU通常JSONの62,894位置は、モデル上の確認済み62,756位置と非現行138位置に整理しています。導入エンジンの実行確認とは区別しています。

[原文とは別内容だった雑談2件](docs/translation-quote-retention-2026-12-04.md)は、創作文への差し替えを外して元の英語を保持しました。ほかの翻訳・台詞はそのままで、144テストと現在のソースの合成を確認しています。

## 出典・ライセンス

- 原作：Sayterおよび [Frackin' Universeの貢献者](https://github.com/sayterdarkwynd/FrackinUniverse)。公式Steamページは [こちら](https://steamcommunity.com/sharedfiles/filedetails/?id=729480149) です。
- 翻訳・改変アセット：既存の配布表記に従いCC BY 4.0。詳細は [ライセンス案内](LICENSE.md) と [帰属表示](mods/FU_Japanese/ATTRIBUTION.txt) を参照してください。
- 任意フォント：PixelMplus（itouhiro / M+ FONTS PROJECT）、M+ FONT LICENSE。
- 独立したPythonコード：MIT。埋め込まれたFU由来の原文・翻訳データは別扱いです。[適用範囲](LICENSE.md)を参照してください。
- 機械翻訳モデル：FuguMT（S-Taka）、CTranslate2変換（jkawamoto）。モデル重みは同梱していません。[モデルの出典とライセンス](source/machine_translation/README.md) を参照してください。

翻訳はFuguMTを基礎とし、ChatGPTによる確認・補完を行っています。人手で全文を校正済みという意味ではありません。第三者の出典は [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) にまとめています。

本MODはFU原作者・Chucklefishによる制作・承認を受けたものではありません。
