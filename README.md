# The Prince of Tennis 2005: Crystal Drive (NDS) — English Translation (First Pass)

> **Important Disclaimers**
> - **AI has been used** in the creation of this translation, reverse-engineering tooling, VWF/marquee patches, and graphics scripts.
> - **Does not necessarily represent the source material completely.** This is a first-pass translation and may contain phrasing nuances, formatting issues, or untranslated edge cases that require further human review and in-game playtesting.

No machine translation services (e.g., Google Translate) were used. Translations were authored manually against a canonical *Prince of Tennis* glossary (`translations/glossary.json`) and checked against source context and control codes.

---

## What Is Included in Pass 1

- **Text Translations (`translations/`):**
  - `banner.json` — NDS ROM header/banner title across all 6 language slots (`The Prince of Tennis 2005 / CRYSTAL DRIVE / KONAMI`).
  - `ovl04_shop.json` — All 263 pointer-referenced strings in `OVL_04` (Shop dialogue for Coach Smith & Rinko Takeuchi, tournament entry forms, food/drinks, goods, voice cards, BGM titles, and scoutable character names).
  - `ovl05_unique.json` / `ovl05_slots.json` — 548 unique strings covering all 3,964 `0x50`-byte slots in `OVL_05` (character profiles, schools/years, birthdays, blood types, heights, dominant hands, special moves, coach advice, coach abilities, and *Muga no Kyochi* entries), preserving all engine control codes (`①`–`⑱`, `Ⅰ`–`Ⅹ`).
  - `ovl06_courses.json` — 36 tournament names, 111 endroll staff/cast credit lines, and 3 clear-summary printf format strings (`%02d`, `%d`, `\n` preserved).
- **Variable-Width Font (VWF) & Marquee (`tools/build_vwf_font.py`, `tools/patch_vwf.py`):**
  - Built a 12px-tall 4bpp proportional Latin font (`0x20`–`0x7E`, 95 glyphs + width table) extracted and trimmed directly from the game's own `data/title/font_LZ.bin` to match the native anti-aliasing curve.
  - **`OVL_04` (Shop):** Pixel-accurate VWF hooks in both shop text renderers (`fn1` @ `0x0204CF54`, `fn2` @ `0x0204D63C`), fixed constant 6-byte source row stride, and BSS-safe string pool relocation (184 in-place, 79 relocated).
  - **`OVL_05` (Gallery / Profiles / Moves):** VWF line rasterizer hooked at `0x02058BB4` (preserving `②`–`⑦` leading icon badges and `①` EOL control markers) plus a frame-counter-driven **horizontal marquee scroller** (hooked at `0x0205D608`) for lines exceeding the 180px (or 168px with icon) window width (2 lines exceed 180px).
  - **`OVL_06` (Tournaments / Endroll / Clear Stats):** VWF ASCII fetch, 4-tile OAM blitter (2-byte aligned `ldrh`/`strh`), and variable X-advance hooks (`0x0204DFEC`, `0x0204E178`, `0x0204E214`, `0x0204E230`).
  - All overlay extensions preserve original BSS regions zeroed immediately after `orig_ram_sz`, updating `ram_sz` in the ARM9 Overlay Table (`0x43200`) safely below `0x02104000`.
- **UI Graphics (`assets/graphics_en/`, `tools/translate_graphics.py`):**
  - `data/title/title.narc`: Translated credit splash (`title_03`) and copyright line (`title_11`), keeping the original iconic logos intact.
  - `data/shop/*.narc`: Translated `はい` / `いいえ` buttons to `YES` / `NO` in `BUY.narc`, `EXIT.narc`, `OK.narc`, `WC.narc`, and `YES.narc`.
  - `data/wlink/wlink.narc`: Translated 12 Japanese wireless link & match mode explanation `N2BG` screens (`wl_00`, `wl_01`, `wl_05`, `wl_09`–`wl_17`).
  - Existing shop banners (`SHOP BGM`, `TRADING CARD`, `FOODS`, `OFFICIAL GOODS`, `TICKET INFORMATION`, `R.Takeuchi`, `Mr.Smith`, `TOTAL POINT`, `BET`, `MATCH RULE`, `SCOUT`, `EXIT`, `W.C.`) were already in English and left untouched.

## Project Structure

- `tools/` — Extraction, disassembly (`disasm_arm.py`), VWF font builder, ARM32 patcher, graphics decoder/packer, ROM builder (`build_rom.py`), and verifier (`verify_rom.py`).
- `translations/` — Glossary and JSON translation tables.
- `assets/graphics_en/` — Source-faithful translated English PNGs.
- `work/` *(gitignored)* — Unpacked source ROM assets, intermediate previews, and patched overlays.
- `build/` *(gitignored)* — Built patched ROM (`build/Prince of Tennis 2005 - Crystal Drive (EN).nds`).

## Build Instructions

Place the untouched Japanese ROM (`Tennis no Ouji-sama 2005 - Crystal Drive (Japan).nds`) in the project root, then run:

```powershell
py -m pip install --target tools/pydeps --only-binary=:all: Pillow
py tools/extract_rom.py
py tools/build_vwf_font.py
py tools/patch_vwf.py
py tools/translate_graphics.py
py tools/build_rom.py
py tools/verify_rom.py
```

The output ROM is written to `build/Prince of Tennis 2005 - Crystal Drive (EN).nds` with recalculated banner and header CRC-16 checksums.

## Known Remaining Work for Pass 2

- Full in-game playthrough QA across all screens (Title, Main Menu, Match HUD, Shop dialogue/purchase/betting flow, Gallery profiles & marquee scrolling, Tournaments, Endroll, Wireless Link) in DeSmuME and NO$GBA to verify line positioning, alignment, and edge cases.
- Inspect and translate any Japanese text embedded inside `data/menu/*2005MAP.bin` sprite/map sheets or `data/play/etc/*_LZ.bin` match callouts if present.
- Human proofreading pass for tone consistency, character voices, and official localization polish.
