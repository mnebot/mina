from concurrent.futures import ThreadPoolExecutor
import json
import os

from cryptography.fernet import Fernet, InvalidToken
import pytest

from mina_central import history


class Account:
    def __init__(self):
        self.fernet = Fernet(Fernet.generate_key())

    def protect(self, key):
        return self.fernet.encrypt(key)

    def unprotect(self, protected):
        try:
            return self.fernet.decrypt(protected)
        except InvalidToken:
            raise history.HistoryError("Cannot unlock history key") from None


def test_shared_history_persists_encrypted_and_context_is_bounded(tmp_path):
    path = tmp_path / "history"
    account = Account()
    first = history.EncryptedHistory(path, account)
    initial = first.snapshot()
    first.append(initial.generation, "primera pregunta", "primera resposta")
    first.append(initial.generation, "segona pregunta", "segona resposta")
    restarted = history.EncryptedHistory(path, account).snapshot()
    assert restarted.turns == (
        history.Turn("primera pregunta", "primera resposta"),
        history.Turn("segona pregunta", "segona resposta"),
    )
    assert restarted.context(max_messages=2) == [
        {"role": "user", "content": "segona pregunta"},
        {"role": "assistant", "content": "segona resposta"},
    ]
    assert restarted.context(max_chars=3) == []
    for managed in tmp_path.iterdir():
        data = managed.read_bytes()
        assert b"pregunta" not in data and b"resposta" not in data


def test_real_windows_dpapi_round_trip_for_current_account(tmp_path):
    if os.name != "nt":
        pytest.skip("DPAPI requires Windows")
    path = tmp_path / "history"
    first = history.EncryptedHistory(path)
    first.append(first.snapshot().generation, "hola", "bon dia")
    assert history.EncryptedHistory(path).snapshot().turns == (history.Turn("hola", "bon dia"),)
    assert b"hola" not in path.read_bytes()


@pytest.mark.parametrize("damage", ["wrong_account", "missing_key", "ciphertext"])
def test_missing_key_or_modified_history_fails_without_replacement(tmp_path, damage):
    path = tmp_path / "history"
    account = Account()
    store = history.EncryptedHistory(path, account)
    store.append(store.snapshot().generation, "private question", "private answer")
    envelope = json.loads(path.read_bytes())
    if damage == "missing_key":
        del envelope["protected_key"]
    elif damage == "ciphertext":
        envelope["ciphertext"] = envelope["ciphertext"][:-5] + "abcde"
    path.write_text(json.dumps(envelope), encoding="utf-8")
    before = path.read_bytes()
    other = history.EncryptedHistory(path, Account() if damage == "wrong_account" else account)
    with pytest.raises(history.HistoryError) as error:
        other.snapshot()
    assert "private" not in str(error.value)
    assert path.read_bytes() == before


def test_erasure_invalidates_inflight_interactions(tmp_path):
    store = history.EncryptedHistory(tmp_path / "history", Account())
    generation = store.snapshot().generation
    store.append(generation, "hola", "bon dia")
    store.erase()
    assert store.snapshot().context() == []
    with pytest.raises(history.HistoryChanged):
        store.append(generation, "stale", "response")
    assert store.snapshot().turns == ()


def test_concurrent_satellites_append_without_losing_turns(tmp_path):
    path = tmp_path / "history"
    account = Account()
    stores = [history.EncryptedHistory(path, account), history.EncryptedHistory(path, account)]
    generation = stores[0].snapshot().generation
    with ThreadPoolExecutor(max_workers=2) as workers:
        results = [
            workers.submit(store.append, generation, f"question {index}", f"answer {index}")
            for index, store in enumerate(stores)
        ]
        for result in results:
            result.result()
    assert set(stores[0].snapshot().turns) == {
        history.Turn("question 0", "answer 0"),
        history.Turn("question 1", "answer 1"),
    }


def test_recovery_reprotects_for_another_account_and_rejects_bad_backup(tmp_path, caplog):
    source_path = tmp_path / "source"
    target_path = tmp_path / "target"
    source_account = Account()
    target_account = Account()
    source = history.EncryptedHistory(source_path, source_account)
    target = history.EncryptedHistory(target_path, target_account)
    source.append(source.snapshot().generation, "secret question", "secret answer")
    old_target = target.snapshot()
    target.append(old_target.generation, "old", "contents")
    previous = target_path.read_bytes()
    phrase = "recovery phrase private"
    backup = source.export_recovery(phrase)
    assert b"secret question" not in backup and phrase.encode() not in backup
    modified = json.loads(backup)
    token = modified["ciphertext"]
    modified["ciphertext"] = token[:20] + ("A" if token[20] != "A" else "B") + token[21:]
    damaged = json.dumps(modified).encode("utf-8")
    for bad_backup, bad_phrase in ((backup, "wrong"), (damaged, phrase)):
        with pytest.raises(history.HistoryError) as error:
            target.restore_recovery(bad_backup, bad_phrase)
        assert phrase not in str(error.value)
        assert target_path.read_bytes() == previous
    target.restore_recovery(backup, phrase)
    assert target.snapshot().turns == (history.Turn("secret question", "secret answer"),)
    with pytest.raises(history.HistoryError):
        history.EncryptedHistory(target_path, source_account).snapshot()
    with pytest.raises(history.HistoryChanged):
        target.append(old_target.generation, "stale", "response")
    assert phrase not in caplog.text


def test_failed_atomic_write_does_not_replace_existing_history(monkeypatch, tmp_path):
    path = tmp_path / "history"
    store = history.EncryptedHistory(path, Account())
    generation = store.snapshot().generation
    before = path.read_bytes()

    def fail_replace(source, destination):
        raise OSError("private details")

    monkeypatch.setattr(history.os, "replace", fail_replace)
    with pytest.raises(history.HistoryError) as error:
        store.append(generation, "private", "details")
    assert "private" not in str(error.value)
    assert path.read_bytes() == before
    assert not list(tmp_path.glob("*.tmp"))
