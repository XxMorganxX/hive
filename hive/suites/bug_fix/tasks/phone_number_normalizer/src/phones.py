"""Normalizing the phone numbers people type into the contact form.

People write numbers with spaces, dots, dashes, slashes and brackets: "+44 20 7946 0958",
"(212) 555-0147", "212.555.0147". The CRM stores one form only, E.164 style: "+" then the
country code and the subscriber number, digits only.
"""

DEFAULT_COUNTRY_CODE = "1"
INTERNATIONAL_PREFIX = "00"
# Characters people use to group digits; they carry no meaning and are dropped.
SEPARATORS = frozenset(" .-/()+")
ASCII_DIGITS = frozenset("0123456789")
# E.164 allows at most 15 digits; shorter than 8 is never a complete number.
MIN_DIGITS = 8
MAX_DIGITS = 15


def normalize_phone(text: str, default_country_code: str = DEFAULT_COUNTRY_CODE) -> str | None:
    """Return the number in E.164 style ("+" and digits), or None if it is not a valid number.

    - Separators (spaces, dots, dashes, slashes and brackets) are ignored wherever they appear.
    - A leading "+" means the number already starts with its country code:
      "+44 20 7946 0958" -> "+442079460958".
    - A leading "00" is the international prefix and means the same as "+":
      "0044 20 7946 0958" -> "+442079460958".
    - Any other number is national, and default_country_code is put in front:
      "(212) 555-0147" -> "+12125550147".
    - The number is invalid (None) if anything other than separators and the ASCII digits
      0-9 is left, including a "+" anywhere but at the start, or if the digits, country
      code included, number fewer than MIN_DIGITS or more than MAX_DIGITS.
    """
    compact = "".join(ch for ch in text if ch not in SEPARATORS)
    if compact.startswith("+"):
        digits = compact[1:]
    elif compact.startswith(INTERNATIONAL_PREFIX):
        digits = compact[len(INTERNATIONAL_PREFIX):]
    else:
        digits = default_country_code + compact
    if not digits or any(ch not in ASCII_DIGITS for ch in digits):
        return None
    if not MIN_DIGITS <= len(digits) <= MAX_DIGITS:
        return None
    return "+" + digits
