import json
import math
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, localcontext
from pathlib import Path
from tempfile import NamedTemporaryFile

RATES_TTL = timedelta(minutes=5)
CRYPTO_CURRENCIES = {"BTC", "ETH"}
EXCHANGE_RATES = {
    "USD": Decimal("1"),
    "EUR": Decimal("1.10"),
    "BTC": Decimal("60000"),
    "ETH": Decimal("3720"),
    "RUB": Decimal("0.011"),
}


def format_amount(value, code="USD", *, exact=False):
    """Показывает минимум два знака для денег и четыре для криптовалют"""
    value = Decimal(str(value))
    places = 4 if code in CRYPTO_CURRENCIES else 2
    if exact:
        places = max(places, -value.as_tuple().exponent)
    elif value and value.adjusted() < -places:
        return format_rate(value)
    with localcontext(rounding=ROUND_HALF_UP):
        return f"{value:,.{places}f}"


def format_rate(rate):
    """Выводит курс без экспоненты и лишних нулей"""
    with localcontext(rounding=ROUND_HALF_UP):
        text = f"{rate:,.8f}"
    if rate and text == "0.00000000":
        return f"{rate:.{2 - rate.adjusted()}f}"
    whole, fraction = text.split(".")
    return whole + "." + fraction.rstrip("0").ljust(2, "0")


def validate_amount(amount):
    """Проверяет сумму до обращения к кошельку"""
    if isinstance(amount, bool) or not isinstance(amount, (int, float)):
        raise TypeError("Ожидается число типа int или float")
    if not math.isfinite(amount) or amount <= 0:
        raise ValueError("'amount' должен быть положительным числом")


def read_json(path: Path, default):
    """Читает JSON или возвращает значение по умолчанию, если файла нет"""
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return default
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError(f"Неверный формат файла {path.name}") from None
    if not isinstance(data, type(default)):
        raise ValueError(f"Неверный формат файла {path.name}")
    return data


def write_json(path: Path, data) -> None:
    """Заменяет файл JSON после записи новых данных"""
    text = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    f = NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf-8")
    temp = Path(f.name)
    try:
        with f:
            f.write(text + "\n")
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def normalize_currency(code: str) -> str:
    """Проверяет код валюты и переводит его в верхний регистр"""
    if not isinstance(code, str):
        raise ValueError("Укажите код валюты латинскими буквами")
    code = code.strip()
    if not code.isascii() or not code.isalpha():
        raise ValueError("Укажите код валюты латинскими буквами")
    return code.upper()


class RateUnavailable(ValueError):
    """Ошибка при отсутствии курса для валютной пары"""


class Rates:
    """Берёт курсы из кеша или использует фиксированные значения"""

    def __init__(self, path: Path = Path("data/rates.json")):
        self.path = path
        self.cache = read_json(path, {})
        self.now = datetime.now().astimezone()

    def _read_cached_rate(self, key):
        """Возвращает курс из кеша, если прошло меньше пяти минут"""
        try:
            entry = self.cache[key]
            stamp = datetime.fromisoformat(entry["updated_at"]).astimezone()
            rate = float(entry["rate"])
            age = self.now - stamp
            if 0 < rate < float("inf") and timedelta() <= age < RATES_TTL:
                return Decimal(str(rate)), stamp
        except (KeyError, TypeError, ValueError, OverflowError):
            pass
        return None

    def _find_rate(self, source, target):
        """Ищет прямой и обратный курсы в кеше"""
        direct = self._read_cached_rate(f"{source}_{target}")
        if direct:
            return direct
        reverse = self._read_cached_rate(f"{target}_{source}")
        if reverse:
            rate, updated_at = reverse
            return 1 / rate, updated_at
        return None

    def _usd_rate(self, code):
        """Возвращает курс к USD и при необходимости обновляет кеш"""
        if code == "USD":
            return Decimal(1), self.now
        cached = self._find_rate(code, "USD")
        if cached:
            return cached

        rate = EXCHANGE_RATES[code]
        stamp = self.now.isoformat(timespec="seconds")
        self.cache[f"{code}_USD"] = {"rate": float(rate), "updated_at": stamp}
        self.cache.update(source="Stub", last_refresh=stamp)
        write_json(self.path, self.cache)
        return rate, self.now

    def get_rate(self, source: str, target: str) -> tuple[Decimal, datetime]:
        """Возвращает курс и время его обновления"""
        try:
            if source == target:
                if source not in EXCHANGE_RATES:
                    self._usd_rate(source)
                return Decimal(1), self.now

            if "USD" not in (source, target):
                cached = self._find_rate(source, target)
                if cached:
                    return cached

            source_rate, source_date = self._usd_rate(source)
            target_rate, target_date = self._usd_rate(target)
            return source_rate / target_rate, min(source_date, target_date)
        except KeyError:
            raise RateUnavailable(
                f"Курс {source}→{target} недоступен. Повторите попытку позже"
            ) from None
