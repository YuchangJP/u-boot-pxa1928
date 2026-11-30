# TAB-A02-SD 純正 U-Boot 復元ノート（ブランチ `a02sd`）

対象リポジトリ: `YuchangJP/u-boot-pxa1928`
対象ブランチ: `a02sd`（`master` の `0424765` から分岐。`master` / `br2-*` は変更していません）
作成日: 2026-11-30

---

## 0. まとめ

- TAB-A02-SD（SANYO Techno Solutions Tottori / Marvell PXA1928）の純正 U-Boot
  バイナリを C ソースへ復元するための専用ターゲット `pxa1928_a02sd` を追加しました。
- 純正が持つ fastboot（＋sparse 書き込み）、SD カードブート、MA01 デバッグ
  コマンド、プロダクト（USB/UART 診断）モード、A02 リカバリキーを復元しました。
- 2019 年 BR2/BS ソースが埋め込んでいた巨大なロゴ配列（純正に存在しない 4 種）を
  外し、`.text` を純正 317,328 B に対し **318,280 B（+952 B、+0.3%）** まで寄せました。
- 純正 `.text` のうち **306,316 B（96.5%）** が、ビルドした関数と対応付けられます
  （復元前の `ma03` 既定は 288,620 B / 91.0%）。
- 個別ブロックでは、SD カード検出・MA01 2gbtest・診断モードが **マスク一致 100%**、
  SD ブートの `misc_init_r` ブロックが **97.3%**（448 B）です。

---

## 1. 対象の同定

| 項目 | 値 |
| --- | --- |
| 入力 | `uboot_a02sd_stock (コピー)-f951da17d00d4f3fa47073b72cc731ef.bin` |
| サイズ | 1,048,576 B（U-Boot パーティション 1 MiB のダンプ） |
| 有効長 | **530,856 B**（以降は 0x00 埋め） |
| SHA-256 | `7d02ad691f6d1d5963b5837ae48ab1cbaf8b081147c562e0c3af96e4f36ef7cc` |
| 形式 | 生 `u-boot.bin`（ロードベース `0x09000000`、OBMI/TIM ヘッダなし） |
| バナー | `U-Boot 2014.01 (May 12 2016 - 14:50:17)` / `Marvell-PXA1928 Platform` |
| コンパイラ | `aarch64-linux-android-gcc (GCC) 4.9.x-google 20140827 (prerelease)` |
| リンカ | `GNU ld (GNU Binutils) 2.24` |

セクション構成（実測）:

| 領域 | 開始 | サイズ |
| --- | ---: | ---: |
| `.text` | 0x000000 | 317,328 B |
| `.rodata` | 0x04D790 | 152,816 B |
| `.data` + `.got` + `.u_boot_list` | 0x072C80 | 29,632 B |
| `.rela.dyn`（R_AARCH64_RELATIVE 1,295 件） | 0x07A040 | 31,080 B |

`.text` 末尾は 0x04D790（直後が `ANDROID_BATTERY_LANDSCAPE` の BMP ヘッダ）。
純正は同じ BSP 系列の 2016 年ソースでビルドされており、共通部分は同一コンパイラに
よって命令列まで一致します。

---

## 2. 追加したターゲット

`boards.cfg` に 1 行追加（既存の ma03/ma04 の行はそのまま）:

```
Active  arm  armv8  pxa1928  Marvell  pxa1928_ma03  pxa1928_a02sd  pxa1928_a02sd:TZ_HYPERVISOR
```

- ボードディレクトリは `board/Marvell/pxa1928_ma03` を共用
- 設定ヘッダは `include/configs/pxa1928_a02sd.h`（ma03 の内容を基に、A02SD 用の差分だけを追加）
- ボード側の差分はすべて `CONFIG_A02SD` で囲み、**ma03/ma04 のビルド結果は変えていません**

`include/configs/pxa1928_a02sd.h` の主な差分:

| 定義 | 内容 |
| --- | --- |
| `CONFIG_A02SD` | A02SD 専用コードの有効化 |
| `CONFIG_CMD_FASTBOOT` | 純正は fastboot 有効（`f_fastboot.c`, `Flashing Sparse Image`） |
| `CONFIG_FASTBOOT_FLASH` / `_MMC_DEV 0` | `cb_flash` / `cb_erase` を復元 |

---

## 3. 復元した内容と根拠

以下、アドレスはすべてイメージ先頭からのオフセット（VA は +0x09000000）。

### 3.1 SD カード検出 `is_found_bootable_sdcard()` / `is_boot_from_sdcard()`

`include/mv_boot.h` には元の Marvell ソースの宣言
`int is_boot_from_sdcard(void);` が残っているのに、`board/Marvell/common/mv_boot.c`
には実装がありませんでした（Benesse 向けに削除された状態）。純正には次の 2 関数があり、
`0x4098` の関数は `mv_boot.c` の `is_found_bootable_sdcard()`（未使用のまま残っていた）
と命令列が一致します。

- `0x004098 is_found_bootable_sdcard()` — OBM の TIM を見て SD 起動なら 1、
  SD カードが挿さっていれば 2 を返す。既存実装をそのまま使用。
  純正では**インライン化されず独立関数**として残るため、A02SD では `noinline` を付けました。
- `0x004290 is_boot_from_sdcard()` — 結果を `static int ret = -1` にキャッシュし、
  `1` なら真、`2` なら `sdboot_key_detect()`（GPIO162、アクティブ Low）も見て真。
  純正の分岐構造（同じ関数を 2 回呼ぶ形）まで合わせています。

検証（マスク一致 / 完全一致）:

| 関数 | サイズ | マスク一致 | 完全一致 |
| --- | ---: | ---: | ---: |
| `is_found_bootable_sdcard` | 236 B | **100.0%** | 83.1% |
| `is_boot_from_sdcard` | 92 B | 82.6% | 60.9% |

`is_boot_from_sdcard` の差分は静的変数の BSS オフセット（`#0xcf0` → `#0x6f0`）のみです。

### 3.2 SD ブート時の MMC デバイス

`0x00AA94 get_mmc_boot_dev()` は `is_boot_from_sdcard()` が真なら `"mmc dev 1"`、
偽なら `"mmc dev 0 0"` を返します（純正に両文字列あり）。
ボード側の `get_mmc_boot_dev()` を A02SD のみこの形に変更。

| 関数 | サイズ | マスク一致 |
| --- | ---: | ---: |
| `get_mmc_boot_dev` | 44 B | **100.0%** |

### 3.3 `misc_init_r()` の SD ブートブロック

純正 `0x00C0C0`〜`0x00C284`（448 B）に、SD 起動時の bootargs 処理があります。

```
if (is_boot_from_sdcard()) {
        printf("boot from SD card\n");
        bootargs から androidboot.mode= を除去し " androidboot.mode=sdcard" を追加
        bootargs から kpp= を除去し、環境変数 kpp があれば " kpp=%s" を追加
}
```

`remove_cmdline_param()` がインライン展開されたループまで含めて一致します。

| ブロック | サイズ | マスク一致 | 完全一致 |
| --- | ---: | ---: | ---: |
| SD ブート（`misc_init_r` 内） | 448 B | **97.3%** | 72.3% |

差分は文字列テーブルのアドレス（`bootargs` の位置など）によるものです。

### 3.4 `do_mrvlboot()` の署名チェック省略

純正 `0x004598` と `0x0046A4` で `is_boot_from_sdcard()` を呼び、真なら
カーネル／ramdisk の MD5/RSA 署名チェックを飛ばします（SD カード上のイメージは
署名されていないため）。`board/Marvell/common/mv_boot.c` の該当 2 箇所を
`if (!is_boot_from_sdcard()) { ... }` で囲みました。

`do_mrvlboot` の関数一致は復元前 47〜50% → **77.1%**（マスク）に改善。

### 3.5 A02 リカバリキーと `board_init()`

純正 `0x00A558` で `mov w0, #0xa0; bl gpio_direction_input` → **リカバリキーは GPIO160**
（`#define A02` 相当）。ma03 の既定は GPIO189 です。A02SD では `#define A02` を有効化。

また純正 `board_init()` には `turn_off_backlight()` の呼び出しがありません
(0xA558 の直前はキー GPIO 設定のみ)。A02SD ではこの 1 呼び出しを外しました。
この修正で `board_init` の相違は、グローバル変数のオフセット（BSS 配置差）8 箇所のみに
なりました（マスク一致 93.3%、差分はすべて `ldr/str [xN, #imm]` の即値）。

### 3.6 MA01 デバッグコマンド

純正のコマンドテーブル:

- `0x0079790`: `ma01`（maxargs 2, repeatable 1, usage `MA01 debug commands`）
- `0x0073898` / `0x00738C8` / `0x00738F8`: サブコマンド `vx5init` / `2gbtest` / `chgmode`

ハンドラを逆アセンブルして C に戻しました（`pxa1928_ma01.c` 末尾、`CONFIG_A02SD`）。

- `do_ma01()`: `find_cmd_tbl(argv[1], ma01_sub_cmds, 3)` → サブコマンドへ委譲
- `do_ma01_2gbtest()`: 0x40000000〜0x80000000（上位 1 GB）を 10 パターンで
  書き込み・読み出し比較。パターン表は純正 `0x00658A0` の 10 ワード
  （`0x00000000, 0xffffffff, 0x55555555, ... , 0xaaaa5555`）と同一。
  文字列は `TEST %2d: 0x%08x` / `write: 0x%08x / read: 0x%08x` / `FAILED` / `SUCCESS`
- `do_ma01_chgmode()`: bootargs の `androidboot.mode=` を消して
  ` androidboot.mode=charger` を追加
- `do_vx5init()`: DSI リセット → `vx5b1d_reset()` → `vx5b1d_init()` →
  DSI 初期化 → バックライト点灯。※ 2016 年版 `vx5b1d.c` は 2019 年版と実装が
  異なるため、この関数は意味単位の復元（後述の残差参照）

| 関数 | サイズ | マスク一致 | 完全一致 |
| --- | ---: | ---: | ---: |
| `do_ma01_2gbtest` | 172 B | **100.0%** | 69.8% |

### 3.7 プロダクト（USB/UART 診断）モード

2019 年ソースでは `misc_init_r()` 内の `#if 0` で無効化されていた
「adb reboot product」ブロック（`PD_MAGIC_NUM` で `androidboot.bsp=1/2` を設定し、
`show_debugmode_logo()` を表示）を A02SD で有効化しました。純正には
` androidboot.bsp=2`、` androidboot.console=ttyS0 androidboot.bsp=1`、
`[reboot product] product usb mode %d` の文字列と対応するコードがあります。

| ブロック | サイズ | マスク一致 | 完全一致 |
| --- | ---: | ---: | ---: |
| プロダクト/診断モード周辺 | 896 B | **100.0%** | 84.8% |

### 3.8 埋め込みロゴ

純正が `.rodata` に持つ画像は **`ANDROID_BATTERY_LANDSCAPE`（23,408 B）だけ**です。
旧方式のロゴは gzip 圧縮で埋め込まれており、次の 3 ブロックを確認しました。

| 位置 | 圧縮長 | 展開後 | 内容 |
| --- | ---: | ---: | --- |
| 0x062280 | 3,364 B | 45,878 B | （BMP, ファイル名なし） |
| 0x062FB0 | 2,030 B | 93,774 B | `log1.bmp` |
| 0x0637A0 | 2,028 B | 95,458 B | `log.bmp` |

2019 年ソースの `INSERT_AC_*` / `ANDROID_BATTERY_PORTRAIT` / `RECOVERY_*` /
`POWERED_BY_*` は純正に存在しないため、A02SD では取り込みません
（約 208 KB の削減）。`show_logo()` は純正が埋め込む
`ANDROID_BATTERY_LANDSCAPE` を全種別のフォールバックとして使います。

---

## 4. ビルド手順

純正と同じツールチェーン（AOSP prebuilt `a7bb6f39…`, GCC 4.9 20140827 / ld 2.24）で
クリーンビルドします。

```sh
git checkout a02sd
make pxa1928_a02sd_config

# CROSS_COMPILE は AOSP prebuilt の aarch64-linux-android-4.9 を指定
make -j8 CROSS_COMPILE=/path/to/aarch64-linux-android-4.9/bin/aarch64-linux-android-
```

ホスト側には `gcc`（ホスト C コンパイラ）、`make`、`awk` が必要です。
生成物は `u-boot.bin`（raw, ロードベース 0x09000000）。

比較（本リポジトリ同梱ツール）:

```sh
python3 tools/a02sd_compare.py stock.bin u-boot.bin System.map result.json
```

---

## 5. 実測値（同一ツールチェーン・同一比較スクリプト）

### 5.1 サイズ

| ビルド | イメージ | `.text` | `.rodata` | 備考 |
| --- | ---: | ---: | ---: | --- |
| 純正 stock | 530,856 | 317,328 | 152,816 | — |
| `ma03` 既定（復元前） | 651,384 | 302,464 | 289,995 | BR2/BS 用ロゴ 4 種入り |
| `a02sd` ベース（fastboot のみ寄せた状態） | 670,312 | 316,096 | — | ロゴ 4 種のまま |
| **`a02sd` 復元後** | **469,784** | **318,280** | **89,607** | 純正との差 +952 B（text） |

`.text` は純正 +952 B（+0.3%）。イメージ全体では −61,072 B ですが、これは
`.rodata` の差（−63,209 B）によるもので、文字列の総量はほぼ同じです
（純正 49,309 B / 復元後 49,047 B）。

### 5.2 関数一致（`tools/a02sd_compare.py`）

| ビルド | 全関数マスク一致 | 完全一致 | 純正 `.text` カバー |
| --- | ---: | ---: | ---: |
| `ma03` 既定 | 96.82% | 85.43% | 288,620 B（91.0%） |
| `a02sd` ベース | 96.75% | 85.98% | 301,240 B（94.9%） |
| **`a02sd` 復元後** | **96.05%** | **85.13%** | **306,316 B（96.5%）** |

- マスク一致は PC 相対即値と、ADRP 直後の ADD 即値（リテラルアドレス生成）を
  マスクした値。完全一致は 32 bit ワードの完全一致。
- 復元後で全体平均がわずかに下がるのは、復元した `misc_init_r` が大きくなり、
  その関数全体が 1 単位として分母に入るためです。純正コードをどれだけ説明できたかは
  **カバー率（96.5%）** で見るのが適切です。

### 5.3 文字列

| ビルド | 文字列数 | 純正と共通 | 純正のみ |
| --- | ---: | ---: | ---: |
| `ma03` 既定 | 3,003 | 2,780（88.6%） | 163 |
| `a02sd` ベース | 3,169 | 2,932（93.4%） | 44 |
| **`a02sd` 復元後** | 3,039 | **2,985（95.1%）** | 14（意味のあるもの） |

復元後に残る純正固有の意味のある文字列は、`add_charger_cmdline` 系の
`%s: getenv()` など、`bootdelay=3`、`powered_by_android_portrait.bmp`、
`type %d soc %d%%`、バナー日時 `U-Boot 2014.01 (May 12 2016 - 14:50:17)` 程度です。

### 5.4 リロケーション（R_AARCH64_RELATIVE）

| イメージ | 件数 |
| --- | ---: |
| 純正 | 1,295 |
| `ma03` 既定 | 1,225 |
| `a02sd` ベース | 1,289 |
| **`a02sd` 復元後** | **1,305**（+10） |

### 5.5 ブロック単位（手動逆アセンブル照合）

| ブロック | サイズ | マスク一致 | 完全一致 |
| --- | ---: | ---: | ---: |
| `is_found_bootable_sdcard` | 236 B | 100.0% | 83.1% |
| `get_mmc_boot_dev`（SD 判定込み） | 44 B | 100.0% | 54.5% |
| `do_ma01_2gbtest` | 172 B | 100.0% | 69.8% |
| プロダクト/診断モード周辺 | 896 B | 100.0% | 84.8% |
| SD ブート（`misc_init_r` 内） | 448 B | 97.3% | 72.3% |
| `board_init` | 480 B | 93.3% | 48.3% |

### 5.6 再現性の確認

- `origin/a02sd` を新規クローンし、同じツールチェーンでクリーンビルド:
  `u-boot.bin` 469,784 B、`System.map` はローカルのクリーンビルドと完全一致。
  バイナリ差は **2 バイトのみ**（0x562CB〜、バナー内のビルド時刻文字列）。
- 同じブランチで `pxa1928_ma03_config` をビルド: 651,384 B、シンボル配置
  1,167 件が復元前の ma03 と完全一致（`CONFIG_A02SD` のガードが効いていることの確認）。

---

## 6. 残る未一致箇所

1. **`vx5b1d.c`（パネル/DSI ドライバ）の世代差**
   純正 `vx5b1d_pwm_ctrl`（0x00CAC8）と 2019 年版は処理が異なり、
   2019 年版には離散/パネル種別フラグ（`pxa1928_discrete` 等）による分岐が追加されています。
   純正の 2016 年版ソースがないため、`vx5init` は意味単位の復元にとどめています。
2. **`misc_init_r()` の残り**
   `add_charger_cmdline()` は 2019 年ソースで `#if 0` のままです。純正は
   `misc_init_r()` 内にインライン展開して呼んでおり（文字列
   `add_charger_cmdline`, `%s: getenv()` 等が残る）、充電器モードの分岐全体の
   復元は今後の課題です。
3. **`.rodata` の非文字列データ（約 63 KB）**
   純正 `.rodata` 152,816 B に対し復元後 89,607 B。文字列量はほぼ同じなので、
   差の大半は純正だけが持つバイナリテーブル/画像データです。gzip ロゴ 3 個
   （計 7,422 B 圧縮）は原画像がないため再現していません。
4. **バナー日時**
   `U-Boot 2014.01 (May 12 2016 - 14:50:17)` はビルド日時由来のため、
   ソースからは再現していません（`-g<commit>` サフィックスも同様）。
5. **未対応の純正 `.text` 約 11 KB（3.5%）**
   上記 1〜2 と、純正固有の細かな分岐（`bootdelay=3` など）です。

---

## 7. 注意

本ビルドは純正バイナリとの一致度を測るためのもので、実機書き込み用ではありません。
書き込み前に、U-Boot パーティション（`0x3F00000`, 1 MiB）のレイアウト、OBMI/TIM の
認証・パッケージング、復旧経路（SD ブート / fastboot）を必ず確認してください。
