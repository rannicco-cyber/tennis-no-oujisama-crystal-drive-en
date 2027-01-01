# The Prince of Tennis 2005: Crystal Drive (NDS) — English Translation (`v0.5-rc1`)

> **Important Disclaimers**
> - **AI has been used** in the creation of this translation, reverse-engineering tooling, VWF/marquee patches, and graphics scripts.
> - **Does not necessarily represent source completely.** This is a pre-release candidate (`v0.5-rc1`, Pass 1 + offline Pass 2 + code-review hardening + boot fix + Option/Rule + Team Edit/Tactics Edit/Solo Play + enlarged/centered character names + VS ticker + Score/Continue + full Shop & Underground Betting translation) and may contain phrasing nuances, formatting issues, or untranslated graphical elements that require in-game playtesting and further human review.

No machine translation services (e.g., Google Translate) were used. Translations were authored manually against a canonical *Prince of Tennis* glossary (`translations/glossary.json`) and checked against source context and control codes.

---

## Download & Patching (`v0.5-rc1` xdelta3)

Pre-built patch binaries are distributed via GitHub Releases (not committed into the source tree):

- **Release:** [v0.5-rc1 on GitHub Releases](https://github.com/rannicco-cyber/tennis-no-oujisama-crystal-drive-en/releases/tag/v0.5-rc1)

You must supply your own clean dump of the Japanese ROM (`Tennis no Ouji-sama 2005 - Crystal Drive (Japan).nds`).

| File | Size | SHA-256 |
| --- | --- | --- |
| Base JP ROM | 67,108,864 B | `296F6C58A8F9E03843DAF39A9520AA96B6C38C4CDBAE73473DFF312A1FB1837D` |
| `Prince_of_Tennis_2005_Crystal_Drive_EN_v0.5-rc1.xdelta` | 440,424 B | `E1C109292F07B45287EE78D856EDCC6BCB2836A7DAE5F5B72149F79E41A756E5` |
| Patched EN ROM | 67,108,864 B | `3D21DA48FA8AE0285FDE8D06E84B52BCB61E599EA51B4CADA128CB493524DA25` |

Apply the patch using [xdelta3](https://github.com/jmacd/xdelta-gpl/releases) (or DeltaPatcher / xdelta UI):

```powershell
xdelta3 -d -s "Tennis no Ouji-sama 2005 - Crystal Drive (Japan).nds" "Prince_of_Tennis_2005_Crystal_Drive_EN_v0.5-rc1.xdelta" "Prince of Tennis 2005 - Crystal Drive (EN).nds"
```

---

## Compatibility & Emulator Testing Report

| Target | Status | Notes |
| --- | --- | --- |
| Automated ROM verification (`tools/build/verify_rom.py`) | **Pass (0 errors)** | Source SHA-256, header/banner CRCs, 757 FAT entries (0 overlaps), 11/11 overlay bounds, BSS zeroing, 8/8 hook targets, 13/13 packed graphics SHA-256 matches + `validate_narc()`, 19/19 menu maps (`OPTION2005MAP`, `Rule2005MAP`, `Edit2005MAP`, `Mode2005MAP`, `MenuINTO2005MAP`, `ALL2005MAP`, `NameEntry2005MAP`, `GroupSelect2005MAP`, `Score2005MAP`, `Vs2005MAP`, `GalleryTop2005MAP` + all `Lz*` variants including `LzVs2005MAP` and `LzContinue2005MAP`) exact size + modified + LZ10 verified, declared used size (`0x2611C00`) and trailing `0xFF` padding, `OVL_04` (391 strings / 395 ptr refs), `OVL_05` (3,964 slots), `OVL_06` (150 strings). |
| Unit tests (`tests/`) | **Pass (18/18)** | NARC round-trip/modified/malformed/boundary tests, VRAM-safe LZ10 round-trip & malformed stream tests, VWF table math, `OVL_04` `0xFF 0x06` newline encoding & line-width guards, patcher invariants, translation bounds, and ROM validator guards. |
| Offline VWF/marquee pixel simulator (`tools/analysis/graphics/verify_vwf_sim.py`) | **Pass** | Verified identical embedded VWF tables across `OVL_04`/`05`/`06`, glyph rendering, and marquee scroll frames (`t=0, 72, 96`). |
| `xdelta3` round-trip patch test | **Pass** | Applying `v0.5-rc1.xdelta` to clean JP ROM reproduces exact SHA-256 `3D21DA48FA8AE0285FDE8D06E84B52BCB61E599EA51B4CADA128CB493524DA25`. |
| DeSmuME 0.9.13 x64 SSE2 (visual boot) | **Pass (Title Screen)** | Verified in `v0.2.2` prior to `v0.3`–`v0.5-rc1` updates; not yet re-run on `v0.5-rc1`. |
| melonDS 1.1 (visual boot & playtesting) | **Pass (`v0.4` playtested)** | User playtesting screenshots on `v0.4` confirmed Character Select, VS Spin Toss, Score, Continue/Rule Preview, and Mr. Smith's Shop boot and run cleanly; `v0.5-rc1` ready for in-game RC1 verification. |
| Full gameplay playthrough (DeSmuME / melonDS) | Untested | Scheduled for Pass 3 QA (including in-game RC1 checks for Shop/Underground dialogues, `YES`/`NO` buttons, `TUTORIAL` screens, and centered names). |
| NO$GBA / real NDS hardware | Untested | Scheduled for Pass 3 QA. |

---

## What Is Included in `v0.5-rc1`

- **`v0.5-rc1` Character Name Centering & Baseline Fix + Full Shop & Underground Betting Translation:**
  - **Character Name Pill Centering & Menu Baseline Consistency (`tools/graphics/translate_menus.py`):** Rebuilt `_translate_74_char_names()` with `DejaVuSans-Bold` `fs=11` AA using a fixed typographic band (no vertical `getbbox()` cropping), folding descenders to row `y=11` (capitals locked `y=3..10`), `180/115/65` thresholds, and half-up centering at `cx=28.0` for `ALL2005MAP`/`GalleryTop2005MAP` (`align="pill"`) and `align="left"` for `Vs2005MAP`/`LzVs2005MAP`. Aligned `_draw_outlined_fit()`, narrow `Continue` Row-1 mode strings, and single-line labels in `_draw_indexed_outlined_lines()` onto consistent baselines across all menu MAPs.
  - **128 Missing Multi-Line `OVL_04` Shop & Underground Dialogues (`263 → 391`):** Added all 128 previously skipped `0xFF 0x06`-delimited dialogues in `translations/ovl04_shop.json` (`0x18594`–`0x1AD80`, keeping `0x16F3C` numeric charset untouched), covering Mr. Smith's and Rinko Takeuchi's greetings, trading card packs, tournament ticket descriptions, food/gift responses, coach/player offers, jukebox repairs, and Underground Court rules/payouts. Every line across all 391 entries fits within `≤ 216px` (`max=216px`). Added `encode_ovl04_string()` in `tools/patching/patch_vwf.py`, per-line width reporting in `tools/graphics/build_vwf_font.py`, `decode_ovl04_mixed()` in `tools/build/verify_rom.py`, and updated `tests/test_vwf_and_translations.py`.
  - **6 Shop & Underground Graphics NARCs (`tools/graphics/translate_shop_gfx.py`, `7 → 13` verified archives):** Using strictly bundled DejaVu Sans v2.37, wired into `translate_graphics.py`, `build_rom.py`, and `verify_rom.py`:
    - `data/shop/shop_common_obj.narc` (`grp 1` `e19`/`e20`): blue `はい` → `YES` and red `いいえ` → `NO` OAM buttons using exact palette indices (`11`/`6`/`5`) with corner bevels preserved for both idle and touch-highlight states.
    - `data/shop/shop_under_common_obj.narc`: `grp 0` rule labels (`GAUGE SPEED`, `SURRENDER`, `RACKETS`), `grp 1` buttons (`YES`/`NO`/`YES`/`NO`), and `grp 2` match header (`NO.` / `MATCH`, baseline-matched to native digits).
    - `data/shop/shop_name_obj.narc`: all 74 `64×16` character/coach names across 11 groups using the same fixed-band bold AA renderer as the menu maps.
    - `data/shop/ut_bg02.narc`: Underground `TUTORIAL` top screen (steel plate background cleaned via vertical column interpolation; red `TUTORIAL` header & chain-link fence intact).
    - `data/shop/ut_bg03.narc`: Underground `TUTORIAL` bottom screen (`TOP SCREEN` / `BOTTOM SCREEN` laid out strictly left of the `EXIT` button zone; diagram border intact).
    - `data/shop/ut_bg04.narc`: `どちらに / 賭けますか` → `Who will you / bet on?`.

- **`v0.4` Enlarged Character Names, VS Ticker, Score & Continue/Rule Preview:**
  - **Enlarged Character/Coach Name Sprites (`ALL2005MAP.bin`, `GalleryTop2005MAP.bin`, `Vs2005MAP.bin`, `LzVs2005MAP.bin`):** Upgraded all 74 `64×16` OAM character/coach names from tiny 1-bit `fs=8`/`7` text to **`fs=12` Bold** (Lanczos horizontally condensed to `<= 60px` where needed, vertically clamped `<= 14px`, centered in `64×16`, 1px black outline, quantized onto each sprite's native 4-level grayscale AA ramp).
  - **VS / Spin Toss (`Vs2005MAP.bin` + `LzVs2005MAP.bin`):** Translated the bottom black ticker bar (`0x5B080` / `0x5B120..0x5B89F`, 15× `16×16` OAM pieces) to **`Player 1, please select one.`** with grayscale AA strictly excluding yellow `[!]` indices `6`/`10` (warning triangle untouched), and synced the shared 45 mode/tournament list sprites at `0x609E0..0x6BF5F`.
  - **Game Result / Score (`Score2005MAP.bin` + `LzScore2005MAP.bin`):** Translated the `収支` Balance card (`0x30080` / `0x300A0`: `Balance`, `Points Earned`, `Points Spent`, `Total Points`, preserving `+`, `-`, divider line, and `P` units), 3 Save cards (`Save Screen` with `[!]` intact, `Save Complete` with `SAVE O.K.` intact, `Save Failed` with `SAVE ERROR` intact), 11 paired `64×16` action/match labels (`Overwrite`, `Continue`, `Match 1`–`Match 4`, `New Game`, `Forfeit`, `Wins`, digits untouched), and synced the shared 45 mode/tournament list sprites at `0x57F80..0x634FF`.
  - **Continue / Rule Preview (`LzContinue2005MAP.bin`) & Shared Rule Labels (`Rule2005MAP.bin` + `LzRule2005MAP.bin`):** Translated the horizontally mirrored `256×176` `RULE PREVIEW` top panel (`Game Mode`, `Games`, `Sets`, `Gauge Spd`, `Special / Cut-In`, `Surrender`, `Rackets`, `Court Type`, keeping `RULE PREVIEW` banner intact), 8 Row-1 mode strings (`Official`, `Practice`, `Singles`, `Doubles`, `TR Singles`, `SV Singles`, `Mix Match`, `Wireless`, with left-slot labels kept `<= 41px`), 8 shared left-column Rule OAM labels (`Games`, `Sets`, `C-Gauge`, `Special / Cut-In`, `Rackets`, `Court / Type`, `Confirm`, `Surrender`, edited in palette-index space so both teal & red palettes keep the selection dot intact), 2 unlockable dojo court pills (`SANADA` and `HIYOSHI` in DejaVu Sans Regular `fs=9`), the red wireless `WAIT` card (`Selecting... Please wait.`), and Continue button overlays (`Settings`, `End Link`, `Return to / Title`, `Retry`, `Change`, leaving `OK`/`YES`/`NO` intact).
  - **Build & Verification:** Wired `LzContinue2005MAP.bin` into `build_rom.py` and `verify_rom.py` (**19/19** menu MAP binaries enforced and LZ10-verified; all 19 inserted **in-place**, with `LzVs2005MAP.bin` now compressing smaller than JP at `167,896` B vs `171,441` B).

- **`v0.3` Character/Coach Name Sprites & Solo Play `FORMAT` Bar Fix:**
  - Translated all **74** character and bench coach name sprites (`64×16` OAM, 11 palette groups, matching `translations/glossary.json`) strictly in-place across Character Select & Team Edit (`data/menu/ALL2005MAP.bin` @ `0x23140..0x2C6A0`), Gallery (`data/menu/GalleryTop2005MAP.bin` @ `0x26840`), and VS / Matchup (`data/menu/Vs2005MAP.bin` + `data/menu/LzVs2005MAP.bin` @ `0x6BF60`, alongside the 48 team-name sprites).
  - Fixed overlapping text in the Solo Play `FORMAT` bar (`Mode2005MAP.bin` `G0` sprites `0x18C00..0x1A800`): shortened left-slot labels to `"Official"`, `"Practice"`, and `"Wireless"` (strictly `<= 41px` matching the original Japanese slot width) and updated `"MIX Match"` to `"Mix Match"`.
  - Expanded `build_rom.py` and `verify_rom.py` to enforce and LZ10-verify all **18/18** menu MAP binaries.

- **`v0.2.2` Team Edit, Tactics Edit, Solo Play, Intrude & Shared Team-Name Graphics:**
  - Added `tools/graphics/translate_menus.py` (using bundled DejaVu Sans v2.37, strictly in-place with exact file sizes and byte offsets preserved) and expanded `EXPECTED_MENU_MAPS` in `build_rom.py` / `verify_rom.py` from 4 to **16** verified menu MAP binaries.
  - **Tactics Edit (`Edit2005MAP.bin` + `LzEdit2005MAP.bin`):** 15 Touch Screen category panels (Blue/Gold/Green × 5 categories, all within tile budgets), 21 teal ADJUST cards (keeping existing English headers on cards `07..14`), 12 top-screen value sprites (`T00..T06`, `T15..T19`, preserving yellow/cyan `I`/`P` badges and the swapped `T18=Off` / `T19=Any` slots), and 12 touch-screen choice buttons (`B00..B06`, `B15..B19`).
  - **Solo Play (`Mode2005MAP.bin`):** 4 3D hex textures (`PRACTICE MATCH` / `OFFICIAL MATCH`, JP kanji removed directly in 4bpp palette-index space with exact `12×20` honeycomb restoration and native English pixel art centered upright), top-screen `FORMAT` pill (centered on inked glyph bbox with zero residue), 45 mode/tournament list sprites (matching `ovl06_courses.json`), 43 mode/tournament cards (including orange `D.U.S.` and `LV.` footers with dots preserved) + Continue card, 4 red warning cards, and 11 Continue/Save/Match pill & label sprites.
  - **Intrude Buttons (`MenuINTO2005MAP.bin` & `ALL2005MAP.bin`):** Removed `乱`/`入` kanji from 4 `ON`/`OFF` buttons and 2 `INTRUDE` buttons while keeping outer button borders and the full DS icon intact.
  - **Team Edit & Shared Team Names (`NameEntry2005MAP.bin` / `LzNameEntry2005MAP.bin`, `GroupSelect2005MAP.bin` / `LzGroupSelect2005MAP.bin`, `Score2005MAP.bin` / `LzScore2005MAP.bin`, `Vs2005MAP.bin`):** 3 teal tutorial cards (`NAME ENTRY`, `TEAM EDIT` × 2), 1 red `DISBAND TEAM` card, 4 step-2 sprites (`EDIT TEAM`, `RENAME`, `DISBAND`, `YES` / `NO`), 2 centered `SET` touch buttons, and all 48 shared team-name sprites (`Seigaku A`..`Edit Team 10`).

- **`v0.2.1` Option Menu, Data Clear, Unlock & Rule Graphics:**
  - In-place translation of `data/menu/OPTION2005MAP.bin` (`202,688` B) & `data/menu/LzOPTION2005MAP.bin` (`40,338` B): 6 purple Touch Screen category panels (H/V-flip deduplicated under budget), red `CAUTION` box (`DATA CLEAR`), 15 choice button labels (`:Beginner`..`:Cut-in Off`, `Racket`/`Rackets`), 4 Data Clear screens/boxes, and 5 teal `256×72` cards (`GAME LEVEL`, `BACK LIGHT`, `NEW CHARACTER`, `NEW COACH`, `NEW TEAM`).
  - In-place translation of `data/menu/Rule2005MAP.bin` (`180,416` B) & `data/menu/LzRule2005MAP.bin` (`40,541` B): all 8 teal `256×72` cards (4 reused by Option Menu ADJUST view), preserving `COURT TYPE`'s English `BOUND`/`SPEED` graphic.
  - Added pure-Python NDS Type-`0x10` LZ77 (`lz10_decompress` / VRAM-safe `disp >= 2` `lz10_compress`) in `tools/graphics/narc_utils.py`, mandatory `EXPECTED_MENU_MAPS` insertion/LZ10 verification in `build_rom.py`/`verify_rom.py`, and `TestLz10Compression` unit tests.

- **`v0.2` Boot Fix (supersedes `v0.1`):**
  - Fixed `pack_narc()` in `tools/graphics/narc_utils.py`, which previously wrote BOM `0xFEFF` (instead of `0xFFFE`), chunk magic `BTNT` (instead of `BTNF`), and dropped original `BTNF` filename tables across all 7 repacked NARCs — causing NitroSDK's `NNS_FndMountArchive` to reject `title.narc` and `OVL_01` to halt in `OS_Terminate()` (white screen).
  - Added strict `validate_narc()` checks in `tools/build/verify_rom.py` ensuring `0xFFFE` BOM, `BTAF`/`BTNF`/`GMIF` headers/sizes, non-overlapping `BTAF` ranges, and byte-identical `BTNF` preservation.

- **Text Translations (`translations/`):**
  - `banner.json` — NDS ROM header/banner title across all 6 language slots (`The Prince of Tennis 2005 / CRYSTAL DRIVE / KONAMI`).
  - `ovl04_shop.json` — All 391 pointer-referenced strings in `OVL_04` (Shop dialogue for Coach Smith & Rinko Takeuchi including all 128 multi-line `0xFF 0x06` entries, Underground Betting rules/prompts, entry forms, food/drinks, goods, voice cards, BGM titles, and scoutable character names).
  - `ovl05_unique.json` / `ovl05_slots.json` — 548 unique strings covering all 3,964 `0x50`-byte slots in `OVL_05` (character profiles, schools/years, birthdays, blood types, heights, dominant hands, special moves, coach advice, coach abilities, and *Muga no Kyochi* entries), preserving all engine control codes (`①`–`⑱`, `Ⅰ`–`Ⅹ`).
  - `ovl06_courses.json` — 36 tournaments, 111 endroll staff/cast credit lines, and 3 clear-summary printf format strings (`%02d`, `%d`, `\n` preserved).
- **Variable-Width Font (VWF) & Marquee (`tools/graphics/build_vwf_font.py`, `tools/patching/patch_vwf.py`):**
  - 12px-tall 4bpp proportional Latin font (`0x20`–`0x7E`, 95 glyphs + width table) extracted and trimmed directly from the game's own `data/title/font_LZ.bin` to match its native anti-aliasing curve.
  - **`OVL_04` (Shop):** Pixel-level VWF hooks in both shop text renderers (`0x0204CF54`, `0x0204D63C`), constant 6-byte source row stride (`0x0204CFD4`, `0x0204D75C`), and BSS-safe string pool relocation (184 in-place, 79 relocated).
  - **`OVL_05` (Gallery / Profiles / Moves):** VWF line rasterizer hooked at `0x02058BB4` (preserving `②`–`⑦` leading icon badges and `①` EOL markers) plus a frame-counter-driven **horizontal marquee scroller** (ticked at `0x0205D608`) for lines exceeding 180px (or 168px with icon), with 2-byte Shift-JIS skip safeguards.
  - **`OVL_06` (Tournaments / Endroll / Clear Stats):** VWF ASCII fetch, 2-byte-aligned (`ldrh`/`strh`) 4-tile OAM blitter, and variable X-advance hooks (`0x0204DFEC`, `0x0204E178`, `0x0204E214`, `0x0204E230`).
  - All overlay extensions preserve original BSS regions zeroed immediately after `orig_ram_sz`, updating `ram_sz` in the ARM9 Overlay Table (`0x43200`) safely below `0x02104000`.
- **UI Graphics (`assets/graphics_en/`, `tools/graphics/translate_graphics.py`):**
  - Rendered using the bundled **DejaVu Sans v2.37** font (`assets/fonts/dejavu-2.37/`) for reproducible cross-platform output (no OS font lookups or default fallback).
  - `data/title/title.narc`: Translated credit splash (`title_03`) and copyright line (`title_11`, rendered with DejaVu Sans Regular 8px for clean horizontal fit), keeping the original iconic logos intact.
  - `data/shop/*.narc`: Translated `はい` / `いいえ` buttons to `YES` / `NO` in `BUY.narc`, `EXIT.narc`, `OK.narc`, `WC.narc`, and `YES.narc` (existing shop category banners, tabs, and `ut_*` headers were already in English).
  - `data/wlink/wlink.narc`: Translated 12 Japanese wireless link & match mode explanation `N2BG` screens (`wl_00`, `wl_01`, `wl_05`, `wl_09`–`wl_17`), including clean bright-cyan header pill fills on `wl_13`–`wl_17`.
- **Code-Review Hardening:**
  - Strict source ROM identity enforcement (`extract_rom.py` and `build_rom.py` fail immediately on size, SHA-256, game/maker code, header/banner CRC, or ARM9/FNT/FAT/OVL9 table mismatch).
  - Hard-fail builds (no skipped graphics archives) and stricter `verify_rom.py` checking every `OVL_04` pointer ref, all 7 graphics archives byte-for-byte, all 11 overlay bounds, and declared used ROM size vs. actual contents.
  - Reproducible graphics builds using bundled `assets/fonts/dejavu-2.37/` (`DejaVuSans-Bold.ttf`, `DejaVuSans.ttf`, `LICENSE`).
  - Read-only build pipeline: translation preparation was unified into `tools/patching/apply_translations.py` (fixing the missing `ovl04_1B470` entry), and mutation logic was removed from `tools/graphics/build_vwf_font.py`.
  - Reorganized `tools/` into production vs. analysis subdirectories and added a root `LICENSE`.

---

## Repository Structure

```text
.github/workflows/ci.yml    # Automated ROM-independent CI test workflow
assets/
  fonts/dejavu-2.37/        # Bundled DejaVu Sans v2.37 + Bitstream Vera/DejaVu LICENSE
  graphics_en/              # Generated English UI PNG assets (shop, title, wlink)
tests/
  test_narc.py              # NARC round-trip, modified payload, malformed header & boundary tests
  test_vwf_and_translations.py # VWF table math, patcher invariants, translations & ROM ID guard tests
translations/               # Curated JSON translation files & glossary
tools/
  build/
    extract_rom.py          # Strict ROM validator & extractor (--rom optional)
    build_rom.py            # Strict ROM assembler (--rom / --out optional)
    verify_rom.py           # Full structural, pointer, overlay & asset verifier
  graphics/
    narc_utils.py           # Shared NARC / N2BG / RGB555 helpers
    build_vwf_font.py       # Read-only 12px 4bpp VWF generator from font_LZ.bin
    translate_graphics.py   # Reproducible UI graphics renderer (DejaVu Sans v2.37)
    translate_menus.py      # In-place Team Edit, Tactics Edit, Solo Play & shared team-name menus
    translate_shop_gfx.py   # Shop OAM buttons/labels/names & Underground Betting BG graphics
  patching/
    extract_text.py         # Text extraction helper
    apply_translations.py   # Translation preparation step (updates translations/*.json)
    patch_vwf.py            # ARM32 VWF + marquee patcher for OVL_04/05/06
  analysis/
    disassembly/            # ARM32 disassembler & overlay hook audits
    graphics/               # Graphics inspectors & offline VWF/marquee simulator
    overlay_audits/         # Text/engine research utilities
```

---

## Build from Source

Place the untouched Japanese ROM (`Tennis no Ouji-sama 2005 - Crystal Drive (Japan).nds`) in the project root, then run:

```powershell
py -m pip install --target tools/pydeps --only-binary=:all: Pillow
py tools/build/extract_rom.py
# Optional (only when updating curated mappings in apply_translations.py):
# py tools/patching/apply_translations.py
py tools/graphics/build_vwf_font.py
py tools/patching/patch_vwf.py
py tools/graphics/translate_graphics.py
py tools/build/build_rom.py
py tools/build/verify_rom.py
py tools/analysis/graphics/verify_vwf_sim.py
```

Both `extract_rom.py` and `build_rom.py` also accept `--rom <path>` (and `build_rom.py` accepts `--out <path>`). The default output ROM is written to `build/Prince of Tennis 2005 - Crystal Drive (EN).nds`.

## Running Tests

The unit test suite runs without requiring a copyrighted ROM (local-ROM tests skip automatically when `work/` is absent):

```powershell
py -m unittest discover -s tests -v
```

---

## Known Remaining Work (Pass 3 / Playtesting)

- Full in-game playthrough QA across Title, Main Menu, Shop dialogue/betting, Gallery profiles (including the 2 marquee-scrolling lines), Tournaments, Endroll, and Wireless Link in DeSmuME / NO$GBA / real hardware.
- Reverse-engineer exact OAM sprite rect coordinates for `data/menu/Goods2005MAP.bin` (and any Japanese sub-labels in `OPTION2005MAP.bin` / `CourseRecord2005MAP.bin`) to cleanly translate remaining menu sprite atlases.
- Human proofreading pass for tone, voice, and official localization consistency.

---

## License

See [LICENSE](LICENSE). The MIT License covers only the original scripts, tooling, documentation, and translation work authored in this repository. It does **not** cover the copyrighted game ROM, assets, characters, or trademarks of *Tennis no Ouji-sama 2005: Crystal Drive* / *The Prince of Tennis*. The bundled font in `assets/fonts/dejavu-2.37/` is distributed under the Bitstream Vera / DejaVu Fonts License (`assets/fonts/dejavu-2.37/LICENSE`).
