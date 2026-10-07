"""Property: redaction removes every secret value (SPEC §2.3, §15 'Secrets are redacted', §22)."""

from __future__ import annotations

from hypothesis import given
from hypothesis import strategies as st

from scanner.app.setup.verify_apis import redact

# Secrets never contain '*', so '***' can't recombine into a secret.
_secret = st.text(
    alphabet=st.characters(blacklist_characters="*", blacklist_categories=("Cs",)),
    min_size=4,
    max_size=40,
)
_text = st.text(max_size=60)


@given(_text, _secret, _text)
def test_embedded_secret_never_survives(prefix: str, secret: str, suffix: str) -> None:
    out = redact(prefix + secret + suffix, [secret])
    assert secret not in out
    assert "***" in out


@given(st.lists(st.tuples(_text, _secret), min_size=1, max_size=4), _text)
def test_no_secret_survives_among_many(parts: list[tuple[str, str]], tail: str) -> None:
    text = "".join(a + s for a, s in parts) + tail
    secrets = [s for _, s in parts]
    out = redact(text, secrets)
    for s in secrets:
        assert s not in out


@given(_text, _secret)
def test_text_without_secret_is_unchanged(text: str, secret: str) -> None:
    if secret in text:
        return
    assert redact(text, [secret]) == text
