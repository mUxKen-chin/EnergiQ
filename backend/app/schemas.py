from typing import Optional

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

from .constants import PROVIDERS

PASSWORD_RULE = 'Password must be 8–128 characters and include at least one letter, one number and one symbol.'


def validate_password_policy(value: str) -> str:
    """Single password policy used by registration, password change, reset and restoration."""
    if (len(value) < 8 or len(value) > 128 or not any(c.isdigit() for c in value)
            or not any(c.isalpha() for c in value) or not any(not c.isalnum() for c in value)):
        raise ValueError(PASSWORD_RULE)
    if value.strip() != value:
        raise ValueError('Password must not start or end with spaces.')
    return value


class _NewPassword(BaseModel):
    new_password: str = Field(max_length=128)
    confirm_password: str = Field(max_length=128)

    @field_validator('new_password')
    @classmethod
    def _policy(cls, value: str):
        return validate_password_policy(value)

    @model_validator(mode='after')
    def _matches(self):
        if self.new_password != self.confirm_password:
            raise ValueError('Passwords do not match.')
        return self


def _clean_name(value: str) -> str:
    value = ' '.join(value.split())
    if len(value) < 2:
        raise ValueError('Enter your full name (at least 2 characters).')
    return value


class RegisterIn(BaseModel):
    full_name: str = Field(max_length=120)
    email: EmailStr
    password: str = Field(max_length=128)

    _name = field_validator('full_name')(lambda cls, v: _clean_name(v))
    _pw = field_validator('password')(lambda cls, v: validate_password_policy(v))


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


def check_customer_id(provider: str, customer_id: str):
    length = PROVIDERS[provider]['customer_id_length']
    if not customer_id.isdigit() or len(customer_id) != length:
        raise ValueError(f'{provider} Customer IDs must contain exactly {length} digits.')


class BuildingIn(BaseModel):
    building_name: str = Field(max_length=120)
    customer_id: str = Field(max_length=20)
    provider: str = Field(pattern=r'^(LESCO|FESCO)$')
    city: str = Field(default='', max_length=80)

    @field_validator('building_name')
    @classmethod
    def _name(cls, value: str):
        value = ' '.join(value.split())
        if not value:
            raise ValueError('Enter a building name.')
        return value

    @field_validator('customer_id')
    @classmethod
    def _strip(cls, value: str):
        return value.replace(' ', '').strip()

    @field_validator('city')
    @classmethod
    def _city(cls, value: str):
        return ' '.join(value.split())

    @model_validator(mode='after')
    def _customer_id(self):
        check_customer_id(self.provider, self.customer_id)
        return self


class BuildingPatch(BaseModel):
    building_name: Optional[str] = Field(default=None, max_length=120)
    customer_id: Optional[str] = Field(default=None, max_length=20)
    provider: Optional[str] = Field(default=None, pattern=r'^(LESCO|FESCO)$')
    city: Optional[str] = Field(default=None, max_length=80)
    status: Optional[str] = Field(default=None, pattern=r'^(ACTIVE|INACTIVE)$')

    @field_validator('building_name')
    @classmethod
    def _name(cls, value):
        if value is None:
            return value
        value = ' '.join(value.split())
        if not value:
            raise ValueError('Enter a building name.')
        return value

    @field_validator('customer_id')
    @classmethod
    def _strip(cls, value):
        return value.replace(' ', '').strip() if value is not None else value


class PasswordChange(_NewPassword):
    current_password: str = Field(min_length=1, max_length=128)


class ProfilePatch(BaseModel):
    full_name: str = Field(max_length=120)
    _name = field_validator('full_name')(lambda cls, v: _clean_name(v))


class AdminStatusPatch(BaseModel):
    # Administrators can suspend (INACTIVE) and lift a suspension (ACTIVE). They can never
    # set or lift DEACTIVATED: that state belongs to the account owner.
    status: str = Field(pattern=r'^(ACTIVE|INACTIVE)$')


class AccountDeactivationIn(BaseModel):
    password: str = Field(min_length=1, max_length=128)
    reason: Optional[str] = Field(default=None, max_length=120)
    rating: Optional[int] = Field(default=None, ge=1, le=5)
    additional_feedback: Optional[str] = Field(default=None, max_length=2000)


class EmailIn(BaseModel):
    email: EmailStr


class OtpVerifyIn(BaseModel):
    email: EmailStr
    otp: str = Field(pattern=r'^\d{6}$')


class PasswordResetCompleteIn(_NewPassword):
    reset_token: str = Field(min_length=20, max_length=200)


class RestoreCompleteIn(_NewPassword):
    restore_token: str = Field(min_length=20, max_length=200)
