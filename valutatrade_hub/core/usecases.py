from datetime import datetime
from pathlib import Path

from .models import Portfolio, User, Wallet
from .utils import (
    Rates,
    format_amount,
    format_rate,
    normalize_currency,
    read_json,
    validate_amount,
    write_json,
)


class WalletService:
    """Управляет сеансом пользователя и операциями с портфелем"""

    def __init__(self, data_dir: Path = Path("data")):
        self.users = data_dir / "users.json"
        self.portfolios = data_dir / "portfolios.json"
        self.rates = data_dir / "rates.json"
        self.user: User | None = None

    def register(self, username: str, password: str) -> str:
        """Регистрирует пользователя и создаёт пустой портфель"""
        username = username.strip()
        users = read_json(self.users, [])
        if any(row["username"] == username for row in users):
            raise ValueError(f"Имя пользователя '{username}' уже занято")
        user_id = max((row["user_id"] for row in users), default=0) + 1
        user = User(user_id, username, "", "", datetime.now())
        user.change_password(password)
        users.append(
            {
                "user_id": user_id,
                "username": user.username,
                "hashed_password": user.hashed_password,
                "salt": user.salt,
                "registration_date": user.registration_date.isoformat(
                    timespec="seconds"
                ),
            }
        )
        portfolios = read_json(self.portfolios, [])
        if any(row["user_id"] == user_id for row in portfolios):
            raise ValueError("Проверьте идентификаторы в users.json и portfolios.json")
        write_json(self.portfolios, portfolios + [{"user_id": user_id, "wallets": {}}])
        try:
            write_json(self.users, users)
        except OSError:
            write_json(self.portfolios, portfolios)
            raise
        return (
            f"Пользователь '{username}' зарегистрирован (id={user_id}). "
            f"Войдите: login --username {username} --password ****"
        )

    def login(self, username: str, password: str) -> str:
        """Проверяет пароль и выполняет вход"""
        username = username.strip()
        for row in read_json(self.users, []):
            if row["username"] == username:
                try:
                    date = row["registration_date"]
                    row["registration_date"] = datetime.fromisoformat(date)
                    user = User(**row)
                except (KeyError, TypeError, ValueError):
                    raise ValueError("Неверные данные в users.json") from None
                if not user.verify_password(password):
                    raise ValueError("Неверный пароль")
                self.user = user
                return f"Вы вошли как '{username}'"
        raise ValueError(f"Пользователь '{username}' не найден")

    def _require_login(self):
        """Проверяет, что пользователь вошёл в систему"""
        if self.user is None:
            raise ValueError("Сначала выполните login")

    def _portfolio_record(self, portfolios):
        """Находит запись текущего пользователя в списке портфелей"""
        for record in portfolios:
            if record["user_id"] == self.user.user_id:
                return record
        raise ValueError("Портфель пользователя не найден")

    def _load_portfolio(self, record):
        """Собирает портфель из сохранённых балансов"""
        wallets = {
            code: Wallet(code, info["balance"])
            for code, info in record["wallets"].items()
        }
        return Portfolio(self.user, wallets, rates_path=self.rates)

    def show_portfolio(self, base: str = "USD") -> str:
        """Возвращает балансы и итог в выбранной валюте"""
        self._require_login()
        record = self._portfolio_record(read_json(self.portfolios, []))
        portfolio = self._load_portfolio(record)
        base = normalize_currency(base)
        values, total = portfolio.valuation(base)
        if not values:
            return "Портфель пуст"
        lines = [f"Портфель пользователя '{portfolio.user.username}' (база: {base}):"]
        for code, wallet in portfolio.wallets.items():
            value = values[code]
            balance = format_amount(wallet.balance, code)
            lines.append(f"- {code}: {balance} → {format_amount(value, base)} {base}")
        lines.extend(["-" * 33, f"ИТОГО: {format_amount(total, base)} {base}"])
        return "\n".join(lines)

    def buy(self, currency_code: str, amount: float) -> str:
        """Оформляет покупку и возвращает сведения о ней"""
        return self._trade(currency_code, amount, buying=True)

    def sell(self, currency_code: str, amount: float) -> str:
        """Оформляет продажу и возвращает сведения о ней"""
        return self._trade(currency_code, amount, buying=False)

    def _trade(self, currency_code, amount, *, buying):
        """Сохраняет сделку и показывает изменение баланса"""
        self._require_login()
        code = normalize_currency(currency_code)
        try:
            if isinstance(amount, bool):
                raise ValueError
            amount = float(amount)
        except (ValueError, TypeError, OverflowError):
            raise ValueError("'amount' должен быть положительным числом") from None
        validate_amount(amount)

        portfolios = read_json(self.portfolios, [])
        record = self._portfolio_record(portfolios)
        portfolio = self._load_portfolio(record)
        previous = portfolio.wallets.get(code)
        before = previous.balance if previous else 0.0
        if buying:
            rate, cost = portfolio.buy(code, amount)
            action = "Покупка"
            label = "Оценочная стоимость покупки"
        else:
            rate, cost = portfolio.sell(code, amount)
            action = "Продажа"
            label = "Оценочная выручка"

        wallet = portfolio.get_wallet(code)
        record["wallets"] = {
            key: {"balance": item.balance} for key, item in portfolio.wallets.items()
        }
        write_json(self.portfolios, portfolios)
        old_balance = format_amount(before, code, exact=True)
        new_balance = format_amount(wallet.balance, code, exact=True)
        return (
            f"{action} выполнена: {format_amount(amount, code, exact=True)} {code} "
            f"по курсу {format_rate(rate)} USD/{code}\n"
            f"Изменения в портфеле:\n- {code}: было {old_balance} "
            f"→ стало {new_balance}\n{label}: {format_amount(cost)} USD"
        )

    def get_rate(self, source: str, target: str) -> str:
        """Возвращает прямой и обратный курсы и время обновления"""
        source, target = normalize_currency(source), normalize_currency(target)
        rate, stamp = Rates(self.rates).get_rate(source, target)
        return (
            f"Курс {source}→{target}: {format_rate(rate)} "
            f"(обновлено: {stamp:%Y-%m-%d %H:%M:%S})\n"
            f"Обратный курс {target}→{source}: {format_rate(1 / rate)}"
        )
