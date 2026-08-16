class StepBriefError(Exception):
    pass


class ValidationError(StepBriefError):
    pass


class ConflictError(StepBriefError):
    pass


class NotFoundError(StepBriefError):
    pass


class PersistenceError(StepBriefError):
    pass
