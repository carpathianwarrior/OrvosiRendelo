from datetime import datetime
from typing import Callable, List, Optional, Tuple

from config import DATETIME_FORMAT

MenuEntry = Tuple[str, Callable[[], Optional[bool]]]


class Menu:

    def __init__(self, title: str, entries: List[MenuEntry], exit_label: str = "Vissza"):
        self.title = title
        self.entries = entries
        self.exit_label = exit_label

    def show(self) -> None:
        print(f"\n=== {self.title} ===")
        for number, (label, _) in enumerate(self.entries, start=1):
            print(f"  {number}. {label}")
        print(f"  0. {self.exit_label}")

    def run(self) -> None:
        while True:
            self.show()
            choice = input("Választás: ").strip()
            if choice == "0":
                return
            try:
                index = int(choice) - 1
            except ValueError:
                index = -1
            if 0 <= index < len(self.entries):
                if self.entries[index][1]():
                    return
            else:
                print("Érvénytelen választás, próbáld újra.")


def choose_from_list(title: str, labels: List[str], cancel_label: str = "Mégse") -> Optional[int]:
    print(f"\n--- {title} ---")
    for number, label in enumerate(labels, start=1):
        print(f"  {number}. {label}")
    print(f"  0. {cancel_label}")
    while True:
        choice = input("Választás: ").strip()
        if choice == "0":
            return None
        try:
            index = int(choice) - 1
        except ValueError:
            index = -1
        if 0 <= index < len(labels):
            return index
        print("Érvénytelen választás, próbáld újra.")


def confirm(question: str) -> bool:
    while True:
        answer = input(f"{question} (i/n): ").strip().lower()
        if answer in ("i", "igen"):
            return True
        if answer in ("n", "nem"):
            return False
        print("Kérlek, 'i' vagy 'n' választ adj.")


def prompt_datetime(prompt: str) -> Optional[datetime]:
    example = datetime.now().strftime(DATETIME_FORMAT)
    while True:
        raw = input(f"{prompt} (pl. {example}, üresen hagyva: mégse): ").strip()
        if not raw:
            return None
        try:
            return datetime.strptime(raw, DATETIME_FORMAT)
        except ValueError:
            print("Érvénytelen formátum. Használd az ÉÉÉÉ-HH-NN ÓÓ:PP alakot.")


def prompt_int(prompt: str, minimum: int = 1) -> Optional[int]:
    while True:
        raw = input(f"{prompt} (üresen hagyva: mégse): ").strip()
        if not raw:
            return None
        try:
            value = int(raw)
        except ValueError:
            print("Egész számot adj meg.")
            continue
        if value < minimum:
            print(f"Az értéknek legalább {minimum}-nak kell lennie.")
            continue
        return value


def prompt_text(prompt: str) -> Optional[str]:
    raw = input(f"{prompt} (üresen hagyva: mégse): ").strip()
    return raw or None