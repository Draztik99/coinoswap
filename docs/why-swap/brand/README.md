# Why Swap brand release controls

## Sole approved visual reference

Use the user-supplied **image(20261201-140755).png** as the only approved Why Swap / Popular Coin visual reference. It is a **1536 × 1024** image. Preserve its dark charcoal cinematic background, small uppercase descriptor at upper left, large white WHY SWAP headline, orange coin name/ticker, white ON COINOSWAP? line, one large metallic coin on the right, official horizontal logo at lower left and coinoswap.com beneath it. Do not add badges, panels, dividers, extra coin graphics, extra copy or decorative effects. Do not invent a new layout.

## Official logo files and background rules

Use the filenames as authoritative. The three WHITE files are for dark backgrounds:
- `2025 Color and White CoinoSwap PNG - LOGO-01(1).png` — stacked white logo; dark backgrounds.
- `2025 Color and White CoinoSwap PNG - LOGO_Horizontal - LOGO(2).png` — horizontal white logo; dark backgrounds. **This is the exact variant required by the approved Why Swap template.**
- `2025 Color and White CoinoSwap PNG - LOGO-03.png` — standalone symbol; dark backgrounds.

The three BLACK files are for light backgrounds:
- `2025 Color and Black CoinoSwap PNG - LOGO-01(20261201-140509).png` — stacked black logo; light backgrounds.
- `2025 Color and Black CoinoSwap PNG - LOGO-02(2).png` — horizontal black logo; light backgrounds.
- `2025 Color and Black CoinoSwap PNG - LOGO-03.png` — standalone symbol; light backgrounds.

Never substitute a black logo on this dark template. Never recreate, redraw, approximate or ask an image model to render the CoinoSwap mark or wordmark. Composite the original transparent PNG file.

## Production gate

Production image dimensions are **1536 × 1024** to match the approved reference exactly. The live publisher validates the master, the exact per-coin PNG and the official horizontal white logo by SHA-256, image type and dimensions. Each per-coin entry must bind to the same master SHA and logo SHA and have `visual_review: APPROVED`. The manifest and final Facebook source must match the pinned PNG byte for byte. There is no runtime renderer or fallback artwork.

Production remains **HOLD** until `master.png`, the exact official horizontal white logo file and the next coin's reviewed `NN-TICKER.png` are committed under `docs/why-swap/brand/`, their hashes are recorded in `approved-artwork.json`, and the visual review is complete. Missing files, wrong logo variant, checksum mismatch or incorrect dimensions block publication before any Meta read, reservation or POST. A passing synthetic unit test is not proof that the production artwork is installed. Historical receipts and reservations remain intact. Instagram remains paused; no Metricool calls are permitted.
