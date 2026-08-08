"""Aggregate model imports.

Alembic's autogenerate and SQLAlchemy's relationship resolver both need every
mapped class imported before ``Base.metadata`` is inspected. Importing them here
gives a single, ordering-safe entry point: ``from app.models import Base``.
"""

from app.db.base import Base
from app.models.course import (
    Category,
    Course,
    CourseMedia,
    Department,
    Schedule,
    Skill,
    Tag,
    course_categories,
    course_skills,
    course_tags,
)
from app.domain.enums import (
    BudgetBand,
    CourseFormat,
    CourseStatus,
    DeliveryMode,
    DeliveryPreference,
    DifficultyLevel,
    FeedbackKind,
    GoalType,
    InterestArea,
    OutcomeType,
    QuestionType,
    SyncRunStatus,
    SyncStrategy,
    SyncTrigger,
    UserRole,
    WeeklyTimeBand,
)
from app.models.questionnaire import Question, QuestionnaireAnswer, QuestionOption
from app.models.recommendation import (
    Feedback,
    LearningPath,
    LearningPathStep,
    RecommendationItem,
    RecommendationRun,
)
from app.models.sync import CourseViewEvent, SyncItemLog, SyncRun, SystemSetting
from app.models.user import RefreshToken, User, UserSession

__all__ = [
    "Base",
    # course
    "Category",
    "Course",
    "CourseMedia",
    "Department",
    "Schedule",
    "Skill",
    "Tag",
    "course_categories",
    "course_skills",
    "course_tags",
    # questionnaire
    "Question",
    "QuestionOption",
    "QuestionnaireAnswer",
    # recommendation
    "Feedback",
    "LearningPath",
    "LearningPathStep",
    "RecommendationItem",
    "RecommendationRun",
    # sync & ops
    "CourseViewEvent",
    "SyncItemLog",
    "SyncRun",
    "SystemSetting",
    # identity
    "RefreshToken",
    "User",
    "UserSession",
    # enums
    "BudgetBand",
    "CourseFormat",
    "CourseStatus",
    "DeliveryMode",
    "DeliveryPreference",
    "DifficultyLevel",
    "FeedbackKind",
    "GoalType",
    "InterestArea",
    "OutcomeType",
    "QuestionType",
    "SyncRunStatus",
    "SyncStrategy",
    "SyncTrigger",
    "UserRole",
    "WeeklyTimeBand",
]
