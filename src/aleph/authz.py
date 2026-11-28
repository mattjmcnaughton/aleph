"""Authorization predicates over the resolved user (AL-021, TDD §7/D14).

Admin status is derived from the user's email domain rather than stored: the
email is refreshed from the identity provider on every sign-in
(:meth:`aleph.services.auth.AuthService.sign_in`), and an unverified email is
dropped before it is stored (:func:`aleph.auth.fetch_identity`), so
classification self-heals and needs no migration or management UI. The trust
anchor is the OIDC provider's verified ``email`` claim (TDD §7).

Adapted from habagou's ``authz`` module; aleph has no guest accounts, so the
only gate is the email domain. The admin domains are passed in (rather than read
from a module-level singleton) so callers can classify against any config and
the predicate stays trivially testable — AL-042 (admin rate-limit exemption) and
AL-052 (picker enforcement) consume this.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from aleph.config import Settings
    from aleph.models import User


def is_admin(user: User, settings: Settings) -> bool:
    """Whether ``user`` belongs to the admin class.

    True iff the user has an email whose domain — the part after the final
    ``@``, compared case-insensitively and exactly (no subdomain or suffix
    matching) — is one of ``settings.admin_email_domain_set``. A missing email
    (the provider dropped an unverified one) or an address with no ``@`` is
    never an admin. Neither is a request an API key authenticated: a key
    gets regular learner powers only, whoever owns it.
    """
    if user.acting_by_api_key:
        return False
    return _is_admin_email(user.email, settings)


def may_create_account(email: str | None, settings: Settings) -> bool:
    """Whether a first sign-in with this verified ``email`` may create an account.

    Request access (docs/access-requests.md): sign-up is closed. Only an email
    in ``ALLOWED_EMAILS`` (``*`` admits anyone) or in an admin domain gets a new
    account; everyone else is sent to the landing page to Request access. An
    existing account is never checked, so it keeps its access. A missing
    email (the provider dropped an unverified one) is admitted only by ``*``.
    """
    allowed = settings.allowed_email_set
    if "*" in allowed:
        return True
    if not email:
        return False
    return email.strip().lower() in allowed or _is_admin_email(email, settings)


def _is_admin_email(email: str | None, settings: Settings) -> bool:
    if not email or "@" not in email:
        return False
    domain = email.rsplit("@", 1)[1].lower()
    return domain in settings.admin_email_domain_set


def can_report_bug(user: User, settings: Settings) -> bool:
    """Whether ``user`` has Report bug: their verified email is listed in
    ``REPORT_BUG_EMAILS`` (compared case-insensitively). Admin status and
    everything else play no part; a missing email never matches."""
    return bool(user.email) and user.email.lower() in settings.report_bug_email_set
