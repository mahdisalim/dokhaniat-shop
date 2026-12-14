from datetime import datetime
from pydantic import BaseModel, EmailStr, Field

class RegisterIn(BaseModel):
    email: EmailStr | None = None
    phone: str | None = None
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(default="", max_length=255)

class RegisterPendingOut(BaseModel):
    ok: bool = True
    channel: str
    expires_in_sec: int
    dev_code: str | None = None
    resend_after_sec: int = 60
    message: str = "کد تأیید ارسال شد"

class VerifyIn(BaseModel):
    email: EmailStr | None = None
    phone: str | None = None
    identifier: str | None = None
    code: str
    full_name: str = ""

class ResendIn(BaseModel):
    email: EmailStr | None = None
    phone: str | None = None
    identifier: str | None = None

class LoginIn(BaseModel):
    # identifier accepts email or Iranian phone; `email` kept for admin and older clients
    identifier: str | None = None
    email: str | None = None
    password: str

class TokenOut(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    role: str
    user_id: int
    full_name: str

class UserOut(BaseModel):
    id: int
    realm: str = "customer"
    created_at: datetime | None = None
    email: str | None = None
    phone: str | None = None
    full_name: str
    role: str
    is_active: bool
    email_verified: bool = False
    phone_verified: bool = False
    has_password: bool = False

    class Config:
        from_attributes = True

class RefreshIn(BaseModel):
    refresh_token: str

class PasswordChangeIn(BaseModel):
    current_password: str | None = None
    new_password: str = Field(min_length=8, max_length=128)

class IdentifierIn(BaseModel):
    email: EmailStr | None = None
    phone: str | None = None

class IdentifierVerifyIn(BaseModel):
    email: EmailStr | None = None
    phone: str | None = None
    code: str

class ForgotIn(BaseModel):
    identifier: str | None = None
    email: str | None = None
    phone: str | None = None

class ResetIn(BaseModel):
    identifier: str | None = None
    email: str | None = None
    phone: str | None = None
    code: str
    new_password: str = Field(min_length=8, max_length=128)

class ProfilePatch(BaseModel):
    full_name: str = Field(..., min_length=1, max_length=255)

