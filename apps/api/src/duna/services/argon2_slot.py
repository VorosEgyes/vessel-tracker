"""A megosztott Argon2-hely egy workeren belül.

**A natív Argon2 nem szakítható meg** → a foglalás csak akkor szabadul fel,
ha a számítás valóban befejeződött → **a login és a jelszócsere ugyanazt
a helyet használja**, hogy egy workeren egyszerre egy Argon2-feladat fusson.
"""

from __future__ import annotations


class Argon2Slot:
    """Egy natív Argon2-számítás egyszerre egy workeren."""

    def __init__(self) -> None:
        self.busy = False

    def acquire(self) -> bool:
        """A hely lefoglalása; `False`, ha még egy feladat tartja."""
        if self.busy:
            return False
        self.busy = True
        return True

    def release(self) -> None:
        """A hely visszaadása a befejezett natív számítás után."""
        self.busy = False
