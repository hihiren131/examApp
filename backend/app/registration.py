"""ISO-backed signup reference data and validation (no external runtime calls)."""
import re
from functools import lru_cache

import phonenumbers
import pycountry
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

COUNTRIES = {c.alpha_2: c.name for c in pycountry.countries}
# ISO 3166-2 defines administrative subdivisions; use the top-level entries.
# A country with no entries has no required subdivision.
@lru_cache(maxsize=None)
def subdivisions(country: str) -> dict[str, str]:
    entries = pycountry.subdivisions.get(country_code=country) or []
    return {s.code: ("Gujarat" if s.code == "IN-GJ" else s.name)
            for s in entries if s.parent_code is None}


def country_options():
    return [{"code": code, "name": name}
            for code, name in sorted(COUNTRIES.items(), key=lambda item: item[1].casefold())]


def state_options(country: str):
    return [{"code": code, "name": name}
            for code, name in sorted(subdivisions(country).items(), key=lambda item: item[1].casefold())]


class Registration(BaseModel):
    # Reject attempts to include a role or any other unexpected fields.
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=3, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{2,63}$")
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr = Field(max_length=320)
    phone: str = Field(min_length=3, max_length=40)
    password: str = Field(min_length=12, max_length=128)
    country: str = Field(min_length=2, max_length=2)
    state: str | None = Field(default=None, max_length=8)
    otp: str | None = Field(default=None, pattern=r"^[0-9]{6}$")
    captcha_token: str | None = Field(default=None, max_length=2048)

    @field_validator("username", "name", "email", "phone", "country", "state", mode="before")
    @classmethod
    def trim(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("name")
    @classmethod
    def valid_name(cls, value):
        if not re.fullmatch(r"[A-Za-z][A-Za-z .'-]*", value):
            raise ValueError("Use English letters, spaces, periods, apostrophes or hyphens only.")
        return value

    @field_validator("password")
    @classmethod
    def valid_password(cls, value):
        if not value.strip():
            raise ValueError("Password cannot contain only whitespace.")
        return value

    @field_validator("country")
    @classmethod
    def valid_country(cls, value):
        value = value.upper()
        if value not in COUNTRIES:
            raise ValueError("Select a valid country.")
        return value

    @model_validator(mode="after")
    def validate_location_and_phone(self):
        states = subdivisions(self.country)
        if states:
            if not self.state or self.state not in states:
                raise ValueError("Select a valid state or region for the selected country.")
        elif self.state is not None:
            raise ValueError("The selected country has no listed states or regions.")
        # Local numbers use the selected country; + followed by an international
        # number is also accepted. Store canonical E.164, not formatting.
        if not re.fullmatch(r"[+0-9() .-]+", self.phone):
            raise ValueError("Enter a valid phone number.")
        try:
            number = phonenumbers.parse(self.phone, self.country)
        except phonenumbers.NumberParseException:
            raise ValueError("Enter a valid phone number.") from None
        if not phonenumbers.is_valid_number(number) or number.extension:
            raise ValueError("Enter a valid phone number including country code if needed.")
        self.phone = phonenumbers.format_number(number, phonenumbers.PhoneNumberFormat.E164)
        return self
