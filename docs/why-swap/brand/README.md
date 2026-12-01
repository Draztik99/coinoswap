# CoinoSwap Why Swap — TAO deployment bundle

This bundle is built from the user-approved **1536 × 1024** Why Swap reference screenshot. The only visual correction is replacing the non-authoritative footer mark with the exact official horizontal WHITE CoinoSwap logo PNG.

## Installed assets

- `master.png` — approved reference/master image.
- `02-TAO.png` — exact TAO image to publish. It is byte-identical to `master.png` because the approved reference itself is the TAO composition.
- `logos/` — original official transparent logo PNGs, retaining their filenames.
- `approved-artwork.json` — pins the master, TAO artwork and official horizontal white logo by SHA-256.

## Logo variants — filename is authoritative

WHITE files are for dark backgrounds:
- `2025 Color and White CoinoSwap PNG - LOGO-01(1).png` — stacked white.
- `2025 Color and White CoinoSwap PNG - LOGO_Horizontal - LOGO(2).png` — horizontal white; used by this template.
- `2025 Color and White CoinoSwap PNG - LOGO-03.png` — standalone symbol.

BLACK files are for light backgrounds:
- `2025 Color and Black CoinoSwap PNG - LOGO-01(20261201-140509).png` — stacked black.
- `2025 Color and Black CoinoSwap PNG - LOGO-02(2).png` — horizontal black.
- `2025 Color and Black CoinoSwap PNG - LOGO-03.png` — standalone symbol.

## Deployment

Unzip this package at the repository root so the files land under `docs/why-swap/brand/`. Commit the complete folder to `main` in one change. Do not upload only the JSON file. The merged publisher code checks the exact 1536 × 1024 image size, the official horizontal-white logo filename and 2048 × 558 dimensions, all SHA-256 hashes, and the per-coin/master/logo bindings before any Meta read, reservation or POST.

**Only TAO is approved in this bundle.** The next coin after TAO is LYX; it will remain blocked until its own reviewed 1536 × 1024 artwork is added to the registry. Instagram remains paused and this workflow never uses Metricool.
