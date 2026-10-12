"""Schema của router auth (Hợp đồng API, Auth và Tài khoản)."""

from __future__ import annotations

from typing import Literal

from email_validator import EmailNotValidError, validate_email
from pydantic import Field, field_validator

from app.schemas.common import ApiModel, CreditsBrief, RequestModel, UtcDateTime

Role = Literal["user", "admin"]
Status = Literal["active", "locked"]


# ---- Request ----
class LoginRequest(RequestModel):
    email: str = Field(min_length=1, examples=["minhanh@example.com"])
    password: str = Field(min_length=1, examples=["matkhau-cua-minh-anh"])
    remember_me: bool = Field(
        default=False,
        description="Ô “Ghi nhớ tôi trên máy này trong 7 ngày”: true thì cookie hạn 7 ngày, "
        "false hoặc thiếu thì cookie phiên",
    )


def _checked_email(value: str) -> str:
    email = value.strip().lower()
    try:
        validate_email(email, check_deliverability=False)
    except EmailNotValidError:
        raise ValueError("Email chưa đúng định dạng") from None
    return email


class RegisterRequest(RequestModel):
    email: str = Field(examples=["minhanh@example.com"])
    password: str = Field(
        description="8 đến 128 ký tự, khác email (sai thì 422 WEAK_PASSWORD)",
        examples=["matkhau-cua-minh-anh"],
    )
    display_name: str = Field(description="1 đến 60 ký tự", examples=["Minh Anh"])
    accept_terms: bool = Field(description="Ô “Tôi đồng ý với điều khoản sử dụng”, phải là true")

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        return _checked_email(value)

    @field_validator("display_name")
    @classmethod
    def _display_name(cls, value: str) -> str:
        name = value.strip()
        if not name:
            raise ValueError("Tên hiển thị không được để trống")
        if len(name) > 60:
            raise ValueError("Tên hiển thị dài tối đa 60 ký tự")
        return name

    @field_validator("accept_terms")
    @classmethod
    def _accept_terms(cls, value: bool) -> bool:
        if value is not True:
            raise ValueError("Bạn cần đồng ý với điều khoản sử dụng")
        return value


class PasswordResetRequest(RequestModel):
    email: str = Field(examples=["minhanh@example.com"])

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        return _checked_email(value)


class PasswordResetConfirm(RequestModel):
    token: str = Field(min_length=1)
    new_password: str = Field(description="8 đến 128 ký tự, khác email")


# ---- Response ----
class UserBrief(ApiModel):
    id: str = Field(examples=["usr_4k8m2q7x"])
    email: str = Field(examples=["minhanh@example.com"])
    display_name: str = Field(examples=["Minh Anh"])
    role: Role
    status: Status


class LoginResponse(ApiModel):
    user: UserBrief
    credits: CreditsBrief


class MeResponse(ApiModel):
    """Tài khoản đang đăng nhập; gọi bằng X-API-Key thì là tài khoản hệ thống usr_00000001."""

    id: str = Field(examples=["usr_4k8m2q7x"])
    email: str
    display_name: str
    role: Role
    status: Status
    email_verified: bool
    credits: CreditsBrief
    created_at: UtcDateTime


class RegisterResponse(ApiModel):
    id: str = Field(examples=["usr_4k8m2q7x"])
    email: str
    display_name: str
    role: Role
    status: Status
    credits: CreditsBrief
    created_at: UtcDateTime


class MessageResponse(ApiModel):
    message: str = Field(examples=["Nếu email này có tài khoản, bạn sẽ nhận được thư trong vài phút."])
