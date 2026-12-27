from argon2 import PasswordHasher
from argon2.exceptions import VerificationError

passwords = PasswordHasher()
placeholder = passwords.hash("未注册账号也执行相同验证")


def matches(user, password):
    try:
        return passwords.verify(user.password_hash if user else placeholder, password)
    except VerificationError:
        return False
