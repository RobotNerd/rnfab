"""Hide known secret values in text before it is printed.

A service might echo a secret in an error or an answer, as it is, URL-encoded, or JSON-escaped, so each form is hidden.
Build a Redactor with the secrets, and call it on each text that goes to a person. Never call it on a whole JSON
document: the keys and the structural values would change.
"""

import json
import os
import re
import urllib.parse

from rnfab import expected
from rnfab.env import EnvError, find_env_path, load_env

MASK = "***"
# A Discord webhook URL is /api/webhooks/<id>/<token>. The token is the secret, and the id is not.
DISCORD_WEBHOOK_PATH = re.compile(r"^/api(?:/v\d+)?/webhooks/\d+/([^/?#]+)")
# A percent escape or a JSON \u escape, whose hex digits a service might write in either case.
ESCAPE = re.compile(r"(%)([0-9A-Fa-f]{2})|(\\u)([0-9A-Fa-f]{4})")


class Redactor:
    def __init__(self, secrets=(), urls=()):
        """Hide each of `secrets` as it is, and each of `urls` whole, with the credential parts of its address."""
        values = {secret for secret in secrets if isinstance(secret, str) and secret}
        for url in urls:
            if isinstance(url, str) and url:
                values.update(url_secrets(url))
        forms = set()
        for value in values:
            forms.update(forms_of(value))
        forms.discard("")
        # The longest first, so a form that holds another is hidden whole.
        self.pattern = re.compile("|".join(re.escape(form) for form in sorted(forms, key=len, reverse=True)))

    @classmethod
    def for_repo(cls, repo_root):
        """Hide the secrets the repo's .env and the environment hold. It never raises, so no command depends on it."""
        try:
            values = {}
            try:
                values = load_env(find_env_path(repo_root))
            except (EnvError, OSError, ValueError):
                # A .env that can't be read is reported where it is read. The environment still has secrets.
                values = dict(os.environ)
            return cls(
                [values.get(name) for name in expected.SECRET_ENV_KEYS],
                [values.get(name) for name in expected.SECRET_URL_ENV_KEYS],
            )
        except Exception:  # noqa: BLE001 - redaction is a safeguard, and a fault in it must not stop what it guards
            return cls()

    def __call__(self, text):
        return self.pattern.sub(MASK, text) if self.pattern.pattern else text


def url_secrets(url):
    """Return the whole URL, and the parts of it that are credentials. A URL that can't be parsed is one secret."""
    parts = [url]
    try:
        split = urllib.parse.urlsplit(url)
        webhook = DISCORD_WEBHOOK_PATH.match(split.path)
        if webhook:
            parts.append(webhook.group(1))
        else:
            # The path of any other webhook may hold its token, so it's hidden as one string, not word by word.
            if len(split.path) > 1:
                parts.append(split.path)
            if split.query:
                parts.append(split.query)
        if split.password:
            parts.append(split.password)
    except ValueError:
        pass
    return parts


def forms_of(value):
    """Return a value as it is, URL-encoded, and JSON-escaped, with the escapes in both cases."""
    encoded = {value, urllib.parse.quote(value), urllib.parse.quote(value, safe=""), urllib.parse.quote_plus(value)}
    escaped = json.dumps(value)[1:-1]
    encoded.update((escaped, json.dumps(value, ensure_ascii=False)[1:-1], escaped.replace("/", "\\/")))
    forms = set()
    for form in encoded:
        forms.add(form)
        forms.add(ESCAPE.sub(lambda match: change_digits(match, str.lower), form))
        forms.add(ESCAPE.sub(lambda match: change_digits(match, str.upper), form))
    return forms


def change_digits(match, change):
    prefix, digits = (match.group(1), match.group(2)) if match.group(1) else (match.group(3), match.group(4))
    return prefix + change(digits)
