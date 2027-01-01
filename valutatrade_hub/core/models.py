import hashlib
import hmac
import math
import secrets
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from .utils import (
    Rates,
    RateUnavailable,
    format_amount,
    normalize_currency,
    validate_amount,
)


class User:
    """Хранит данные пользователя и проверяет пароль"""

    def __init__(
        self,
        user_id: int,
        username: str,
        hashed_password: str,
        salt: str,
        registration_date: datetime,
    ) -> None:
        self._user_id = user_id
        self.username = username
        self._hashed_password = hashed_password
        self._salt = salt
        self._registration_date = registration_date

    @property
    def user_id(self) -> int:
        return self._user_id

    @property
    def username(self) -> str:
        return self._username

    @username.setter
    def username(self, value: str) -> None:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Имя пользователя не может быть пустым")
        self._username = value.strip()

    @property
    def hashed_password(self) -> str:
        return self._hashed_password

    @property
    def salt(self) -> str:
        return self._salt

    @property
    def registration_date(self) -> datetime:
        return self._registration_date

    def get_user_info(self) -> None:
        """Выводит данные пользователя без пароля и соли"""
        print(f"ID: {self.user_id}")
        print(f"Имя пользователя: {self.username}")
        print(f"Дата регистрации: {self.registration_date.isoformat()}")

    @staticmethod
    def _hash_password(password: str, salt: str) -> str:
        """Хеширует пароль с солью пользователя"""
        return hashlib.sha256((password + salt).encode("utf-8")).hexdigest()

    def change_password(self, new_password: str) -> None:
        """Меняет пароль и создаёт новую соль"""
        if not isinstance(new_password, str) or len(new_password) < 4:
            raise ValueError("Пароль должен быть не короче 4 символов")
        salt = secrets.token_hex(16)
        self._hashed_password = self._hash_password(new_password, salt)
        self._salt = salt

    def verify_password(self, password: str) -> bool:
        """Сравнивает хеш введённого пароля с сохранённым"""
        candidate = self._hash_password(password, self.salt)
        return hmac.compare_digest(candidate, self.hashed_password)


class Wallet:
    """Хранит баланс в одной валюте"""

    def __init__(self, currency_code: str, balance: float = 0.0) -> None:
        self.currency_code = currency_code
        self.balance = balance

    @property
    def balance(self) -> float:
        return self._balance

    @balance.setter
    def balance(self, value: float) -> None:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise TypeError("Ожидается число типа int или float")
        if not math.isfinite(value):
            raise ValueError("Число должно быть конечным")
        if value < 0:
            raise ValueError("Баланс не может быть отрицательным")
        self._balance = float(value)

    def deposit(self, amount: float) -> None:
        """Пополняет кошелёк"""
        validate_amount(amount)
        self.balance = float(Decimal(str(self.balance)) + Decimal(str(amount)))

    def withdraw(self, amount: float) -> None:
        """Снимает деньги при достаточном балансе"""
        validate_amount(amount)
        if amount > self.balance:
            code = self.currency_code
            available = format_amount(self.balance, code, exact=True)
            required = format_amount(amount, code, exact=True)
            raise ValueError(
                f"Недостаточно средств: доступно {available} {code}, "
                f"требуется {required} {code}"
            )
        self.balance = float(Decimal(str(self.balance)) - Decimal(str(amount)))

    def get_balance_info(self) -> None:
        """Выводит баланс и код валюты"""
        balance = format_amount(self.balance, self.currency_code)
        print(f"Баланс: {balance} {self.currency_code}")


class Portfolio:
    """Объединяет кошельки одного пользователя"""

    def __init__(
        self,
        user: User,
        wallets: dict[str, Wallet] | None = None,
        *,
        rates_path: Path = Path("data/rates.json"),
    ) -> None:
        self._user = user
        self._user_id = user.user_id
        self._rates_path = rates_path
        self._wallets: dict[str, Wallet] = {}
        for code, wallet in (wallets or {}).items():
            code = normalize_currency(code)
            if code != normalize_currency(wallet.currency_code):
                raise ValueError("Ключ словаря не совпадает с валютой кошелька")
            self._add_wallet(code, wallet)

    @property
    def user(self) -> User:
        return self._user

    @property
    def wallets(self) -> dict[str, Wallet]:
        return self._wallets.copy()

    def _add_wallet(self, code: str, wallet: Wallet) -> None:
        """Добавляет кошелёк, если такой валюты ещё нет"""
        if code in self._wallets:
            raise ValueError(f"Кошелёк {code} уже существует")
        self._wallets[code] = wallet

    def add_currency(self, currency_code: str) -> None:
        """Создаёт пустой кошелёк для выбранной валюты"""
        code = normalize_currency(currency_code)
        self._add_wallet(code, Wallet(code))

    def get_wallet(self, currency_code: str) -> Wallet:
        """Возвращает кошелёк по коду валюты"""
        code = normalize_currency(currency_code)
        if code not in self._wallets:
            raise ValueError(
                f"У вас нет кошелька '{code}'. "
                "Он создаётся автоматически при первой покупке"
            )
        return self._wallets[code]

    def valuation(
        self, base_currency: str = "USD"
    ) -> tuple[dict[str, Decimal], Decimal]:
        """Возвращает стоимость каждого кошелька и итог в базовой валюте"""
        base = normalize_currency(base_currency)
        rates = Rates(self._rates_path)
        try:
            rates.get_rate(base, "USD")
        except RateUnavailable:
            raise ValueError(f"Неизвестная базовая валюта '{base}'") from None
        values = {}
        for code, wallet in self._wallets.items():
            rate, _ = rates.get_rate(code, base)
            values[code] = Decimal(str(wallet.balance)) * rate
        return values, sum(values.values(), Decimal(0))

    def get_total_value(self, base_currency: str = "USD") -> float:
        """Возвращает стоимость портфеля в базовой валюте"""
        _, total = self.valuation(base_currency)
        return float(total)

    def _get_price(self, code, amount):
        """Возвращает курс и стоимость сделки в USD"""
        try:
            rate, _ = Rates(self._rates_path).get_rate(code, "USD")
        except RateUnavailable:
            raise ValueError(f"Не удалось получить курс для {code}→USD") from None
        return rate, Decimal(str(amount)) * rate

    def _exchange(self, source, debit, code, credit):
        """Проверяет зачисление перед списанием средств"""
        wallet = self._wallets.get(code)
        balance = wallet.balance if wallet else 0.0

        updated = Wallet(code, balance)
        updated.deposit(credit)
        source.withdraw(debit)

        if wallet is None:
            self._add_wallet(code, updated)
        else:
            wallet.balance = updated.balance

    def buy(self, currency_code: str, amount: float) -> tuple[Decimal, Decimal]:
        """Покупает валюту за USD или пополняет счёт в USD"""
        code = normalize_currency(currency_code)
        validate_amount(amount)
        rate, cost = self._get_price(code, amount)
        if code == "USD":
            if code not in self._wallets:
                self.add_currency(code)
            self.get_wallet(code).deposit(amount)
        else:
            if "USD" not in self._wallets:
                raise ValueError(
                    "Сначала пополните USD: buy --currency USD --amount <сумма>"
                )
            self._exchange(self.get_wallet("USD"), float(cost), code, amount)
        return rate, cost

    def sell(self, currency_code: str, amount: float) -> tuple[Decimal, Decimal]:
        """Продаёт валюту за USD или снимает USD"""
        code = normalize_currency(currency_code)
        validate_amount(amount)
        wallet = self.get_wallet(code)
        rate, cost = self._get_price(code, amount)
        if code == "USD":
            wallet.withdraw(amount)
        else:
            self._exchange(wallet, amount, "USD", float(cost))
        return rate, cost
