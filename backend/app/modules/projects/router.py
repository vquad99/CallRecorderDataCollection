"""/api/v1/projects (PROJ-*). Permission + membership checks live in the service."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal, get_args
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response
from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field

from app.api.deps import AppSettings
from app.core import csvio, xlsx
from app.core.errors import forbidden
from app.core.permissions import Perm
from app.db.paging import Page, PageNumber, PageSize
from app.modules.audio_qc import checklist
from app.modules.auth.deps import CurrentPrincipal, DbSession, client_ip, require
from app.modules.exports import service as exports
from app.modules.participants.models import MAX_AGE, MIN_AGE
from app.modules.projects import progress, service, targets
from app.modules.projects.models import (
    DEFAULT_REQUIRED_SPEAKER_DETAILS,
    DEFAULT_SPEAKER_MAX_AGE,
    DEFAULT_SPEAKER_MIN_AGE,
    MAX_ADDRESS_PROOF_PAGES,
    MAX_CONSENT_FORM_PAGES,
    MAX_TASK_HOLD_HOURS,
    Project,
)

# Every project route needs projects.view; finer checks and membership live in the service.
router = APIRouter(
    prefix="/projects", tags=["projects"], dependencies=[Depends(require(Perm.PROJECTS_VIEW))]
)

# Percentages and hour targets always travel with two decimals, whether just saved or re-read.
TwoPlaces = Annotated[Decimal, AfterValidator(lambda v: v.quantize(Decimal("0.01")))]

Status = Literal["DRAFT", "ACTIVE", "PAUSED", "COMPLETED", "ARCHIVED"]
Mode = Literal["TELEPHONY", "FACE_TO_FACE"]
ConsentMode = Literal["ONLINE", "UPLOAD"]
# The kinds of file a retention rule can act on (PROJ-01): the originals and the delivery files,
# the only kinds kept in storage as a recording's files. A rule saved before for another kind
# still shows (the answer's field is plain text) but none can be saved.
RetainedKind = Literal[
    "BROWSER_ORIGINAL",
    "FTF_DERIVED_PCM",
    "PROVIDER_ORIGINAL_MIXED",
    "TELEPHONY_DERIVED_PCM",
]


def _one_line_name(value: str) -> str:
    """A project's name on one line (PROJ-11): it heads emails (a line break in it stopped every
    consent email), the consent form and the export's README. Spaces of any kind, line breaks
    among them, become one space; nothing but spaces is no name."""
    name = " ".join(value.split())
    if not name:
        raise ValueError("Give the project a name")
    return name


ProjectName = Annotated[str, Field(min_length=1, max_length=200), AfterValidator(_one_line_name)]


class LanguageOut(BaseModel):
    language_code: str
    dialect: str


class LanguageIn(BaseModel):
    # Checked like a participant's own language and dialect (D-088): the dialect reaches the
    # participant export, so it is short, plain text.
    language_code: str = Field(max_length=35, pattern=r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$")
    dialect: str = Field(default="", max_length=100)


class AudioRuleIO(BaseModel):
    mode: Mode
    sample_rate: int = Field(ge=8000, le=192000)
    bit_depth: Literal[16, 24, 32]
    channels: Literal[1, 2]
    max_silence_pct: TwoPlaces = Field(ge=0, le=100)
    max_clipping_pct: TwoPlaces | None = Field(default=None, ge=0, le=100)
    min_duration_seconds: int = Field(ge=0, le=86400)
    max_duration_seconds: int | None = Field(default=None, ge=1, le=86400)


class RetentionIO(BaseModel):
    """A retention rule as the project shows it."""

    asset_kind: str
    retain_days: int


class RetentionIn(BaseModel):
    """A retention rule as it is saved: a kind of file a rule can act on (PROJ-01)."""

    asset_kind: RetainedKind
    retain_days: int = Field(ge=1, le=36500)


class ChecklistItemIO(BaseModel):
    """One question of the QC checklist (D-146, audio_qc/checklist.py); the key's format and that
    each key is used once are checked by the service (422 INVALID_QC_CHECKLIST)."""

    key: str = Field(min_length=1, max_length=checklist.MAX_KEY)
    question: str = Field(min_length=1, max_length=checklist.MAX_QUESTION)
    scope: Literal["conversation", "speaker"]
    # The answer that fails the recording; null = an observation, recorded, never failing.
    fails_on: Literal["yes", "no"] | None
    required: bool = True


# A reminder line as sent; the service holds it to moderation.MAX_REMINDER_LINE (422
# INVALID_REMINDERS), this only bounds the request.
ReminderLine = Annotated[str, Field(max_length=1000)]
ReminderLines = Annotated[list[ReminderLine], Field(max_length=100)]


class RemindersIO(BaseModel):
    """What the moderator reads before recording and calling (D-147, projects/moderation.py):
    whether to ask each speaker to say their speaker ID and how (D-195: DIGITS, the speaker ID
    only, digit by digit in English; NAME_AND_ID, their first name and speaker ID), what to talk
    about, what to avoid, and the tips for face-to-face and for phone calls; one line per entry."""

    speaker_id: bool = True
    speaker_id_words: Literal["DIGITS", "NAME_AND_ID"] = "DIGITS"
    topics: ReminderLines = []
    avoid: ReminderLines = []
    face_to_face: ReminderLines = []
    telephony: ReminderLines = []


class AgeBandIO(BaseModel):
    """One age band of the targets (D-148): ages from `from` up to, but not including, `to` (the
    band that ends highest also takes `to`), and the percent of speakers wanted in it."""

    model_config = ConfigDict(populate_by_name=True)

    from_: int = Field(alias="from", ge=MIN_AGE, le=MAX_AGE)
    to: int = Field(ge=MIN_AGE, le=MAX_AGE)
    percent: int = Field(ge=0, le=100)


class DistrictIO(BaseModel):
    """A district the speakers should come from (D-148): a state of India and a district."""

    state: str = Field(min_length=1, max_length=60)
    district: str = Field(min_length=1, max_length=200)


# Percents by gender (MALE, FEMALE) or by recording type (FACE_TO_FACE, TELEPHONY); {} = no
# target. The service checks the keys and that they add up to 100 (422 INVALID_TARGETS).
Shares = Annotated[dict[Annotated[str, Field(max_length=20)], int], Field(max_length=10)]
ProgressCounts = Literal["EFFECTIVE", "FULL"]
# How exports are laid out and named (D-149, projects/delivery.py).
ExportLayout = Literal["CLIENT", "PLATFORM"]
SpeakerIdStyle = Literal["NUMBER", "CODE"]
ConversationIdStyle = Literal["CON_NUMBER", "CODE"]


class ProjectSummary(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    status: Status
    allows_telephony: bool
    allows_face_to_face: bool
    target_telephony_hours_per_day: TwoPlaces
    target_face_to_face_hours_per_day: TwoPlaces
    created_at: datetime


class ProjectDetail(ProjectSummary):
    description: str
    phone_visibility_policy: str
    consent_policy_version: str
    consent_text: str
    sqc_percent: int
    qc_takes_recording_length: bool
    max_conversations_per_speaker: int | None
    max_speaking_minutes_per_speaker: int | None
    unique_pairs: bool
    speakers_in_id_order: bool
    task_hold_hours: int | None
    consent_mode: ConsentMode
    consent_form_pages: int
    address_proof_pages: int
    address_proof_pages_required: int
    payment_details_required: bool
    moderator_participants_need_approval: bool
    speaker_min_age: int
    speaker_max_age: int
    required_speaker_details: list[str]
    qc_checklist: list[ChecklistItemIO]
    device_fields: list[str]
    recording_reminders: RemindersIO
    pause_limit_seconds: int
    long_pauses_need_review: bool
    progress_counts: ProgressCounts
    target_hours: TwoPlaces | None
    target_speakers: int | None
    target_conversations: int | None
    target_age_bands: list[AgeBandIO]
    target_gender: dict[str, int]
    target_modes: dict[str, int]
    target_districts: list[DistrictIO]
    export_layout: ExportLayout
    speaker_id_style: SpeakerIdStyle
    conversation_id_style: ConversationIdStyle
    audio_name_pattern: str
    status_reason: str | None
    status_changed_at: datetime | None
    # When the project's own settings were last saved: sent back as `expected_updated_at` with a
    # PATCH, it refuses a save over someone else's newer one (PROJ-03).
    updated_at: datetime
    languages: list[LanguageOut]
    audio_rules: list[AudioRuleIO]
    retention_rules: list[RetentionIO]
    accepts_new_work: bool


def summary(p: Project) -> ProjectSummary:
    return ProjectSummary.model_validate(p, from_attributes=True)


def detail(p: Project) -> ProjectDetail:
    return ProjectDetail(
        **summary(p).model_dump(),
        description=p.description,
        phone_visibility_policy=p.phone_visibility_policy,
        consent_policy_version=p.consent_policy_version,
        consent_text=p.consent_text,
        sqc_percent=p.sqc_percent,
        qc_takes_recording_length=p.qc_takes_recording_length,
        max_conversations_per_speaker=p.max_conversations_per_speaker,
        max_speaking_minutes_per_speaker=p.max_speaking_minutes_per_speaker,
        unique_pairs=p.unique_pairs,
        speakers_in_id_order=p.speakers_in_id_order,
        task_hold_hours=p.task_hold_hours,
        consent_mode=p.consent_mode,
        consent_form_pages=p.consent_form_pages,
        address_proof_pages=p.address_proof_pages,
        address_proof_pages_required=p.address_proof_pages_required,
        payment_details_required=p.payment_details_required,
        moderator_participants_need_approval=p.moderator_participants_need_approval,
        speaker_min_age=p.speaker_min_age,
        speaker_max_age=p.speaker_max_age,
        required_speaker_details=list(p.required_speaker_details),
        qc_checklist=[ChecklistItemIO.model_validate(i) for i in p.qc_checklist],
        device_fields=list(p.device_fields),
        recording_reminders=RemindersIO.model_validate(p.recording_reminders),
        pause_limit_seconds=p.pause_limit_seconds,
        long_pauses_need_review=p.long_pauses_need_review,
        progress_counts=p.progress_counts,
        target_hours=p.target_hours,
        target_speakers=p.target_speakers,
        target_conversations=p.target_conversations,
        target_age_bands=[AgeBandIO.model_validate(b) for b in p.target_age_bands],
        target_gender=dict(p.target_gender),
        target_modes=dict(p.target_modes),
        target_districts=[DistrictIO.model_validate(d) for d in p.target_districts],
        export_layout=p.export_layout,
        speaker_id_style=p.speaker_id_style,
        conversation_id_style=p.conversation_id_style,
        audio_name_pattern=p.audio_name_pattern,
        status_reason=p.status_reason,
        status_changed_at=p.status_changed_at,
        updated_at=p.updated_at,
        languages=[
            LanguageOut(language_code=x.language_code, dialect=x.dialect) for x in p.languages
        ],
        audio_rules=[AudioRuleIO.model_validate(r, from_attributes=True) for r in p.audio_rules],
        retention_rules=[
            RetentionIO.model_validate(r, from_attributes=True) for r in p.retention_rules
        ],
        accepts_new_work=p.status == "ACTIVE",
    )


class ProjectPage(Page[ProjectSummary]):
    pass


@router.get("", response_model=ProjectPage)
def list_projects(
    principal: CurrentPrincipal,
    db: DbSession,
    search: Annotated[str | None, Query(max_length=200)] = None,
    status: Status | None = None,
    hide_archived: bool = False,
    page: PageNumber = 1,
    page_size: PageSize = 25,
) -> ProjectPage:
    items, total = service.list_projects(
        db,
        principal,
        search=search,
        status=status,
        hide_archived=hide_archived,
        page=page,
        page_size=page_size,
    )
    return ProjectPage(
        items=[summary(p) for p in items], total=total, page=page, page_size=page_size
    )


class ProjectBody(BaseModel):
    name: ProjectName
    description: str = Field(default="", max_length=5000)
    allows_telephony: bool
    allows_face_to_face: bool
    target_telephony_hours_per_day: Decimal = Field(default=Decimal(0), ge=0, le=10000)
    target_face_to_face_hours_per_day: Decimal = Field(default=Decimal(0), ge=0, le=10000)
    phone_visibility_policy: Literal["ADMINS_ONLY", "ASSIGNED_MODERATOR"] = "ADMINS_ONLY"
    consent_policy_version: str = Field(default="1", min_length=1, max_length=50)
    consent_text: str = Field(default="", max_length=20_000)
    # The share of QC passes (0 to 100) picked at random for the SQC check (D-178). Left out: a
    # new project gets 10, and a change keeps the project's own.
    sqc_percent: int | None = Field(default=None, ge=0, le=100)
    # Task rules (D-143): null = no limit on conversations per speaker (none for a new project
    # since D-213: the client counts minutes now).
    max_conversations_per_speaker: int | None = Field(default=None, ge=1, le=1000)
    # Minutes of speaking time per speaker (D-213): 0 = no limit, stored as empty. Left out: a new
    # project gets 30, and a change keeps the project's own.
    max_speaking_minutes_per_speaker: int | None = Field(default=None, ge=0, le=6000)
    unique_pairs: bool = True
    # A new task's participant A (Speaker 1) has the lower speaker ID (D-206). Left out: a new
    # project asks it, and a change keeps the project's own.
    speakers_in_id_order: bool | None = None
    # A QC decision waits until the person deciding has had the recording open for its length
    # (D-206). Left out: a new project asks it, and a change keeps the project's own.
    qc_takes_recording_length: bool | None = None
    # A task not recorded after this many hours with one moderator is taken back (D-168): 0 =
    # never. Left out: a new project gets 48, and a change keeps the project's own.
    task_hold_hours: int | None = Field(default=None, ge=0, le=MAX_TASK_HOLD_HOURS)
    # How participants give consent (D-144): ONLINE on their personal page, or UPLOAD, a scanned
    # signed form uploaded by staff. Chosen when the project is made and fixed after (D-173): left
    # out, a new project is ONLINE and a change keeps the project's own; a different one is 409.
    consent_mode: ConsentMode | None = None
    # The pages of a signed consent form (D-196): a photo of each, joined into one PDF. Left out:
    # a new project gets 2 (the client's form), and a change keeps the project's own.
    consent_form_pages: int | None = Field(default=None, ge=1, le=MAX_CONSENT_FORM_PAGES)
    # The pages of an address proof and how many must be there (D-200; the service holds the
    # second to the first, 422 INVALID_ADDRESS_PROOF_PAGES). Left out: a new project gets 2 and
    # 1, and a change keeps the project's own.
    address_proof_pages: int | None = Field(default=None, ge=1, le=MAX_ADDRESS_PROOF_PAGES)
    address_proof_pages_required: int | None = Field(default=None, ge=1, le=MAX_ADDRESS_PROOF_PAGES)
    # Each person added needs bank details or a UPI ID, to be paid (D-176). Left out: a new
    # project needs them, and a change keeps the project's own.
    payment_details_required: bool | None = None
    # A person a moderator adds waits for an admin's approval before a task (D-177). Left out: a
    # new project does not ask it, and a change keeps the project's own.
    moderator_participants_need_approval: bool | None = None
    # Speaker rules (D-145), set on the project's Rules tab: the ages it takes (any person is 1
    # to 120) and the speaker details needed before a task (field names, participants/speakers.py).
    speaker_min_age: int = Field(default=DEFAULT_SPEAKER_MIN_AGE, ge=MIN_AGE, le=MAX_AGE)
    speaker_max_age: int = Field(default=DEFAULT_SPEAKER_MAX_AGE, ge=MIN_AGE, le=MAX_AGE)
    required_speaker_details: list[Annotated[str, Field(max_length=40)]] = Field(
        default_factory=lambda: list(DEFAULT_REQUIRED_SPEAKER_DETAILS), max_length=50
    )
    # The QC checklist (D-146), set on the Rules tab. Left out: a new project gets the first
    # client's list, and a change keeps the project's own.
    qc_checklist: list[ChecklistItemIO] | None = Field(default=None, max_length=checklist.MAX_ITEMS)
    # What the moderator fills and reads (D-147), set on the Rules tab: the device details asked
    # for each speaker (names from projects/moderation.DEVICE_FIELDS) and the reminders. Left
    # out: a new project gets the first client's, and a change keeps the project's own.
    device_fields: list[Annotated[str, Field(max_length=40)]] | None = Field(
        default=None, max_length=20
    )
    recording_reminders: RemindersIO | None = None
    # Audio and progress (D-148), set on the Rules tab: a silent stretch inside the speech longer
    # than this is a long pause; long pauses ask QC for a listen; what completed minutes count.
    pause_limit_seconds: int = Field(
        default=targets.DEFAULT_PAUSE_LIMIT_SECONDS,
        ge=targets.PAUSE_LIMIT_RANGE[0],
        le=targets.PAUSE_LIMIT_RANGE[1],
    )
    long_pauses_need_review: bool = False
    progress_counts: ProgressCounts = "EFFECTIVE"
    # Targets (D-148), set on the Rules tab; null = no target (an hours target of 0 is refused,
    # PROJ-12, like a speakers or conversations target of 0). The shares left out: a new project
    # gets the first client's, and a change keeps the project's own.
    target_hours: Decimal | None = Field(default=None, gt=0, le=1_000_000, decimal_places=2)
    target_speakers: int | None = Field(
        default=targets.DEFAULT_TARGET_SPEAKERS, ge=1, le=10_000_000
    )
    target_conversations: int | None = Field(
        default=targets.DEFAULT_TARGET_CONVERSATIONS, ge=1, le=10_000_000
    )
    target_age_bands: list[AgeBandIO] | None = Field(default=None, max_length=targets.MAX_BANDS)
    target_gender: Shares | None = None
    target_modes: Shares | None = None
    target_districts: list[DistrictIO] | None = Field(
        default=None, max_length=targets.MAX_DISTRICTS
    )
    # How exports are laid out and named (D-149), set on the Rules tab. Left out: a new project
    # gets the client's delivery format, and a change keeps the project's own. The service checks
    # the audio file name's tokens (422 INVALID_AUDIO_NAME_PATTERN); this only bounds the request.
    export_layout: ExportLayout | None = None
    speaker_id_style: SpeakerIdStyle | None = None
    conversation_id_style: ConversationIdStyle | None = None
    audio_name_pattern: str | None = Field(default=None, max_length=200)
    # The project's `updated_at` as the page loaded it (PROJ-03): a PATCH refuses to save over a
    # newer save (409 PROJECT_CHANGED). Left out, nothing is compared. Not a setting.
    expected_updated_at: AwareDatetime | None = None

    def to_input(self) -> service.ProjectInput:
        values = self.model_dump(exclude={"expected_updated_at"})
        values["required_speaker_details"] = tuple(values["required_speaker_details"])
        for name in ("qc_checklist", "device_fields", "target_districts"):
            if values[name] is not None:
                values[name] = tuple(values[name])
        if self.target_age_bands is not None:
            values["target_age_bands"] = tuple(
                b.model_dump(by_alias=True) for b in self.target_age_bands
            )
        return service.ProjectInput(**values)


class CreateProjectBody(ProjectBody):
    # Left out, the platform gives the next free code: PRJ0001, PRJ0002, ... (D-083).
    code: str | None = Field(
        default=None, min_length=2, max_length=40, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{1,39}$"
    )


@router.post("", response_model=ProjectDetail, status_code=201)
def create_project(
    body: CreateProjectBody, request: Request, principal: CurrentPrincipal, db: DbSession
) -> ProjectDetail:
    data = ProjectBody(**body.model_dump(exclude={"code"})).to_input()
    return detail(service.create_project(db, principal, body.code, data, client_ip(request)))


@router.get("/{project_id}", response_model=ProjectDetail)
def get_project(project_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession) -> ProjectDetail:
    return detail(service.get_visible(db, principal, project_id))


@router.get("/{project_id}/progress", response_model=progress.Progress)
def project_progress(
    project_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> progress.Progress:
    """The Progress tab (D-148): completed minutes, conversations and speakers against the
    project's targets; for the people who manage the project (others 403, D-104)."""
    return progress.progress(db, principal, project_id)


SummaryFormat = Literal["xlsx", "csv"]


@router.get("/{project_id}/progress/export")
def export_progress(
    project_id: uuid.UUID,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
    table_format: Annotated[SummaryFormat, Query(alias="format")] = "xlsx",
) -> Response:
    """The Progress tab as a file (owner's request): an Excel workbook with a sheet per table
    (`format=xlsx`, the default) or one long CSV table (`format=csv`). The tab's own numbers and
    access: `projects.manage` (others 403, a project the caller cannot see 404). Audited as
    `project.exported` with content `progress_summary`."""
    answer = progress.progress(db, principal, project_id)
    project = service.get_manageable(db, principal, project_id)  # already loaded: no query
    now = datetime.now(ZoneInfo(settings.report_timezone))
    tables = progress.summary_tables(answer, project, progress.stamp(now))
    if table_format == "xlsx":
        body: bytes | str = xlsx.write_workbook([(t.title, t.header, t.cells()) for t in tables])
        media = xlsx.MEDIA_TYPE
    else:
        body = csvio.write_table(
            progress.SUMMARY_COLUMNS, progress.summary_csv_rows(tables), bom=True
        )
        media = "text/csv; charset=utf-8"
    exports.record(db, principal, project, "progress_summary", table_format, client_ip(request))
    name = exports.file_name(
        project, "progress_summary", table_format, tz_name=settings.report_timezone
    )
    return Response(
        content=body,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.patch("/{project_id}", response_model=ProjectDetail)
def update_project(
    project_id: uuid.UUID,
    body: ProjectBody,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
) -> ProjectDetail:
    return detail(
        service.update_project(
            db,
            principal,
            project_id,
            body.to_input(),
            client_ip(request),
            expected_updated_at=body.expected_updated_at,
        )
    )


class StatusBody(BaseModel):
    status: Status
    reason: str | None = Field(default=None, max_length=1000)


@router.post("/{project_id}/status", response_model=ProjectDetail)
def change_status(
    project_id: uuid.UUID,
    body: StatusBody,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
) -> ProjectDetail:
    return detail(
        service.change_status(
            db, principal, project_id, body.status, body.reason, client_ip(request)
        )
    )


class LanguagesBody(BaseModel):
    languages: list[LanguageIn] = Field(max_length=100)


@router.put("/{project_id}/languages", response_model=ProjectDetail)
def set_languages(
    project_id: uuid.UUID,
    body: LanguagesBody,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
) -> ProjectDetail:
    entries = [(x.language_code, x.dialect) for x in body.languages]
    return detail(service.set_languages(db, principal, project_id, entries, client_ip(request)))


class AudioRulesBody(BaseModel):
    rules: list[AudioRuleIO] = Field(min_length=1, max_length=2)


@router.put("/{project_id}/audio-rules", response_model=ProjectDetail)
def set_audio_rules(
    project_id: uuid.UUID,
    body: AudioRulesBody,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
) -> ProjectDetail:
    rules = [service.AudioRuleInput(**r.model_dump()) for r in body.rules]
    return detail(service.set_audio_rules(db, principal, project_id, rules, client_ip(request)))


class RetentionBody(BaseModel):
    rules: list[RetentionIn] = Field(max_length=len(get_args(RetainedKind)))


@router.put("/{project_id}/retention", response_model=ProjectDetail)
def set_retention(
    project_id: uuid.UUID,
    body: RetentionBody,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
) -> ProjectDetail:
    rules: list[tuple[str, int]] = [(str(r.asset_kind), r.retain_days) for r in body.rules]
    return detail(service.set_retention(db, principal, project_id, rules, client_ip(request)))


class MemberOut(BaseModel):
    user_id: uuid.UUID
    email: str | None  # only for people who manage the team (security review 2026-11-10)
    display_name: str
    roles: list[str]
    status: str
    added_at: datetime
    # A moderator may add participants of their own here (D-183), and make tasks from their own
    # people (D-184).
    may_add_participants: bool = False
    may_create_tasks: bool = False


@router.get("/{project_id}/members", response_model=list[MemberOut])
def list_members(
    project_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> list[MemberOut]:
    """The project's team, for the people who run it (D-112): moderators, QC and clients see
    their own work, not who else works on the project."""
    members = service.list_members(db, principal, project_id)  # 404 for a project not theirs
    if not principal.can_in_project(Perm.TASKS_ASSIGN, project_id):
        raise forbidden()
    show_email = principal.can_in_project(Perm.PROJECTS_MEMBERS, project_id)
    return [
        MemberOut(
            user_id=u.id,
            email=u.email if show_email else None,
            display_name=u.display_name,
            roles=sorted(r.code for r in u.roles),
            status=u.status,
            added_at=m.created_at,
            may_add_participants=m.may_add_participants,
            may_create_tasks=m.may_create_tasks,
        )
        for m, u in members
    ]


class CandidateOut(BaseModel):
    user_id: uuid.UUID
    email: str
    display_name: str
    roles: list[str]


@router.get("/{project_id}/member-candidates", response_model=list[CandidateOut])
def member_candidates(
    project_id: uuid.UUID,
    principal: CurrentPrincipal,
    db: DbSession,
    search: Annotated[str | None, Query(max_length=200)] = None,
) -> list[CandidateOut]:
    return [
        CandidateOut(
            user_id=u.id,
            email=u.email,
            display_name=u.display_name,
            roles=sorted(r.code for r in u.roles),
        )
        for u in service.member_candidates(db, principal, project_id, search)
    ]


class MemberBody(BaseModel):
    user_id: uuid.UUID
    # The person's full email, as the picker found them: needed from everyone but a Super Admin
    # (D-163), so an id alone does not add someone.
    email: str | None = Field(default=None, max_length=320)


@router.post("/{project_id}/members", status_code=204)
def add_member(
    project_id: uuid.UUID,
    body: MemberBody,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
) -> None:
    service.add_member(
        db, principal, project_id, body.user_id, client_ip(request), email=body.email
    )


class MemberChange(BaseModel):
    # Each left out stays as it is.
    may_add_participants: bool | None = None
    may_create_tasks: bool | None = None


@router.patch("/{project_id}/members/{user_id}", status_code=204)
def change_member(
    project_id: uuid.UUID,
    user_id: uuid.UUID,
    body: MemberChange,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
) -> None:
    """What a moderator may do in this project: add participants of their own (D-183), make
    tasks from their own people (D-184)."""
    service.change_member(
        db,
        principal,
        project_id,
        user_id,
        body.model_dump(exclude_none=True),
        client_ip(request),
    )


@router.delete("/{project_id}/members/{user_id}", status_code=204)
def remove_member(
    project_id: uuid.UUID,
    user_id: uuid.UUID,
    request: Request,
    principal: CurrentPrincipal,
    db: DbSession,
) -> None:
    service.remove_member(db, principal, project_id, user_id, client_ip(request))
