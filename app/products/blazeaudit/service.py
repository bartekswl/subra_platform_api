from app.db import connect

from .credentials import KeyWrapper, SignInLimiter
from .enrollment import EnrollmentChallenges
from .storage import BackupStorage


class BlazeAuditService:
    def __init__(self, settings, *, storage=None):
        self.settings = settings
        self.wrapper = KeyWrapper(settings)
        self.storage = storage if storage is not None else BackupStorage(settings)
        self.sign_in_limiter = SignInLimiter()
        self.challenge_limiter = SignInLimiter()
        self.challenges = EnrollmentChallenges(settings)
        self.engine = connect(settings.blazeaudit_database_url)
