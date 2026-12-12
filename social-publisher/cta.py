"""Stable CTA rotation shared by social series and platform templates."""
from datetime import date, datetime

CTA_VARIANTS = (
    'With CoinoSwap, compare multiple exchange providers, explore competitive offers and find the swap option that works for you.',
    'Compare multiple exchange offers.\nNo account needed.',
    'Compare multiple exchanges and find competitive rates on one platform.\nNo account needed when swapping on CoinoSwap.',
    'No login. No account. Just swap.',
    'Your next swap starts with a comparison.\nExplore exchange offers on CoinoSwap.',
    'More choice for your next crypto swap.\nCompare providers and choose the offer that suits you.',
    'Skip the exchange hopping.\nFind your swap options together on CoinoSwap.',
    'See your options before you swap.\nCompare offers from multiple providers in one place.',
    'Your crypto. Your wallet. Your choice.\nCompare offers and swap with CoinoSwap.',
    'Keep your next swap simple.\nCompare offers without creating a CoinoSwap account.',
    'One place to compare. More ways to swap.\nExplore the available offers on CoinoSwap.',
    'Ready for your next swap?\nCompare providers, check the terms and choose your offer.',
)
SHORT_CTAS = (
    "Compare swap offers. No account needed.",
    "No login. No account. Just swap.",
    "Your wallet. Your choice. Compare and swap.",
    "Explore your swap options on CoinoSwap.",
    "Compare providers. Choose your swap.",
    "One platform. Multiple exchange offers.",
)
WEEKLY_GAINERS_CTAS = (
    "Swap for any of this week's Top 5 Gainers.",
    "Compare swap rates for this week's Top 5 Gainers.",
    "Which of this week's Top 5 Gainers would you swap for?",
    "Swap into this week's Top 5 Gainers.",
    "Explore this week's Top 5 Gainers on CoinoSwap.",
)
# Start with the first approved CTA on the next scheduled Friday.
WEEKLY_GAINERS_START = date(2026, 12, 18)

PLATFORM_OFFSETS = {"facebook": 0, "telegram": 3, "instagram": 6, "x": 9}
SERIES_OFFSETS = {"daily-rates": 0, "why-swap": 4, "weekly-gainers": 8}


def select_cta(day, platform="facebook", series="daily-rates"):
    if isinstance(day, str):
        day = date.fromisoformat(day)
    if isinstance(day, datetime):
        day = day.date()
    if not isinstance(day, date):
        raise ValueError("CTA needs a calendar date")
    platform = {"twitter": "x"}.get(platform.lower(), platform.lower())
    if platform not in PLATFORM_OFFSETS or series not in SERIES_OFFSETS:
        raise ValueError("unknown CTA platform or series")
    if series == "weekly-gainers":
        week = (day - WEEKLY_GAINERS_START).days // 7
        return WEEKLY_GAINERS_CTAS[week % len(WEEKLY_GAINERS_CTAS)]
    choices = SHORT_CTAS if platform == "x" else CTA_VARIANTS
    index = day.toordinal() + PLATFORM_OFFSETS[platform] + SERIES_OFFSETS[series]
    return choices[index % len(choices)]


def adapt_caption(text, day, platform, series, *, original_cta=None):
    """Replace only the CTA, preserving the story, features, links and tags."""
    selected = select_cta(day, platform, series)
    if original_cta:
        if text.count(original_cta) != 1:
            raise ValueError("expected one source CTA")
        return text.replace(original_cta, selected, 1)
    # Older immutable sources did not record the CTA separately.
    if series == "why-swap":
        import re
        pattern = r"(?m)^🔄 Ready to swap [A-Z]+\? Visit https://www\.coinoswap\.com$"
        matches = list(re.finditer(pattern, text))
        if len(matches) != 1:
            raise ValueError("legacy Why Swap CTA missing or ambiguous")
        return re.sub(pattern, lambda _: selected + "\n\n👉 https://www.coinoswap.com/", text)
    if series == "weekly-gainers":
        old = "Compare swap offers at coinoswap.com"
        if text.count(old) != 1:
            raise ValueError("legacy weekly CTA missing or ambiguous")
        return text.replace(old, selected + "\n👉 https://www.coinoswap.com/", 1)
    raise ValueError("source CTA required")
