import shlex

from ..core.usecases import WalletService

COMMANDS = {
    "register": ("--username", "--password"),
    "login": ("--username", "--password"),
    "show-portfolio": ("--base",),
    "buy": ("--currency", "--amount"),
    "sell": ("--currency", "--amount"),
    "get-rate": ("--from", "--to"),
}
HELP = """register --username <имя> --password <пароль> - регистрация
login --username <имя> --password <пароль> - вход
show-portfolio [--base <валюта>] - показать портфель
buy --currency USD --amount <сумма> - пополнить счёт в USD
buy --currency <валюта> --amount <количество> - купить валюту за USD
sell --currency <валюта> --amount <количество> - продать валюту или снять USD
get-rate --from <валюта> --to <валюта> - узнать курс
help - справочная информация
exit - выход из программы"""


def execute(service: WalletService, line: str) -> str:
    """Разбирает и выполняет команду"""
    try:
        tokens = shlex.split(line)
    except ValueError:
        raise ValueError("Проверьте кавычки и обратные слеши в команде") from None
    if not tokens:
        return ""
    command, *args = tokens
    if command == "help" and args:
        raise ValueError("Команда help не принимает аргументы")
    if command == "help":
        return HELP
    if command not in COMMANDS:
        raise ValueError("Неизвестная команда. Введите help")
    flags = COMMANDS[command]
    options = {}
    for i in range(0, len(args), 2):
        key = args[i]
        if key not in flags:
            raise ValueError("Неизвестный аргумент. Введите help")
        if key in options:
            raise ValueError(f"Аргумент {key} указан дважды")
        if i + 1 == len(args) or args[i + 1] in flags:
            raise ValueError(f"Укажите значение для {key}")
        options[key] = args[i + 1]
    if command == "show-portfolio":
        return service.show_portfolio(options.get("--base", "USD"))

    for flag in flags:
        if flag not in options:
            raise ValueError(f"Укажите обязательный аргумент {flag}")

    if command == "register":
        return service.register(options["--username"], options["--password"])
    if command == "login":
        return service.login(options["--username"], options["--password"])
    if command == "buy":
        return service.buy(options["--currency"], options["--amount"])
    if command == "sell":
        return service.sell(options["--currency"], options["--amount"])
    return service.get_rate(options["--from"], options["--to"])


def main() -> None:
    """Принимает команды до выхода из программы"""
    service = WalletService()
    print("ValutaTrade Hub\nВведите help для списка команд или exit для выхода")
    while True:
        try:
            line = input("> ").strip()
            if line == "exit":
                return
            if line:
                print(execute(service, line))
        except (KeyboardInterrupt, EOFError):
            return
        except ValueError as error:
            print(error)
        except OSError:
            print("Не удалось прочитать или сохранить данные в папке data")
        except (KeyError, TypeError, AttributeError):
            print("Проверьте структуру JSON-файлов в папке data")
        except OverflowError:
            print("Слишком большое число")
