# The Prince of Tennis 2005: Crystal Drive (NDS) — English Translation (`v0.1`)

> **Important Disclaimers**
> - **AI has been used** in the creation of this translation, reverse-engineering tooling, VWF/marquee patches, and graphics scripts.
> - **Does not necessarily represent source completely.** This is an early (`v0.1`, Pass 1 + offline Pass 2) translation and may contain phrasing nuances, formatting issues, or untranslated graphical elements that require in-game playtesting and further human review.

No machine translation services (e.g., Google Translate) were used. Translations were authored manually against a canonical *Prince of Tennis* glossary (`translations/glossary.json`) and checked against source context and control codes.

---

## Patching Instructions (`v0.1` xdelta3)

You must supply your own clean dump of the Japanese ROM (`Tennis no Ouji-sama 2005 - Crystal Drive (Japan).nds`).

| File | SHA-256 |
| --- | --- |
| Base JP ROM | `296F6C58A8F9E03843DAF39A9520AA96B6C38C4CDBAE73473DFF312A1FB1837D` |
| `Prince_of_Tennis_2005_Crystal_Drive_EN_v0.1.xdelta` (27,789 B) | `5BCE1F63B307275B72D04A9EFA60A389D5525FCA9B6ECD41403143A9BA52365F` |
| Patched EN ROM | `7031AB0CB85443DA6A9F9DA292E288C11D6C4B042B66D719AAD0859545A3C868` |

Apply the patch using [xdelta3](https://github.com/jmacd/xdelta-gpl/releases) (or DeltaPatcher / xdelta UI):

```powershell
xdelta3 -d -s "Tennis no Ouji-sama 2005 - Crystal Drive (Japan).nds" "Prince_of_Tennis_2005_Crystal_Drive_EN_v0.1.xdelta" "Prince of Tennis 2005 - Crystal Drive (EN).nds"
```

---

## What Is Included in `v0.1` (Pass 1 + Pass 2)

- **Text Translations (`translations/`):**
  - `banner.json` — NDS ROM header/banner title across all 6 language slots (`The Prince of Tennis 2005 / CRYSTAL DRIVE / KONAMI`).
  - `ovl04_shop.json` — All 263 pointer-referenced strings in `OVL_04` (Shop dialogue for Coach Smith & Rinko Takeuchi, entry forms, food/drinks, goods, voice cards, BGM titles, and scoutable character names).
  - `ovl05_unique.json` / `ovl05_slots.json` — 548 unique strings covering all 3,964 `0x50`-byte slots in `OVL_05` (character profiles, schools/years, birthdays, blood types, heights, dominant hands, special moves, coach advice, coach abilities, and *Muga no Kyochi* entries), preserving all engine control codes (`①`–`⑱`, `Ⅰ`–`Ⅹ`).
  - `ovl06_courses.json` — 36 tournaments, 111 endroll staff/cast credit lines, and 3 clear-summary printf format strings (`%02d`, `%d`, `\n` preserved).
- **Variable-Width Font (VWF) & Marquee (`tools/build_vwf_font.py`, `tools/patch_vwf.py`):**
  - 12px-tall 4bpp proportional Latin font (`0x20`–`0x7E`, 95 glyphs + width table) extracted and trimmed directly from the game's own `data/title/font_LZ.bin` to match its native anti-aliasing curve.
  - **`OVL_04` (Shop):** Pixel-level VWF hooks in both shop text renderers (`0x0204CF54`, `0x0204D63C`), constant 6-byte source row stride (`0x0204CFD4`, `0x0204D75C`), and BSS-safe string pool relocation (184 in-place, 79 relocated).
  - **`OVL_05` (Gallery / Profiles / Moves):** VWF line rasterizer hooked at `0x02058BB4` (preserving `②`–`⑦` leading icon badges and `①` EOL markers) plus a frame-counter-driven **horizontal marquee scroller** (ticked at `0x0205D608`) for lines exceeding 180px (or 168px with icon).
  - **`OVL_06` (Tournaments / Endroll / Clear Stats):** VWF ASCII fetch, 2-byte-aligned (`ldrh`/`strh`) 4-tile OAM blitter, and variable X-advance hooks (`0x0204DFEC`, `0x0204E178`, `0x0204E214`, `0x0204E230`).
  - All overlay extensions preserve original BSS regions zeroed immediately after `orig_ram_sz`, updating `ram_sz` in the ARM9 Overlay Table (`0x43200`) safely below `0x02104000`.
- **UI Graphics (`assets/graphics_en/`, `tools/translate_graphics.py`):**
  - `data/title/title.narc`: Translated credit splash (`title_03`) and copyright line (`title_11`), keeping the original iconic logos intact.
  - `data/shop/*.narc`: Translated `はい` / `いいえ` buttons to `YES` / `NO` in `BUY.narc`, `EXIT.narc`, `OK.narc`, `WC.narc`, and `YES.narc` (existing shop category banners, tabs, and `ut_*` headers were already in English).
  - `data/wlink/wlink.narc`: Translated 12 Japanese wireless link & match mode explanation `N2BG` screens (`wl_00`, `wl_01`, `wl_05`, `wl_09`–`wl_17`).
- **Pass 2 Offline Audit & Polish:**
  - Full ARM32 disassembly audit of `OVL_05`'s `line_hook` and `tick_hook` (`tools/audit_ovl05.py`); verified state `0x8` refresh loop, register/stack offsets, and added 2-byte Shift-JIS skip safeguards to `meas_loop` and `rast_char`.
  - Fixed romaji/terminology consistency (`Haginoshuke Taki` → `Haginosuke Taki`, `Marutiko Jamming` → `Multico Jamming`) and refined `OVL_04` concatenated dialogue phrasing/spacing (`Alright, `, `So, `, trailing spaces before interpolated point numbers, ` is required to play.`).
  - Fixed `wlink.narc` `wl_13`–`wl_17` header pill background fill sampling (`(70, 193)` bright cyan interior instead of dark edge).
  - Added offline VWF + marquee pixel simulator (`tools/verify_vwf_sim.py`) reading directly from patched overlay binaries to verify glyph rendering and marquee scroll frames (`t=0, 72, 96`).
  - Inspected `endroll.narc` (pure artwork, no JP text), `shop/ut_*` (already English), and `data/menu/*2005MAP.bin` (`OPTION2005MAP.bin` is bilingual JP/EN; `Goods2005MAP.bin` and `CourseRecord2005MAP.bin` contain packed sprite-atlas Japanese labels).

## Build from Source

Place the untouched Japanese ROM (`Tennis no Ouji-sama 2005 - Crystal Drive (Japan).nds`) in the project root, then run:

```powershell
py -m pip install --target tools/pydeps --only-binary=:all: Pillow
py tools/extract_rom.py
py tools/build_vwf_font.py
py tools/patch_vwf.py
py tools/translate_graphics.py
py tools/build_rom.py
py tools/verify_rom.py
py tools/verify_vwf_sim.py
```

The output ROM is written to `build/Prince of Tennis 2005 - Crystal Drive (EN).nds`.

## Known Remaining Work (Pass 3 / Playtesting)

- Full in-game playthrough QA across Title, Main Menu, Shop dialogue/betting, Gallery profiles (including the 2 marquee-scrolling lines), Tournaments, Endroll, and Wireless Link in DeSmuME / NO$GBA / real hardware.
- Reverse-engineer exact OAM sprite rect coordinates for `data/menu/Goods2005MAP.bin` (and any Japanese sub-labels in `OPTION2005MAP.bin` / `CourseRecord2005MAP.bin`) to cleanly translate remaining menu sprite atlases.
- Human proofreading pass for tone, voice, and official localization consistency.
