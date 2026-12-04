"""Fill the approved Daily Rates master layout with the date and live prices."""
import math
import os
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

BASE = Path(__file__).parent
OUTPUT_SIZE = (1920, 1080)
MONTHS = 'JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC'.split()
PRICE_ROWS = {'BTC': 281, 'ETH': 466, 'XMR': 652}
PRICE_LEFT, PRICE_RIGHT = 1370, 1810


def render(prices, date, output):
    path = BASE / 'assets/coinoswap_template.png'
    with Image.open(path) as raw:
        if raw.format != 'PNG' or raw.size != OUTPUT_SIZE:
            raise ValueError('Approved 1920x1080 Daily Rates PNG template required')
        image = raw.convert('RGB')
    fonts = Path(os.environ.get('COINOSWAP_FONT_DIR', '/usr/share/fonts/truetype/lato'))
    draw = ImageDraw.Draw(image)
    date_font = ImageFont.truetype(str(fonts / 'Lato-Regular.ttf'), 34)
    draw.text((142, 230), f'{date.day} {MONTHS[date.month-1]}',
              font=date_font, fill='white', anchor='lm')
    result = {}
    for symbol, y in PRICE_ROWS.items():
        price = float(prices[symbol])
        if isinstance(prices[symbol], bool) or not math.isfinite(price) or not 0 < price < 10000000:
            raise ValueError('Bad price for ' + symbol)
        label = '$' + f'{price:,.2f}'
        for size in range(76, 43, -1):
            face = ImageFont.truetype(str(fonts / 'Lato-Black.ttf'), size)
            if draw.textlength(label, font=face) <= PRICE_RIGHT - PRICE_LEFT:
                break
        else:
            raise ValueError('Price too wide for ' + symbol)
        draw.text((PRICE_RIGHT, y), label, font=face, fill='#FFA400', anchor='rm')
        result[symbol] = label
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    image.save(output, 'PNG', optimize=True)
    return result
