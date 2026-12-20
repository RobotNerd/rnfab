"""Hide known secret values in text before it is printed.

A service might echo a secret in an error or an answer, as it is, URL-encoded, or JSON-escaped, so each form is hidden.
"""

import json
import os
import urllib.parse

from rnfab import expected
from rnfab.env import EnvError, find_env_path, load_env

# A shorter value, such as a chat id, would also hide ordinary words, so it's left alone.
MIN_SECRET_LENGTH = 8
MASK = "***"


class Redactor:
    def __init__(self, secrets=()):
        forms = set()
        for secret in secrets:
            if not isinstance(secret, str) or len(secret) < MIN_SECRET_LENGTH:
                continue
            # A webhook URL's path holds its token, which a service might echo without the rest.
            parts = [secret, *(urllib.parse.urlsplit(secret).path.split("/") if "://" in secret else [])]
            for part in parts:
                if len(part) >= MIN_SECRET_LENGTH:
                    forms.update(
                        (
                            part,
                            urllib.parse.quote(part),
                            urllib.parse.quote(part, safe=""),
                            urllib.parse.quote_plus(part),
                            json.dumps(part)[1:-1],
                        )
                    )
        # The longest first, so a form that holds another is hidden whole.
        self.forms = sorted(forms, key=len, reverse=True)

    @classmethod
    def for_repo(cls, repo_root, names=expected.ENV_KEYS):
        """Hide the values the repo's .env and the environment give for `names`."""
        try:
            values = load_env(find_env_path(repo_root))
        except (EnvError, OSError, ValueError):
            values = dict(os.environ)
        return cls(values.get(name) for name in names)

    def __call__(self, text):
        for form in self.forms:
            text = text.replace(form, MASK)
        return text
