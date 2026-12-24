import builtins
import getpass

from cryptography.fernet import Fernet
import pytest

from mina_central import history, history_admin


@pytest.fixture(autouse=True)
def account(monkeypatch):
    cipher = Fernet(Fernet.generate_key())

    class Account:
        def protect(self, key):
            return cipher.encrypt(key)

        def unprotect(self, protected):
            return cipher.decrypt(protected)

    monkeypatch.setattr(history, "WindowsAccountProtector", Account)


def test_admin_backup_restore_and_erasure_without_echoing_phrase(
    monkeypatch, tmp_path, capsys
) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    backup = tmp_path / "backup"
    phrase = "frase de recuperacio privada"
    secret_inputs = iter((phrase, phrase, "wrong phrase", phrase))
    monkeypatch.setattr(getpass, "getpass", lambda prompt: next(secret_inputs))
    monkeypatch.setattr(builtins, "input", lambda prompt: "RESTAURA")
    first = history.EncryptedHistory(source)
    first.append(first.snapshot().generation, "pregunta privada", "resposta privada")
    second = history.EncryptedHistory(target)
    second.append(second.snapshot().generation, "old", "data")
    before = target.read_bytes()

    assert history_admin.main(["--history", str(source), "export", str(backup)]) == 0
    assert history_admin.main(["--history", str(target), "restore", str(backup)]) == 1
    assert target.read_bytes() == before
    assert history_admin.main(["--history", str(target), "restore", str(backup)]) == 0
    assert second.snapshot().turns == (history.Turn("pregunta privada", "resposta privada"),)
    monkeypatch.setattr(builtins, "input", lambda prompt: "ESBORRA")
    assert history_admin.main(["--history", str(target), "erase"]) == 0
    assert second.snapshot().turns == ()
    output = capsys.readouterr()
    assert phrase not in output.out + output.err


def test_erase_requires_explicit_confirmation(monkeypatch, tmp_path):
    path = tmp_path / "history"
    store = history.EncryptedHistory(path)
    store.append(store.snapshot().generation, "hola", "bon dia")
    monkeypatch.setattr(builtins, "input", lambda prompt: "no")
    assert history_admin.main(["--history", str(path), "erase"]) == 2
    assert store.snapshot().turns == (history.Turn("hola", "bon dia"),)


def test_export_fails_if_password_input_cannot_be_hidden(monkeypatch, tmp_path):
    def unsafe_input(prompt):
        raise getpass.GetPassWarning("not hidden")

    monkeypatch.setattr(getpass, "getpass", unsafe_input)
    backup = tmp_path / "backup"
    assert history_admin.main(["--history", str(tmp_path / "history"), "export", str(backup)]) == 1
    assert not backup.exists()
