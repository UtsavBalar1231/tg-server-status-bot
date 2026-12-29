"""The few calls of the Telegram Bot API that are needed, with retries."""

import json
import logging
import ssl
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from http.client import HTTPException
from typing import Any

log = logging.getLogger(__name__)


class TelegramError(Exception):
    """Telegram refused the request, or could not be reached. Never holds the token."""

    def __init__(self, text: str, permanent: bool) -> None:
        super().__init__(text)
        self.permanent = permanent


class MessageGoneError(TelegramError):
    """The message to edit does not exist any more, or is not ours."""


class Bot:
    def __init__(
        self,
        token: str,
        chat_id: int | str,
        *,
        thread_id: int = 0,
        api_url: str = "https://api.telegram.org",
        patience: float = 60,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._url = f"{api_url}/bot{token}/"
        self._token = token
        self._chat_id = chat_id
        self._thread_id = thread_id
        self._patience = patience
        self._sleep = sleep

    def send(self, html: str, silent: bool) -> int:
        """Post a message and return its number."""
        extra = {"message_thread_id": self._thread_id} if self._thread_id else {}
        message = self._call(
            "sendMessage", **self._text(html), disable_notification=silent, **extra
        )
        return int(message["message_id"])

    def edit(self, message_id: int, html: str) -> None:
        self._call("editMessageText", message_id=message_id, **self._text(html))

    def me(self) -> dict[str, Any]:
        return dict(self._call("getMe"))

    def chat(self) -> dict[str, Any]:
        return dict(self._call("getChat", chat_id=self._chat_id))

    def _text(self, html: str) -> dict[str, Any]:
        return {
            "chat_id": self._chat_id,
            "text": html,
            "parse_mode": "HTML",
            "link_preview_options": {"is_disabled": True},
        }

    def _call(self, method: str, **parameters: Any) -> Any:
        """Call until it works, Telegram refuses for good or the patience ends."""
        waited, pause = 0.0, 2.0
        while True:
            answer, wait = self._request(method, parameters)
            if answer.get("ok"):
                return answer["result"]
            description = str(answer.get("description", "no reason given"))
            if wait is None:
                if "message is not modified" in description:
                    return None
                raise self._refused(description, answer.get("parameters", {}))
            wait = max(wait, pause)
            if waited + wait > self._patience:
                raise TelegramError(f"Telegram: {description}", permanent=False)
            log.info("Telegram: %s, next try in %.0f s", description, wait)
            self._sleep(wait)
            waited, pause = waited + wait, pause * 2

    def _request(
        self, method: str, parameters: dict[str, Any]
    ) -> tuple[dict[str, Any], float | None]:
        """One request: the answer, and how long to wait before the next try if one makes sense."""
        request = urllib.request.Request(
            self._url + method,
            json.dumps(parameters).encode(),
            {"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                return json.load(response), None
        except urllib.error.HTTPError as error:
            code = error.code
            try:
                answer = json.load(error)
                answer.setdefault("description", f"HTTP {code}")
            except (OSError, ValueError, AttributeError):
                answer = {"description": f"HTTP {code}"}
            if code == 429:
                return answer, float(answer.get("parameters", {}).get("retry_after", 0))
            return answer, 0 if code >= 500 else None
        except (OSError, HTTPException, ValueError) as error:
            reason = getattr(error, "reason", None) or error
            if isinstance(reason, ssl.SSLCertVerificationError):
                text = f"no trust in the server: {reason.verify_message} (are the ca-certificates "
                return {"description": text + "installed and is the clock right?)"}, None
            text = str(reason).replace(self._token, "***") or type(error).__name__
            return {"description": f"cannot reach the server: {text}"}, 0

    @staticmethod
    def _refused(description: str, parameters: dict[str, Any]) -> TelegramError:
        text = description.lower()
        gone = ("message to edit not found", "message can't be edited", "message_id_invalid")
        if any(reason in text for reason in gone):
            return MessageGoneError(f"Telegram: {description}", permanent=False)
        hints = {
            "unauthorized": "the bot token is wrong or was revoked",
            "not found": "the bot token or the chat_id is wrong, or the bot is not in that chat",
            "bot was blocked": "start the bot in Telegram again",
            "bot was kicked": "add the bot to the chat again",
            "administrator rights": "make the bot an administrator that may post",
            "upgraded to a supergroup": f"now it is {parameters.get('migrate_to_chat_id')}",
        }
        hint = next((f" ({hint})" for key, hint in hints.items() if key in text), "")
        return TelegramError(f"Telegram: {description}{hint}", permanent=True)
