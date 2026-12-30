import uuid
from datetime import datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field

USERNAME_PATTERN = r"^[a-zA-Z0-9_]{3,32}$"


def _lower(v: str) -> str:
    return v.strip().lower()


Username = Annotated[str, Field(pattern=USERNAME_PATTERN), AfterValidator(_lower)]
Skill = Annotated[str, Field(min_length=1, max_length=32), AfterValidator(_lower)]


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class RegisterIn(BaseModel):
    username: Username
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    display_name: str | None = Field(default=None, max_length=64)


class LoginIn(BaseModel):
    login: str = Field(min_length=1, max_length=255, description="Username or email")
    password: str = Field(min_length=1, max_length=128)


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class ForgotPassword(BaseModel):
    email: EmailStr


class ResetPassword(BaseModel):
    token: str = Field(max_length=2000)
    password: str = Field(min_length=8, max_length=128)


class VerifyEmail(BaseModel):
    token: str = Field(max_length=2000)


class AccountDelete(BaseModel):
    password: str = Field(min_length=1, max_length=128)


class UserPublic(ORM):
    id: uuid.UUID
    username: str
    display_name: str
    avatar_url: str | None


class UserProfile(UserPublic):
    bio: str
    skills: list[str]
    github_username: str | None
    created_at: datetime
    followers: int = 0
    following: int = 0
    is_following: bool = False
    is_blocked: bool = False  # by the viewer


class UserMe(UserProfile):
    email: str
    email_verified: bool


class UserUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=64)
    bio: str | None = Field(default=None, max_length=2000)
    avatar_url: str | None = Field(default=None, max_length=512)
    skills: list[Skill] | None = Field(default=None, max_length=30)
    github_username: str | None = Field(
        default=None, pattern=r"^[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,38})$"
    )


class AuthOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserMe
