"""SQLAlchemy ORM models.

One module per table (entity), with shared enums in :mod:`.enums`. All models
are imported here so ``Base.metadata`` sees every table and SQLAlchemy can
resolve cross-module relationship references through its class registry. Call
sites keep importing ``from aleph.models import X``.
"""

from __future__ import annotations

from aleph.models.access_request import AccessRequest
from aleph.models.api_key import ApiKey
from aleph.models.attempt import Attempt
from aleph.models.beat import Beat
from aleph.models.beat_research_run import BeatResearchRun
from aleph.models.beat_scan_progress import BeatScanProgress
from aleph.models.brief import Brief, BriefSource
from aleph.models.bug_report import BugReport
from aleph.models.conversation import Conversation
from aleph.models.device import Device
from aleph.models.enums import (
    BeatResearchState,
    BriefKind,
    ConversationKind,
    LessonGenerationState,
    LessonVisualKind,
    Level,
    MessageRole,
    MessageSource,
    PathChangeKind,
    PathChangeStatus,
    PathStatus,
)
from aleph.models.feature_flags import UserFeatureOverride
from aleph.models.learning_summary import LearningSummary
from aleph.models.lesson import Lesson
from aleph.models.lesson_visual import LessonVisual
from aleph.models.material import Material, MaterialSection
from aleph.models.message import Message
from aleph.models.model_key import UserModelKey
from aleph.models.notification_preferences import NotificationPreferences
from aleph.models.oauth_code import OAuthCode
from aleph.models.path import Path
from aleph.models.path_change import PathChange
from aleph.models.quick_check import QuickCheck
from aleph.models.reasoning import Reasoning
from aleph.models.reminder_scan_progress import ReminderScanProgress
from aleph.models.reminder_send import ReminderSend
from aleph.models.starting_point import StartingPoint
from aleph.models.unit import Unit
from aleph.models.users import User

__all__ = [
    "AccessRequest",
    "ApiKey",
    "Attempt",
    "Beat",
    "BeatResearchRun",
    "BeatResearchState",
    "BeatScanProgress",
    "Brief",
    "BriefKind",
    "BriefSource",
    "BugReport",
    "Conversation",
    "ConversationKind",
    "Device",
    "LearningSummary",
    "Lesson",
    "LessonGenerationState",
    "LessonVisual",
    "LessonVisualKind",
    "Level",
    "Material",
    "MaterialSection",
    "Message",
    "MessageRole",
    "MessageSource",
    "NotificationPreferences",
    "OAuthCode",
    "Path",
    "PathChange",
    "PathChangeKind",
    "PathChangeStatus",
    "PathStatus",
    "QuickCheck",
    "Reasoning",
    "ReminderScanProgress",
    "ReminderSend",
    "StartingPoint",
    "Unit",
    "User",
    "UserModelKey",
    "UserFeatureOverride",
]
