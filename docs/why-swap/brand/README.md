# CoinoSwap Why Swap — complete production artwork registry

This production bundle uses the user-approved **1536 × 1024** TAO master format. The shared format was approved on 1 December 2026; routine coin variants do not require individual creative approval.

## Production assets

- `master.png` — approved master artwork and fixed background/layout.
- `02-TAO.png` — exact approved TAO image; byte-identical to `master.png`.
- `logos/` — original official transparent CoinoSwap logo PNGs. The template uses the exact horizontal WHITE lockup for dark backgrounds.
- `approved-artwork.json` — checksum-pinned registry for TAO and every remaining coin.
- `social-publisher/live/why_swap_artwork.py` — deterministic renderer for the 12 post-TAO coin variants. It renders 1536 × 1024 PNGs from the approved master, preserves the official footer, and changes only the descriptor, ticker and coin-face mark.

The registry includes **all 12 remaining coins**: LYX, ZEC, XLM, TON, DGB, KAS, BDX, TRX, USDC, USDT, DCR and LTC. Each variant is bound to the approved master and official horizontal-white logo hashes and has its own expected rendered-PNG SHA-256. The publisher renders and verifies the next image before any Meta feed read, reservation or POST, then saves the exact PNG as an immutable dated source asset.

## Logo variants — filename is authoritative

WHITE files are for dark backgrounds:
- `2025 Color and White CoinoSwap PNG - LOGO-01(1).png` — stacked white.
- `2025 Color and White CoinoSwap PNG - LOGO_Horizontal - LOGO(2).png` — horizontal white; used by this template.
- `2025 Color and White CoinoSwap PNG - LOGO-03.png` — standalone symbol.

BLACK files are for light backgrounds:
- `2025 Color and Black CoinoSwap PNG - LOGO-01(20261201-140509).png` — stacked black.
- `2025 Color and Black CoinoSwap PNG - LOGO-02(2).png` — horizontal black.
- `2025 Color and Black CoinoSwap PNG - LOGO-03.png` — standalone symbol.

## Publishing safeguards

- Facebook direct publishing only.
- Instagram remains paused; this workflow never uses Metricool.
- All artwork is rendered and checksum-validated before any Meta read, day/coin reservation or POST.
- A missing or altered master, logo, render specification or output checksum fails closed.
- The queue preserves historical coin keys and receipts: SOL, TAO, LYX, ZEC, XLM, TON, DGB, KAS, BDX, TRX, USDC, USDT, DCR, LTC.
- SOL already has its historical verified publication receipt; TAO remains the next coin after SOL. All artwork after TAO is now registered, so the queue does not stop at LYX.

## Runtime dependencies

The Why Swap workflow installs `opencv-python-headless==4.13.0.92` alongside `Pillow==12.3.0`. The renderer uses OpenCV inpainting to remove only the old ticker, descriptor and coin-face mark before drawing the approved variant. The master logo/footer and gold coin rim remain intact.

The master wordmark was repaired on 4 December 2026 to remove a pale duplicate edge after the final p. Remaining variants inherit this repaired footer. Historical dated sources and publication receipts retain their original checksums.

The corrected 03-LYX.png uses the rounded LYX token emblem referenced by LUKSO in its official chain configuration, replacing the approximate drawn hexagon.
