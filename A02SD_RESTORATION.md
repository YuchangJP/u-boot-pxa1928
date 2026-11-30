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
  外し、`.text` を純正 317,328 B に対し **317,328 B（完全一致）** まで寄せました。
  `.rodata` は純正 152,816 B に対し **152,776 B（−40 B）** です。
- 純正 `.text` のうち **311,332 B（98.1%）** が、ビルドした関数と対応付けられます
  （復元前の `ma03` 既定は 288,620 B / 91.0%）。全関数マスク一致は **97.54%**、
  完全一致は **90.60%** です。
- 第 2 弾（2026-11-30）で、充電フロー全体（`misc_init_r` 冒頭＋
  `wait_battery_charge` の SOC ポーリング）、`add_charger_cmdline()` の呼び出し、
  `vx5b1d` の 2016 年版 init/PWM/VEE、PMIC 電圧初期化、DSI の `en` 引数なし
  シグネチャとパネル ID 検出経路を復元しました（§3.9〜§3.12）。
- 第 3 弾（2026-11-30）では実機投入を前提に残差分を全件監査し、実機能差分
  11 件（OBM パラメータ参照、SD ブート分岐、パネル単一バリアント化、
  RSA 公開鍵、`bootdelay`、CORE_BUSY ストア等）を修正しました（§3.13）。
  監査で等価と確認できた関数（`show_logo`、`i2c_reset`、
  `video_display_bitmap` 等）には手を入れていません。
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

### 3.8 埋め込みロゴと `show_logo()`

純正の `.rodata` 先頭には、横向きロゴが **3 個だけ**、次の順序・内容で
埋め込まれています（いずれも実機バイナリから実測）。

| 位置（file offset） | サイズ | 内容 | 2019 ツリー配列との関係 |
| --- | ---: | --- | --- |
| 0x4D790 | 23,398 B | 電池 BMP（`show_logo(1)`） | `ANDROID_BATTERY_LANDSCAPE` と完全一致 |
| 0x533E0 | 61,078 B | AC 接続 BMP（`show_logo(2)`） | `INSERT_AC_LANDSCAPE` と同サイズだが画像リビジョンが異なる |
| 0x62280 | 3,364 B | powered-by-android（gzip、展開後 45,878 B の BMP、`show_logo(0)`） | `POWERED_BY_ANDROID_LANDSCAPE`（3,703 B）とは別物 |

このため A02SD では、電池 BMP はツリーのヘッダをそのまま使い、残り 2 個は
純正バイナリから抽出したバイト列を `insert_ac_landscape_a02sd.h` /
`android_logo_landscape_a02sd.h` として取り込みます（ビルド後のイメージ内で
3 個ともバイト一致を確認済み）。縦向き各種と `RECOVERY_*` は純正に存在しない
ため取り込みません。

`show_logo()` は純正では引数 `type`（0/1/2）だけで上記 3 ロゴを切り替えます
（横向き判定はしません）。A02SD 側もその形に合わせました。末尾の
bootargs の getenv/setenv ラウンドトリップは 2019 年ソースにもあり、共通です。

なお `.rodata` には上記とは別に gzip ロゴが 2 個（0x62FB0: `log1.bmp`
2,030 B、0x637A0: `log.bmp` 2,028 B）ありますが、`show_logo()` からは
参照されません（§6 参照）。

### 3.9 充電フロー（`misc_init_r()` 冒頭と `wait_battery_charge()`）

純正では充電フロー全体が `misc_init_r()`（0xB0FC、4,528 B）の冒頭に
インライン展開されています。2019 年ソースとの主な差異と復元内容は次の通りです。

- 第 1 段階（充電器タイプ待ち）は 2019 年の `wait_battery_charge()` とほぼ
  同じですが、キー押下フラグは大域 `fastboot` ではなく局所変数です。
- 第 2 段階は **2019 年で丸ごと削除されていた SOC ポーリングループ** です。
  ボードバージョン 1（またはキー押下）のときだけ入り、100 ms 周期で
  燃料計を更新し、10 回ごとに充電器タイプと SOC を再判定、100 回ごとに
  `type %d soc %d%%` を表示、充電器が抜かれれば電源断、30 回でバックライトを
  消し、PMIC レジスタ 1 の bit 0 で再点灯します。A02SD 版として完全な形で
  復元し、純正に倣って `always_inline` で `misc_init_r()` に展開します。
- バージョン 1 以外で SOC がガード値以下なら、ロゴ表示の後に電源断します。
- `get_board_version()` は純正では **GPIO 116/117 の 2 本だけ** を読み、
  (1, 0) に駆動して返します（2019 年版は 4 本＋ `revision` グローバル設定）。
  A02SD 版を分離しました（マスク一致 100%、108 B）。
- `turn_on_backlight()` は純正では `get_lcd_power()` を見ず、
  `vx5b1d_pwm_ctrl(1, 17400, 4800)` / `vx5b1d_vee_ctrl(1, 22528)` を
  固定で呼びます。A02SD 版を分離しました（マスク一致 100%）。

### 3.10 `add_charger_cmdline()` の有効化

2019 年ソースでは `add_charger_cmdline()` が定義だけ存在し、どこからも
呼ばれない死コードでした（§6 の旧記述「`#if 0`」は不正確でした）。
純正は `misc_init_r()` 内で、ボードバージョン 1 かつ（充電起動または
battery_fail）のときに、本体の bootargs 再構築より前にこれを呼び、
`androidboot.mode=charger` を付けます。A02SD の `misc_init_r()` 冒頭
ブロック（§3.9）から呼ぶ形で有効化しました。関数本体は 2019 年ソースの
既存実装が純正と一致しています。

あわせて、純正に存在しない 2019 年側の末尾追加
（`androidboot.hwrotation=` / `androidboot.lcd=` / `androidboot.revision=`）を
A02SD では無効化しました。純正は SD カード節の直後に `free` して終わります。

### 3.11 `vx5b1d` の 2016 年版（`board/Marvell/pxa1928_ma03/vx5b1d.c`）

- レジスタ読み書きヘルパ 4 本（read/write 16/32）は 2019 年版と同一でした
  （マスク一致 100%）。未対応に見えたのは比較器の関数スパン取りの問題です。
- `vx5b1d_init()` は純正では引数（landscape/power/spi/micom）を **完全に
  無視** し、`vx5b1d_reg_table` だけを使います（テーブル 48 ペアは 2019 年版と
  完全一致）。SPI/micom 用の別テーブルと `vx5b1d_spi_write()` は純正に
  存在しないため、A02SD では除外しました。復元後 156 B、マスク一致 100%。
- `vx5b1d_pwm_ctrl()` は純正では GPIO マスクが常時 `0x28000` で、disable 側に
  power 種別分岐がありません。復元後 292 B、マスク一致 100%。
- `vx5b1d_vee_ctrl()` は純正では末尾の power 種別依存の 0x434 書き込みが
  ありません。復元後 304 B、マスク一致 100%。

### 3.12 PMIC 電圧初期化と DSI

- `board_pmic_power_fixup()`（88PM860）は、DVC ループと LDO/BUCK の大半が
  2019 年版と一致しますが、次の 3 ブロックが純正にありません:
  (1) `get_lcd_power()` 条件付きの LDO12=2.5V＋LDO8=1.8V（純正は LDO12=3.3V
  無条件のみ）、(2) BUCK6=3.3V、(3) 末尾の `get_lcd_power()` 時 BUCK6=3.0V＋
  レジスタ 0x50 への `|=0x20`。A02SD では 3 ブロックとも外し、
  マスク一致 **99.4%**（720 B、純正と同サイズ）になりました。
- `dsi_set_dphy()` は純正では `phy_rcomp0` に `7 << 20` を OR しません
  （2 箇所とも）。除去後はマスク一致・完全一致とも **100%**（280 B）。
- パネル ID 検出（Sharp / OTM / FL10802 の読み取りコマンド表、ID 定数、
  探査順序）は 2019 年ソースと完全一致していました。差異は呼び出し形式で、
  純正の `mmp_disp_dsi_init()` / `dsi_set_video_panel()` /
  `panel_wxga_init_config()` は **`en` 引数を持ちません**（呼び出し側 3 箇所も
  第 2 引数を設定しません）。A02SD ではシグネチャを 1 引数にし、
  `dsi_set_video_panel()` 末尾を「無条件に LCD1 を有効化して
  `udelay(100000)`」にしました。復元後、`mmp_disp_dsi_init` 99.6%（980 B）、
  `dsi_set_video_panel` 100%（696 B）、`dsi_reset` 100%（104 B）です。
  `include/mmp_disp.h` の `dsi_panel_config` 関数ポインタ型も連動させています。

### 3.13 第 3 弾: 実機投入に向けた実機能差分の解消

第 2 弾までの残差分（マスク一致 90% 未満の関数 59 件とチェーン外の
関数群、`.rodata` 差分）を全件監査し、コード生成差・配置差と
実機能差分を切り分けました。実機能差分は次の 11 件で、いずれも
2019 年ツリーが A02SD（2016 年）から変更・削除した箇所です。
すべて `CONFIG_A02SD` ガード付きで修正し、`ma03` / `ma04` の
ビルド結果は不変です（§5.6）。

1. **`get_recovery_flag()` の OBM パラメータ参照**（`mv_boot.c`）
   ツリーでは `#if 0` で無効化されていた `booting_mode == RECOVERY_MODE`
   の判定と primary / recovery の `validation_status` 受け渡しを有効化。
   マスク一致 42% → **97%**。
2. **SD ブート分岐の復元**（`mv_boot.c` の `do_mrvlboot` / `do_dtb` /
   `image_flash_notify`）純正は冒頭で `is_boot_from_sdcard()` を見て、
   SD ブート時はリカバリフラグを抑制し、`do_mrvlboot` ではイメージ
   ベースを `BOOTIMG_EMMC_ADDR_SD`（0x04000000）に切り替えます。
   ツリーは SD 用ベースを定義だけで使っていませんでした。
   `handle_dtb` 0.72 → **0.96**、`do_dtb` 0.78 → **0.94**、
   `image_flash_notify` 0.57 → **0.97**。
3. **パネルの単一バリアント化**（`pxa1928_ma01.c`）純正 A02SD は
   横向き WXGA のみで、`handle_dtb()` は `mmp_mipi_lcd_info` を
   無条件に使い、`video_hw_init` 経路も同じです。ツリーの
   縦向き / SPI / micom の 3 分岐と、純正に存在しない
   `fdt set /panel_vx5b1d vx5b1d,spi <1>` を A02SD では除去しました。
4. **`panel_wxga_init_config()` は空関数**（同上）純正の
   `dsi_panel_config` コールバックは `ret` 1 命令のみです。ツリーの
   コールバック内 `vx5b1d_reset()` / `vx5b1d_init()` は純正になく、
   純正は `lcd_init()` と `do_vx5init` から直接呼びます（バイナリ内の
   呼び出しは 2 組のみ）。A02SD ではコールバックを空にし、`lcd_init()`
   側で `mmp_disp_init()` の前に直接初期化、失敗時は NULL を返す形に
   しました。ビルド側も呼び出し 2 組・コールバック `ret` 1 命令で
   純正と一致します。
5. **GPIO135 を駆動しない**（同上）`lcd_power_en()` の GPIO135
   （`MA01_LCD_PWR_ON`）出力は 2019 年側の追加で、純正は触りません。
6. **`ma01 vx5init` の中間ステップ**（同上）ツリーの TODO スタブ
   `lcd_power_en(0)` を純正の `show_logo(0)` に戻しました。
7. **`board_early_init_f()` の discrete MFP 配列**（同上）純正 18 ピンに
   対しツリーは 24 ピンで、GPIO114 / 115 / 195 / 196 / 197 / 135 の
   6 件が余分でした。A02SD では 18 ピンにし、マスク一致 **0.96**
   （200 B、純正と同サイズ）になりました。
8. **RSA 公開鍵**（`common/rsapubdec.c`）ブートイメージ認証に使う
   `pubkey[]` がツリー同梱鍵（2019 年製品用）のままで、純正署名の
   イメージを検証できませんでした。純正イメージから抽出した
   132 B の鍵を A02SD 用に取り込みました。
9. **`bootdelay=3`**（`include/configs/pxa1928_a02sd.h`）ツリーの
   既定環境は `bootdelay=0` で、純正は 3 秒です（コンソール割り込み
   の猶予）。`CONFIG_BOOTDELAY` を 3 にしました。
10. **`misc_init_r()` の CORE_BUSY ストア除去**（`pxa1928_ma01.c`）
    ツリーだけが持つ `*(u32 *)(CONFIG_CORE_BUSY_ADDR) = 0;` は純正に
    ありません。OBM パラメータページ（0x090F0010）はブートローダ
    チェーンとの受け渡し領域のため、A02SD では書きません。
11. **`ma01_get_powerup_mode()` の戻り値差は無影響と確定** 呼び出し元が
    ビルド内に存在せず（関数ポインタ登録のみ）、値は消費されません。
    §6 から外しました。

このほか監査で等価と確認したもの: `show_logo`、`do_ma01`、
`do_ma01_chgmode`、`relocate_done`、`mmp_chip_id`、`i2c_reset`。
`.rodata` の未同定 gzip 2 個はプロダクトモード用ロゴ
（`PRODUCT_MODE_LOGO_UART` / `PRODUCT_MODE_LOGO_USB`）で、
ビルドにもバイト単位で同一のものが含まれていました（§6 から外しました）。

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
| `a02sd` 復元後 | 469,784 | 318,280 | 89,607 | 純正との差 +952 B（text） |
| `a02sd` 復元後（第 2 弾） | 532,248 | 318,304 | 152,709 | 純正との差 +976 B（text） / −107 B（rodata） |
| **`a02sd` 復元後（第 3 弾）** | **531,304** | **317,328** | **152,776** | `.text` は純正と同サイズ / `.rodata` −40 B |

第 2 弾で `.rodata` が純正並みになったのは、§3.8 の通り純正の埋め込みロゴ
3 個（計 87,840 B）を正確に取り込んだためです。イメージ全体の差は
+1,392 B まで縮みました。文字列の総量はほぼ同じです
（純正 49,309 B / 復元後 49,047 B、第 1 弾時点の実測）。

### 5.2 関数一致（`tools/a02sd_compare.py`）

| ビルド | 全関数マスク一致 | 完全一致 | 純正 `.text` カバー |
| --- | ---: | ---: | ---: |
| `ma03` 既定 | 96.82% | 85.43% | 288,620 B（91.0%） |
| `a02sd` ベース | 96.75% | 85.98% | 301,240 B（94.9%） |
| `a02sd` 復元後 | 96.05% | 85.13% | 306,316 B（96.5%） |
| `a02sd` 復元後（第 2 弾） | 97.46% | 89.43% | 311,060 B（98.0%） |
| **`a02sd` 復元後（第 3 弾）** | **97.54%** | **90.60%** | **311,332 B（98.1%）** |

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

第 2 弾で `type %d soc %d%%` と `add_charger_cmdline` 系の文字列は使用側
（§3.9 / §3.10）が復元され、純正固有ではなくなりました。有効イメージ内の
表示可能文字列（≥5 文字）で数え直すと、純正固有の意味のある文字列は
`bootdelay=3`、`powered_by_android_portrait.bmp`、バナー日時の 3 件だけです。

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
| `board_pmic_power_fixup`（第 2 弾） | 720 B | 99.4% | 91.1% |
| `vx5b1d_init`（第 2 弾） | 156 B | 100.0% | 82.1% |
| `vx5b1d_pwm_ctrl`（第 2 弾） | 292 B | 100.0% | 95.9% |
| `vx5b1d_vee_ctrl`（第 2 弾） | 304 B | 100.0% | 97.4% |
| `dsi_set_dphy`（第 2 弾） | 280 B | 100.0% | 100.0% |
| `dsi_set_video_panel`（第 2 弾） | 696 B | 100.0% | 98.9% |
| `mmp_disp_dsi_init`（第 2 弾） | 980 B | 99.6% | 90.2% |
| `get_board_version`（第 2 弾） | 108 B | 100.0% | 70.4% |
| `turn_on_backlight`（第 2 弾） | 52 B | 100.0% | 76.9% |
| `misc_init_r` 全体（第 2 弾） | 4,528 B | 74.0% | 60.6% |

### 5.6 再現性の確認

- `origin/a02sd` を新規クローンし、同じツールチェーンでクリーンビルド:
  `u-boot.bin` 469,784 B、`System.map` はローカルのクリーンビルドと完全一致。
  バイナリ差は **2 バイトのみ**（0x562CB〜、バナー内のビルド時刻文字列）。
- 同じブランチで `pxa1928_ma03_config` をビルド: 651,384 B、シンボル配置
  1,167 件が復元前の ma03 と完全一致（`CONFIG_A02SD` のガードが効いていることの確認）。
- 第 2 弾でも `pxa1928_ma03_config` は 651,384 B で不変、`pxa1928_ma04_config`
  も 666,112 B でビルド成功（共有ファイル `mmp_dsi.c` / `mmp_disp.c` /
  `mmp_disp.h` のガード確認）。
- 第 3 弾（共有ファイル `mv_boot.c` / `rsapubdec.c` を変更）でも
  `pxa1928_ma03_config` は 651,384 B、`pxa1928_ma04_config` は 666,112 B で
  完全不変でした。

---

## 6. 残る未一致箇所

第 3 弾の監査で、未対応の純正 `.text` は **5,996 B（1.9%）** になりました。
残りはすべてコード生成・配置の差で、実機能差分は解消済みです
（§3.13）。内訳は次の通りです。

1. **`video_display_bitmap()`（2,380 B）: コード生成差のみ**
   `drivers/video/cfb_console.c` の同関数と同定済みで、gzip 経路・BMP
   ヘッダ解析・bpp 変換・クリッピングまでロジック差分はゼロです。
   一致率が低い（約 19%）のはローカル変数のレジスタ割当てが全面的に
   異なるためで、2016 年 BSP 側ソースの宣言順・型の違いによるものと
   推定します。機能パッチは不要と判断しました。
2. **`misc_init_r()` 内部の残差**
   充電フロー・SD 節・本体は復元済みで、第 3 弾で純正にない
   CORE_BUSY ストアも除去しました（§3.13-10）。残差はインライン
   展開の構造差と、それに伴う命令流のずれが主体です。
3. **ネットワーク / 暗号系の低一致関数**
   `TftpStart`、`ArpRequest`、`CRYPTO_mem_ctrl` 等は監査対象の
   ブート経路ではなく、レジスタ割当て・リテラル配置の差が主体です。
   実機の通常ブートには使われません。
4. **`.rodata` のポインタテーブル類**
   総量は純正並み（152,776 B 対 152,816 B）で、残差はレイアウトに
   伴うポインタ値の移動のみです。文字列集合・uimage テーブル・
   バッテリテーブルは同一で、機能差のあるデータは RSA 公開鍵
   （§3.13-8 で解消）と `bootdelay`（同 9）だけでした。
5. **バナー日時**
   `U-Boot 2014.01 (May 12 2016 - 14:50:17)` はビルド日時由来のため、
   ソースからは再現していません（`-g<commit>` サフィックスも同様）。

---

## 7. 実機テストについて

第 3 弾で実機能差分は解消したため、本ビルドは実機テスト可能な状態です。
書き込み用イメージは `u-boot.bin` を 1 MiB にゼロ埋めしたもので、
純正ダンプ（実効長以降はすべて 0x00、署名トレーラなし）と同形式です。
ただし書き込み前に次を必ず確認してください。

- **純正パーティションのバックアップ**: U-Boot パーティション
  （`0x3F00000`, 1 MiB — オフセットは第 1 弾調査値のため、書き込み前に
  実機のパーティション構成で再確認すること）を読み出して退避する。
- **TIM / OBMI の認証**: パーティションイメージ自体に署名はない形
  ですが、OBMI が U-Boot イメージを検証するかはバイナリからは
  判定できません。検証で弾かれた場合 U-Boot は起動しないため、
  BootROM ダウンロードモードや SD ブート等の復旧経路を先に
  確認してから書き込むこと。
- **書き込み後の確認**: UART コンソールでバナーと autoboot
  （`bootdelay=3` で 3 秒の割り込み猶予）、Android の通常起動、
  充電画面、fastboot、SD ブート、プロダクトモードの順に確認する。
- **ロールバック**: 復元した U-Boot が起動すれば fastboot で
  バックアップした純正イメージを書き戻せます。起動しない場合は
  上記の復旧経路から書き戻してください。
