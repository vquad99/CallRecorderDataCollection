"""A participant's bank and UPI details, to pay them (D-176).

The bank details are the account holder's name, the account number and the IFSC code, given
together; the UPI ID stands on its own. All four are stored as one encrypted value
(`participants.payment_enc`), like the phone number and the email: the database never holds them
readable, and the audit log names a change, never the values.

A project with `payment_details_required` (on unless its admins turn it off) needs the bank
details or a UPI ID for every person added to it, by the form or a file, and on every correction
there, as the email (D-128): someone added before gets them with their next correction.

Who sees them: people who manage participants in the project, and the person's moderator (who
added them, D-174, or was given them, D-184, while still a moderator) see them whole; anyone else
who sees the person's profile (the moderator of a task with them) sees the account's last four
digits and the UPI ID masked; nobody else sees anything. Where the project keeps the person's
phone number from a moderator, a UPI ID holding a number is shown by its bank only (D-187).
The Payments download (payments.manage) has them whole, to pay from. Removing a participant
removes them.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, replace

from app.core.errors import AppError
from app.modules.auth.security import FieldCipher
from app.modules.projects.models import Project

MASK = "••••"
MAX_HOLDER = 100
MAX_UPI = 100
_ACCOUNT = re.compile(r"^[0-9]{9,18}$")
# Four letters, a zero, then six letters or digits (the RBI's format): SBIN0001234.
_IFSC = re.compile(r"^[A-Z]{4}0[A-Z0-9]{6}$")
# The handle, an @ and the bank's name: asha.k@okaxis, 9876543210@ybl.
_UPI = re.compile(r"^[A-Za-z0-9._-]{2,256}@[A-Za-z][A-Za-z0-9.-]{1,63}$")
# A phone-like number in a UPI handle: a mobile number is the most common handle (D-187).
_NUMBER = re.compile(r"[0-9]{8,}")

REQUIRED = "Add the bank details or a UPI ID: this project needs one to pay the participant."


@dataclass(frozen=True)
class PaymentDetails:
    account_holder: str = ""
    account_number: str = ""
    ifsc: str = ""
    upi_id: str = ""

    @property
    def empty(self) -> bool:
        return not (self.account_number or self.upi_id)


def _invalid(message: str, field: str) -> AppError:
    return AppError(
        message, code="INVALID_PAYMENT_DETAILS", status_code=422, details=[{"field": field}]
    )


def clean(
    account_holder: str | None,
    account_number: str | None,
    ifsc: str | None,
    upi_id: str | None,
) -> PaymentDetails:
    """The details as typed, checked: 422 INVALID_PAYMENT_DETAILS naming the field. Spaces in the
    account number are dropped and the IFSC code is upper-cased; empty values are none."""
    holder = " ".join((account_holder or "").split())
    number = re.sub(r"[\s-]", "", account_number or "")
    code = (ifsc or "").strip().upper()
    upi = (upi_id or "").strip()
    if holder or number or code:
        if not (holder and number and code):
            missing = "account_holder" if not holder else "account_number" if not number else "ifsc"
            raise _invalid(
                "Fill the account holder name, account number and IFSC code together.", missing
            )
        if len(holder) > MAX_HOLDER:
            raise _invalid(
                f"Account holder name: at most {MAX_HOLDER} characters.", "account_holder"
            )
        if not _ACCOUNT.fullmatch(number):
            raise _invalid("Account number: 9 to 18 digits.", "account_number")
        if not _IFSC.fullmatch(code):
            raise _invalid("IFSC code: 11 characters, like SBIN0001234.", "ifsc")
    if upi and (len(upi) > MAX_UPI or not _UPI.fullmatch(upi)):
        raise _invalid("UPI ID: like name@bank.", "upi_id")
    return PaymentDetails(holder, number, code, upi)


def require(details: PaymentDetails, project: Project) -> None:
    """422 PAYMENT_DETAILS_REQUIRED when the project needs details and there are none."""
    if project.payment_details_required and details.empty:
        raise AppError(REQUIRED, code="PAYMENT_DETAILS_REQUIRED", status_code=422)


def seal(cipher: FieldCipher, details: PaymentDetails) -> str | None:
    """The value stored: None when there are no details."""
    if details.empty:
        return None
    return cipher.encrypt(json.dumps(asdict(details), separators=(",", ":")))


def read(cipher: FieldCipher, stored: str | None) -> PaymentDetails:
    if not stored:
        return PaymentDetails()
    values = json.loads(cipher.decrypt(stored))
    return PaymentDetails(**{k: str(values.get(k) or "") for k in PaymentDetails.__annotations__})


def holds_number(details: PaymentDetails) -> bool:
    """The UPI ID's handle holds a phone-like number (8 digits or more, as 9876543210@ybl)."""
    return bool(_NUMBER.search(details.upi_id.partition("@")[0]))


def _masked_upi(upi_id: str) -> str:
    """The UPI ID's first two characters and its bank; only the bank when the handle holds a
    number (two digits of a phone number are not shown, D-187)."""
    if not upi_id:
        return ""
    handle, _, bank = upi_id.partition("@")
    return f"{'' if _NUMBER.search(handle) else handle[:2]}{MASK}@{bank}"


def without_number(details: PaymentDetails) -> PaymentDetails:
    """The details whole but a UPI ID that holds a number, shown as its bank only (D-187)."""
    return replace(details, upi_id=_masked_upi(details.upi_id))


def masked(details: PaymentDetails) -> PaymentDetails:
    """What someone who sees the person but not their details is shown: the account's last four
    digits, the UPI ID's first two characters and its bank."""
    return PaymentDetails(
        account_number=f"{MASK}{details.account_number[-4:]}" if details.account_number else "",
        upi_id=_masked_upi(details.upi_id),
    )
