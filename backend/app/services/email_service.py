"""EmailService: outgoing mail (EmailService lifeline in UC-01).

No mail server yet, so messages go to the server log. Swap the body of
`send_verification_email` for real SMTP later; callers stay the same.
"""

import logging

log = logging.getLogger("provena.email")


def send_verification_email(email: str, code: str) -> None:
    log.warning("Verification code for %s: %s", email, code)
