"""Hash Bruno's password for APP_PASSWORD_HASH (run locally; the password is typed, never shown or saved).

Usage:
    python -m scripts.hash_password
"""

import getpass
import sys

from app.domain.auth import hash_password

MIN_LENGTH = 12


def main() -> int:
    password = getpass.getpass("Mot de passe : ")
    if len(password) < MIN_LENGTH:
        print(f"Trop court : {MIN_LENGTH} caractères au moins.", file=sys.stderr)
        return 1
    if getpass.getpass("Encore une fois : ") != password:
        print("Les deux saisies diffèrent.", file=sys.stderr)
        return 1
    print(hash_password(password))
    return 0


if __name__ == "__main__":
    sys.exit(main())
