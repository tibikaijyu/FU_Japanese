# 翻訳監査後の配布

`v0.3.0-public.1` は最終監査済みの `mods/FU_Japanese` と任意フォントを、 `source/tools/package_audited_release.py` で梱包する。従来の限定修復版の検証レポートは履歴であり、今回の全FU再ビルド合格証拠として流用しない。

```powershell
python source/tools/package_audited_release.py --plan docs/releases/release-plan-v0.3.0-public.1.json --stage fu=mods/FU_Japanese --stage font=optional/FU_Japanese_Font --output dist/v0.3.0-public.1/candidates/<新しいbuild-id> --pak-tools-dir <Starbound/win32>
```

主MOD14,527ファイル、任意フォント5ファイルのハッシュを `docs/reports/v0.3.0-public.1/audited-input-*.json` へ固定した。最終監査のUTF-8入力14,526ファイルも再照合している。配布用の主MOD版のみ計画で上書きし、作業用の監査済みフォルダは変更しない。

入力・説明書・公式ツールのハッシュ、全PAKの公式往復照合が必須である。相対パスと通常バイト、JSONの値と型を比較する。失敗したときはZIPを生成しない。ZIPの収録物とチェックサムも明示リストへ照合する。出典・ライセンスはPAK外にもコピーし、参照先を `LICENSES/` に揃えた専用の配布文書を固定している。

添付するのは今回の `generation-report.json` の `upload_allowlist` にあるPAK導入ZIPだけである。チェックサム・検証レポートは保存用のsidecarであり、旧distの一括添付をしない。公開記録は生成記録とは別に保存する。旧public.5の実機確認は今回へ流用せず、Pre-releaseとする。上流ResearchTreeの全体差分を含む全FU再ビルドと、実ゲームの検証は行っていない。
