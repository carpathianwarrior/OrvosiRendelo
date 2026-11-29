import sys

from database.init_db import init_db
from menus.main_menu import MainMenu


def main() -> None:
    reset = "--reset" in sys.argv[1:]
    init_db(reset=reset)
    if reset:
        print("Az adatbázis alaphelyzetbe állt (a tesztadatok újra betöltve).")
    try:
        MainMenu().run()
    except (KeyboardInterrupt, EOFError):
        print()
    print("Viszlát!")


if __name__ == "__main__":
    main()

#pip install -r requirements.txt