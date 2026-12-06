import tempfile
import threading
import unittest
from pathlib import Path

from wallet_api.store import InsufficientFunds, WalletStore


class WalletStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.store = WalletStore(Path(self.tempdir.name) / "wallet.db")
        self.store.create_account("alice")
        self.store.create_account("bob")

    def tearDown(self) -> None:
        self.tempdir.cleanup()

    def test_transfer_moves_money_between_accounts(self) -> None:
        self.store.deposit("alice", 1_000)

        transfer = self.store.transfer("alice", "bob", 275)

        self.assertEqual(transfer["from_balance_paise"], 725)
        self.assertEqual(transfer["to_balance_paise"], 275)
        self.assertEqual(self.store.balance("alice"), 725)
        self.assertEqual(self.store.balance("bob"), 275)

    def test_transfer_is_refused_when_balance_is_insufficient(self) -> None:
        self.store.deposit("alice", 100)

        with self.assertRaises(InsufficientFunds):
            self.store.transfer("alice", "bob", 101)

        self.assertEqual(self.store.balance("alice"), 100)
        self.assertEqual(self.store.balance("bob"), 0)

    def test_simultaneous_transfers_preserve_total_money(self) -> None:
        self.store.deposit("alice", 10_000)
        self.store.deposit("bob", 10_000)
        errors: list[Exception] = []
        barrier = threading.Barrier(4)

        def move_money(source: str, destination: str) -> None:
            try:
                barrier.wait()
                for _ in range(25):
                    self.store.transfer(source, destination, 10)
            except Exception as error:  # captured so the test can report thread failures
                errors.append(error)

        threads = [
            threading.Thread(target=move_money, args=("alice", "bob")),
            threading.Thread(target=move_money, args=("bob", "alice")),
            threading.Thread(target=move_money, args=("alice", "bob")),
            threading.Thread(target=move_money, args=("bob", "alice")),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(errors, [])
        self.assertEqual(self.store.balance("alice") + self.store.balance("bob"), 20_000)


if __name__ == "__main__":
    unittest.main()
