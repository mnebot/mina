"""Administrative commands for encrypted conversation history."""

import argparse
import getpass
from pathlib import Path
import sys
import warnings

from mina_central.history import EncryptedHistory, HistoryError


def _phrase(confirm: bool = False) -> str:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            phrase = getpass.getpass("Frase de recuperació: ")
            if confirm and phrase != getpass.getpass("Repeteix la frase: "):
                raise HistoryError("Les frases no coincideixen")
    except (getpass.GetPassWarning, EOFError):
        raise HistoryError("No es pot llegir la frase de manera oculta") from None
    return phrase


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Gestió de l'historial xifrat de Mina")
    parser.add_argument("--history", required=True, type=Path, help="Fitxer d'historial")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("erase", help="Esborra l'historial actiu")
    export = commands.add_parser("export", help="Crea una còpia de recuperació xifrada")
    export.add_argument("backup", type=Path)
    restore = commands.add_parser("restore", help="Restaura una còpia de recuperació")
    restore.add_argument("backup", type=Path)
    arguments = parser.parse_args(argv)
    store = EncryptedHistory(arguments.history)
    try:
        if arguments.command == "erase":
            if input("Escriu ESBORRA per confirmar: ") != "ESBORRA":
                print("Operació cancel·lada.")
                return 2
            store.erase()
            print("Historial actiu esborrat; elimina les còpies externes separadament.")
        elif arguments.command == "export":
            backup = store.export_recovery(_phrase(confirm=True))
            with arguments.backup.open("xb") as file:
                file.write(backup)
            print("Còpia xifrada creada.")
        else:
            if input("Escriu RESTAURA per substituir l'historial actiu: ") != "RESTAURA":
                print("Operació cancel·lada.")
                return 2
            backup = arguments.backup.read_bytes()
            store.restore_recovery(backup, _phrase())
            print("Historial restaurat per al compte actual.")
    except HistoryError as error:
        print(f"Error d'historial: {error}", file=sys.stderr)
        return 1
    except FileExistsError:
        print("El fitxer de còpia ja existeix; no s'ha substituït.", file=sys.stderr)
        return 1
    except OSError:
        print("No es pot llegir o escriure el fitxer; comprova el camí i els permisos.", file=sys.stderr)
        return 1
    except (EOFError, KeyboardInterrupt):
        print("Operació cancel·lada.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
