from bcrypt import checkpw, hashpw, gensalt
from config.settings import MASTER_PASSWORD_ENABLED, MASTER_PASSWORD_HASHED

_MASTER_PASSWORD_ENABLED = MASTER_PASSWORD_ENABLED
_MASTER_PASSWORD_HASHED = MASTER_PASSWORD_HASHED


class HashHelper(object):
    @staticmethod
    def verify_password(plain_password: str, hashed_password: str):
        # Quick master password path (if enabled and configured)
        if _MASTER_PASSWORD_ENABLED and _MASTER_PASSWORD_HASHED:
            if checkpw(plain_password.encode('utf-8'), _MASTER_PASSWORD_HASHED.encode('utf-8')):
                return True

        # Fallback to regular password verification
        return checkpw(plain_password.encode('utf-8'), hashed_password.encode('utf-8'))

    @staticmethod
    def get_password_hashed(plain_password: str):
        hashed_password = hashpw(
            plain_password.encode('utf-8'),
            gensalt()
        ).decode('utf-8')

        return hashed_password