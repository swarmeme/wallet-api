"""Minimal JSON-over-HTTP interface for the wallet store."""

from __future__ import annotations

import json
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

from .store import (
    AccountAlreadyExists,
    AccountNotFound,
    InsufficientFunds,
    InvalidAmount,
    InvalidTransfer,
    WalletError,
    WalletStore,
)


def make_handler(store: WalletStore) -> type[BaseHTTPRequestHandler]:
    class WalletHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            # Keep normal requests quiet; server errors are still returned as JSON.
            return

        def _json_response(self, status: HTTPStatus, body: dict) -> None:
            encoded = json.dumps(body).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def _body(self) -> dict:
            try:
                length = int(self.headers.get("Content-Length", "0"))
                value = json.loads(self.rfile.read(length))
            except (ValueError, json.JSONDecodeError) as exc:
                raise InvalidTransfer("request body must be valid JSON") from exc
            if not isinstance(value, dict):
                raise InvalidTransfer("request body must be a JSON object")
            return value

        @staticmethod
        def _account_id(path: str, suffix: str = "") -> str | None:
            prefix = "/accounts/"
            if not path.startswith(prefix) or not path.endswith(suffix):
                return None
            raw = path[len(prefix) : len(path) - len(suffix) if suffix else None]
            return unquote(raw) if raw and "/" not in raw else None

        def _handle_error(self, error: WalletError) -> None:
            status = HTTPStatus.BAD_REQUEST
            if isinstance(error, AccountNotFound):
                status = HTTPStatus.NOT_FOUND
            elif isinstance(error, AccountAlreadyExists):
                status = HTTPStatus.CONFLICT
            elif isinstance(error, InsufficientFunds):
                status = HTTPStatus.UNPROCESSABLE_ENTITY
            self._json_response(status, {"error": str(error)})

        def do_GET(self) -> None:
            path = urlparse(self.path).path
            account_id = self._account_id(path, "/balance")
            if account_id is None:
                self._json_response(HTTPStatus.NOT_FOUND, {"error": "route not found"})
                return
            try:
                self._json_response(
                    HTTPStatus.OK,
                    {"account_id": account_id, "balance_paise": store.balance(account_id)},
                )
            except WalletError as error:
                self._handle_error(error)

        def do_POST(self) -> None:
            path = urlparse(self.path).path
            try:
                body = self._body()
                if path == "/accounts":
                    self._json_response(HTTPStatus.CREATED, store.create_account(body.get("account_id")))
                    return
                account_id = self._account_id(path, "/deposits")
                if account_id is not None:
                    balance = store.deposit(account_id, body.get("amount_paise"))
                    self._json_response(
                        HTTPStatus.OK, {"account_id": account_id, "balance_paise": balance}
                    )
                    return
                if path == "/transfers":
                    self._json_response(
                        HTTPStatus.OK,
                        store.transfer(
                            body.get("from_account_id"),
                            body.get("to_account_id"),
                            body.get("amount_paise"),
                        ),
                    )
                    return
                self._json_response(HTTPStatus.NOT_FOUND, {"error": "route not found"})
            except WalletError as error:
                self._handle_error(error)

    return WalletHandler


def run(database_path: str, port: int) -> None:
    store = WalletStore(database_path)
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(store))
    print(f"Wallet API listening on http://127.0.0.1:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()

