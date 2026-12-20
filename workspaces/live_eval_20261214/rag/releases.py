"""Shared identity for structured economic releases in WSCN flashes and calendar."""
import re
import unicodedata
from decimal import Decimal

WINDOW_SECONDS = 900
_VALUE = r'([+-]?\d+(?:\.\d+)?)(%|万|亿|万人|人|个基点)?'
_CALENDAR = re.compile(r'^([^|]+)\|今值=' + _VALUE + r'(?=\||$)')
_DAILY = re.compile(r'^(.+?)\s+公布\s+' + _VALUE + r'(?=\s|$)')
_FLASH = re.compile(r'^(.+?)\s+' + _VALUE + r'(?=\s*[,。]?\s*(?:市场预期|预期|前值|$))')
_PRICE = re.compile(r'(.+?\d{1,2}月)(?:未季调|季调后)?(?:核心)?(cpi|ppi)(?:\([^)]*\))?(?:同比|环比|年率|月率)$')


def release(body):
    """Return JSON-compatible keys. Unknown prose has no inferred identity."""
    text = unicodedata.normalize("NFKC", body).strip().lower().replace('−', '-')
    text = re.sub(r'^【[^】]+】\s*', '', text)
    m = _CALENDAR.match(text) or _DAILY.match(text) or _FLASH.match(text)
    if not m:
        return None
    name, number, unit = m.groups()
    name = re.sub(r'\s+', '', name)
    if re.search(r'预计|预测|预期|前瞻|将公布', name):
        return None
    price = _PRICE.fullmatch(name)
    batch = ':'.join(price.groups()) if price else name
    return dict(batch=batch, metric=name, value=str(Decimal(number).normalize() or 0) + (unit or ''))


def same_print(key, published, recent):
    return bool(key and published is not None and any(
        item.get('release') == key and item.get('published') is not None
        and abs(item['published'] - published) <= WINDOW_SECONDS for item in recent
    ))
