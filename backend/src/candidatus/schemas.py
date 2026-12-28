"""Typed API contracts. The front end's types are generated from these."""

import re
from datetime import UTC, date, datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from candidatus.access import Permission
from candidatus.enums import (
    CareerStatus,
    ContactKind,
    Direction,
    DocumentStatus,
    EmployeeBand,
    ImportState,
    InteractionType,
    ItemStatus,
    ListField,
    NoteType,
    Relationship,
    Relocation,
    RevenueBand,
    Role,
    Sharing,
    Stage,
    TermKind,
    TextMethod,
    Verification,
    Visibility,
)


def _blank_to_none(value: object) -> object:
    """Treat an emptied text box as "no value"."""
    return None if isinstance(value, str) and not value.strip() else value


def _email(value: str) -> str:
    """Check the shape of an email address."""
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
        raise ValueError("Enter an email address like name@example.com.")
    return value


def _not_future(value: date) -> date:
    """Allow up to tomorrow, so any time zone can log today's call."""
    if (value - datetime.now(UTC).date()).days > 1:
        raise ValueError("Choose today or an earlier date.")
    return value


Line = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
Prose = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20_000)]
OptionalLine = Annotated[Line | None, BeforeValidator(_blank_to_none)]
OptionalProse = Annotated[Prose | None, BeforeValidator(_blank_to_none)]
PartialDate = Annotated[
    Annotated[str, Field(pattern=r"^(19|20)\d{2}(-(0[1-9]|1[0-2]))?$")] | None,
    BeforeValidator(_blank_to_none),
]
Email = Annotated[Line, AfterValidator(_email), AfterValidator(str.lower)]


class In(BaseModel):
    """Base for request bodies: unknown fields are an error."""

    model_config = ConfigDict(extra="forbid")


class Out(BaseModel):
    """Base for responses read from database rows."""

    model_config = ConfigDict(from_attributes=True)


class Problem(BaseModel):
    """Every error response."""

    detail: str = Field(description="What went wrong, in words to show a person.")
    fields: dict[str, str] = Field(default={}, description="Message per invalid field.")


class Created(BaseModel):
    """What was just made."""

    id: UUID


class AttachmentOut(Out):
    """A file on a note, a logged contact or a slate."""

    id: UUID
    filename: str
    file_size: int
    uploaded_at: datetime


class SlateRef(BaseModel):
    """A slate that a candidate is on."""

    slate_id: UUID
    title: str
    project_id: UUID
    project: str
    stage: Stage
    is_closed: bool


# --- People and signing in ---------------------------------------------------


class SignInOptions(BaseModel):
    """What the sign-in page can offer."""

    google: bool = Field(description="False until the app has its Google id and secret.")


class LinkIn(In):
    """The secret part of a one-time sign-in link."""

    token: str = Field(max_length=200)


class Me(BaseModel):
    """The signed-in person."""

    id: UUID
    name: str
    email: str
    role: Role
    permissions: list[Permission]
    default_sharing: Sharing = Field(description="How candidates you add are shared at first.")
    default_group_id: UUID | None = Field(description="With which group; with everyone if null.")


class MeUpdate(In):
    """Your own preferences."""

    default_sharing: Sharing
    default_group_id: UUID | None = None


class Person(Out):
    """Someone who can own a candidate."""

    id: UUID
    name: str
    is_active: bool


class UserCreate(In):
    """Invite a person."""

    email: Email
    name: Line
    role: Role


class UserUpdate(In):
    """Change a person's name, role or access."""

    name: Line | None = None
    role: Role | None = None
    is_active: bool | None = None


class UserOut(Person):
    """A person, as administrators see them."""

    email: str
    role: Role
    created_at: datetime
    has_signed_in: bool = Field(description="Whether they have used Google to sign in.")
    candidates: int = Field(description="How many they own.")
    private_candidates: int = Field(description="How many of those only they can open.")


class OwnerIn(In):
    """The person who will own a candidate."""

    owner_id: UUID


class SharingIn(In):
    """What a group, or everyone who can sign in, may do with a candidate."""

    sharing: Sharing
    group_id: UUID | None = Field(default=None, description="Everyone, if left out.")


class ShareOut(BaseModel):
    """A group that may open a candidate."""

    group_id: UUID
    name: str
    access: Sharing


class GroupIn(In):
    """A group and everyone in it."""

    name: Line
    member_ids: list[UUID] = Field(default=[], max_length=1000)


class GroupOut(Out):
    """A group, as its members and administrators see it."""

    id: UUID
    name: str
    members: list[Person]


# --- Lists -------------------------------------------------------------------


class TermCreate(In):
    """Add an entry to a list."""

    kind: TermKind
    name: Line
    parent_id: UUID | None = None


class TermUpdate(In):
    """Rename an entry, or hide it from new choices."""

    name: Line | None = None
    is_active: bool | None = None


class TermOut(Out):
    """An entry in a list."""

    id: UUID
    kind: TermKind
    name: str
    parent_id: UUID | None
    is_active: bool


class TagOut(Out):
    """A tag."""

    id: UUID
    name: str


class TagCount(TagOut):
    """A tag and how often it is used."""

    candidates: int = Field(description="Candidates with this tag that you may open.")


# --- Candidates --------------------------------------------------------------


class ContactIn(In):
    """An email, phone, link or other name."""

    kind: ContactKind
    value: Line

    @model_validator(mode="after")
    def check_value(self) -> Self:
        """Check emails, and allow only web addresses as links."""
        if self.kind is ContactKind.EMAIL:
            _email(self.value)
        elif self.kind in {ContactKind.LINKEDIN, ContactKind.WEBSITE}:
            if not re.match(r"[a-z][a-z0-9+.-]*:", self.value, re.IGNORECASE):
                self.value = f"https://{self.value}"
            if not re.fullmatch(r"https?://[^\s/]+\.\S+", self.value, re.IGNORECASE):
                raise ValueError("Enter a web address like https://example.com.")
        return self


class ContactOut(Out):
    """An email, phone, link or other name."""

    kind: ContactKind
    value: str
    verification: Verification


class CandidateUpdate(In):
    """Fields to change. Leave a field out to keep it; send null to clear it."""

    first_name: OptionalLine = None
    middle_name: OptionalLine = None
    last_name: OptionalLine = None
    preferred_name: OptionalLine = None
    suffix: OptionalLine = None
    current_title: OptionalLine = None
    current_employer: OptionalLine = None
    career_status: CareerStatus | None = None
    location_city: OptionalLine = None
    location_state: OptionalLine = None
    location_country: OptionalLine = None
    preferred_location: OptionalLine = None
    relocation: Relocation | None = None
    relationship_status: Relationship = Relationship.NEW
    profile_summary: OptionalProse = None
    source: OptionalLine = None
    contacts: list[ContactIn] = Field(
        default=[], max_length=50, description="Replaces the whole list; first of a kind is main."
    )
    tags: list[Line] = Field(
        default=[], max_length=1000, description="Tag names; new ones are added."
    )
    term_ids: list[UUID] = Field(
        default=[], max_length=200, description="Every list entry except skills."
    )
    skills: list[Line] = Field(
        default=[], max_length=200, description="Skill names; new ones are added."
    )


class CandidateCreate(CandidateUpdate):
    """A new candidate, with an optional first note."""

    note: OptionalProse = None


class PositionFields(BaseModel):
    """A job. Dates are YYYY or YYYY-MM."""

    employer: Line
    title: Line
    function_id: UUID | None = None
    industry_id: UUID | None = None
    ownership_id: UUID | None = None
    location: OptionalLine = None
    start_date: PartialDate = None
    end_date: PartialDate = None
    is_current: bool = False
    responsibilities: OptionalProse = None
    achievements: OptionalProse = None
    revenue_band: RevenueBand | None = None
    employee_band: EmployeeBand | None = None
    team_size: int | None = Field(default=None, ge=0, le=5_000_000)
    pnl_responsibility: OptionalLine = None
    geographic_scope: OptionalLine = None
    board_experience: bool = False
    ma_experience: bool = False


class PositionIn(PositionFields, In):
    """A job to save."""

    @model_validator(mode="after")
    def check_dates(self) -> Self:
        """Keep the dates consistent with each other."""
        if self.is_current and self.end_date:
            raise ValueError("A current job has no end date.")
        if self.start_date and self.end_date:
            shared = min(len(self.start_date), len(self.end_date))
            if self.end_date[:shared] < self.start_date[:shared]:
                raise ValueError("The end date is before the start date.")
        return self


class PositionOut(PositionFields, Out):
    """A job on a candidate's record."""

    id: UUID
    verification: Verification


class EducationFields(BaseModel):
    """A degree, certification or license."""

    is_certification: bool = False
    institution: OptionalLine = None
    degree: OptionalLine = None
    field_of_study: OptionalLine = None
    graduation_year: int | None = Field(default=None, ge=1900, le=2100)


class EducationIn(EducationFields, In):
    """An education entry to save."""

    @model_validator(mode="after")
    def check_not_empty(self) -> Self:
        """Require something that identifies the entry."""
        if not (self.institution or self.degree):
            raise ValueError("Enter the institution or the qualification.")
        return self


class EducationOut(EducationFields, Out):
    """An education entry on a candidate's record."""

    id: UUID
    verification: Verification


class Piece(BaseModel):
    """A bit of a quote."""

    text: str
    match: bool = Field(description="True for the words that were looked for.")


class Evidence(BaseModel):
    """A quote from the record that shows why someone was found."""

    where: str = Field(description="Which part it is from; empty if the quote says so itself.")
    pieces: list[Piece]


class CandidateRow(BaseModel):
    """A candidate in a list."""

    id: UUID
    display_name: str
    current_title: str | None
    current_employer: str | None
    location: str | None
    relationship_status: Relationship
    tags: list[str]
    last_contact_on: date | None
    created_at: datetime
    archived_at: datetime | None
    owner: str
    is_mine: bool
    is_shared: bool = Field(description="Whether anyone but the owner can open it.")
    slates: list[SlateRef] = Field(description="Only slates that you may open.")
    evidence: list[Evidence]


class CandidatePage(BaseModel):
    """One page of a candidate list."""

    items: list[CandidateRow]
    total: int
    page: int
    page_size: int


class MergeOut(BaseModel):
    """Another record of the same person that was merged into this one."""

    id: UUID
    name: str
    merged_at: datetime
    merged_by: str
    can_undo: bool = Field(description="Only the latest merge can be undone.")


class CandidateOut(Out):
    """A complete candidate profile."""

    id: UUID
    display_name: str
    first_name: str | None
    middle_name: str | None
    last_name: str | None
    preferred_name: str | None
    suffix: str | None
    current_title: str | None
    current_employer: str | None
    career_status: CareerStatus | None
    location_city: str | None
    location_state: str | None
    location_country: str | None
    preferred_location: str | None
    relocation: Relocation | None
    relationship_status: Relationship
    profile_summary: str | None
    source: str | None
    owner: Person
    creator: Person | None
    sharing: Sharing = Field(description="What everyone who can sign in may do.")
    shares: list[ShareOut] = Field(description="Groups it is shared with. Empty unless yours.")
    is_mine: bool
    is_held: bool = Field(description="The owner has left, so only administrators can open it.")
    can_edit: bool = Field(description="Whether you may change this profile.")
    created_at: datetime
    updated_at: datetime
    last_verified_at: datetime | None
    archived_at: datetime | None
    contacts: list[ContactOut]
    positions: list[PositionOut]
    education: list[EducationOut]
    terms: list[TermOut]
    tags: list[TagOut]
    last_contact_on: date | None
    merges: list[MergeOut] = Field(description="Records merged into this one, latest first.")
    slates: list[SlateRef] = Field(description="Slates they are on. Only those you may open.")


class NoteIn(In):
    """A note. Confidential notes are always restricted."""

    note_type: NoteType = NoteType.GENERAL
    visibility: Visibility = Visibility.TEAM
    content: Prose

    @model_validator(mode="after")
    def restrict_confidential(self) -> Self:
        """Keep a confidential note from being shared with the whole team."""
        if self.note_type is NoteType.CONFIDENTIAL:
            self.visibility = Visibility.RESTRICTED
        return self


class NoteOut(Out):
    """A note."""

    id: UUID
    note_type: NoteType
    visibility: Visibility
    content: str
    created_at: datetime
    updated_at: datetime | None
    author: Person
    files: list[AttachmentOut] = []


class InteractionIn(In):
    """A call, email, meeting or other contact."""

    interaction_type: InteractionType
    occurred_on: Annotated[date, AfterValidator(_not_future)]
    direction: Direction | None = None
    summary: OptionalProse = None
    outcome: OptionalLine = None


class InteractionOut(Out):
    """A logged contact."""

    id: UUID
    interaction_type: InteractionType
    occurred_on: date
    direction: Direction | None
    summary: str | None
    outcome: str | None
    created_at: datetime
    author: Person
    files: list[AttachmentOut] = []


class ChangeOut(BaseModel):
    """A recorded change. ``changes`` maps each field to its old and new value."""

    id: UUID
    at: datetime
    user: str | None
    entity: str
    action: str
    source: str
    changes: dict[str, list[object]]


class History(BaseModel):
    """Everything that happened with a candidate, newest first in each list."""

    notes: list[NoteOut]
    interactions: list[InteractionOut]
    changes: list[ChangeOut]


# --- Resumes -----------------------------------------------------------------


class Source(BaseModel):
    """The line of the resume that a value came from."""

    page: int
    text: str


class DraftPosition(PositionFields):
    """A job read from a resume. Unlike a saved job, it may still lack its employer or title."""

    employer: OptionalLine = None  # type: ignore[assignment]
    title: OptionalLine = None  # type: ignore[assignment]
    source: Source | None = None
    doubts: list[str] = Field(default=[], description="Fields whose value is not in the text.")


class DraftEducation(EducationFields):
    """An education entry read from a resume."""

    source: Source | None = None
    doubts: list[str] = Field(default=[], description="Fields whose value is not in the text.")


class ResumeDraft(BaseModel):
    """What was read from a resume. Nothing is saved to a candidate before a person approves."""

    candidate: CandidateUpdate
    positions: list[DraftPosition] = []
    education: list[DraftEducation] = []
    sources: dict[str, Source] = Field(default={}, description="Where each value was found.")
    doubts: list[str] = Field(default=[], description="Fields whose value is not in the text.")
    unused: list[Source] = Field(
        default=[], description="Lines that ended up nowhere, in case something was missed."
    )
    shortened: bool = Field(default=False, description="Only the first part was read.")


class ResumeApproval(In):
    """The checked details to save, for a new or an existing candidate."""

    candidate_id: UUID | None = Field(
        default=None, description="Add to this candidate; leave out to create one."
    )
    candidate: CandidateUpdate
    positions: list[PositionIn] = Field(default=[], max_length=100)
    education: list[EducationIn] = Field(default=[], max_length=100)
    document_date: PartialDate = None


class DocumentOut(Out):
    """An uploaded resume."""

    id: UUID
    candidate_id: UUID | None
    filename: str
    mime_type: str
    file_size: int
    status: DocumentStatus
    error: str | None
    document_date: str | None
    uploaded_at: datetime
    page_count: int | None
    text_method: TextMethod | None
    model: str | None


class Uploaded(BaseModel):
    """The result of an upload."""

    document: DocumentOut
    duplicate: bool = Field(description="True if this exact file was already here.")


class Match(BaseModel):
    """Someone in the database who may be the same person."""

    id: UUID
    display_name: str
    current_title: str | None
    current_employer: str | None
    reason: str
    owner: str
    can_edit: bool = Field(description="Whether you may add details to this profile.")


class SimilarResume(BaseModel):
    """Another waiting resume that may be about the same person."""

    id: UUID
    filename: str
    reason: str


class DocumentDetail(DocumentOut):
    """A resume with everything needed to review it."""

    target_id: UUID | None
    text: str | None
    draft: ResumeDraft | None
    matches: list[Match]
    similar: list[SimilarResume]


class Reader(BaseModel):
    """The AI model that reads resumes."""

    provider: str
    model: str
    cloud: bool = Field(description="True if resume text leaves this machine.")


class ResumeQueue(BaseModel):
    """Resumes that are not on a candidate's record yet."""

    reader: Reader
    max_megabytes: int
    items: list[DocumentOut]


# --- Batches and duplicates ---------------------------------------------------


class ImportCreate(In):
    """Start a batch of resumes."""

    name: Line


class ImportOut(BaseModel):
    """A batch and how far it is."""

    id: UUID
    name: str
    is_list: bool = Field(description="True for the rows of a spreadsheet.")
    state: ImportState
    created_at: datetime
    created_by: str
    total: int
    counts: dict[ItemStatus, int] = Field(description="How many have each status, if any.")
    possible_duplicates: int = Field(
        description="Waiting for a check, and maybe about someone who is already here."
    )


class FilesAdded(BaseModel):
    """What an upload added to a batch."""

    added: int
    duplicates: int
    refused: int


class ImportItemOut(BaseModel):
    """One file or row of a batch."""

    id: UUID
    name: str = Field(description="File name with its folder, or the row number.")
    person: str | None
    detail: str | None = Field(description="Title and employer in a spreadsheet row.")
    status: ItemStatus
    error: str | None
    document_id: UUID | None
    candidate_id: UUID | None
    matches: list[Match]
    similar: list[SimilarResume]


class ImportItemPage(BaseModel):
    """One page of a batch."""

    items: list[ImportItemOut]
    total: int
    page: int
    page_size: int


class RowDecision(In):
    """Save a spreadsheet row that may be about someone who is already here."""

    candidate_id: UUID | None = Field(
        default=None, description="Fill gaps on this profile; leave out to add a new candidate."
    )


class ListColumn(BaseModel):
    """A spreadsheet column, and the best guess of where it goes."""

    name: str
    samples: list[str]
    field: ListField


class ListPreview(BaseModel):
    """What a spreadsheet holds, before anything is saved."""

    sheet: str | None = Field(description="The sheet that is read; other sheets are ignored.")
    sheets: int
    rows: int
    columns: list[ListColumn]


class DuplicatePair(BaseModel):
    """Two candidates who may be one person."""

    first: Match
    second: Match
    reason: str
    can_merge: bool = Field(description="Only someone who owns both can merge them.")


class DuplicatePage(BaseModel):
    """One page of possible duplicates."""

    items: list[DuplicatePair]
    total: int
    page: int
    page_size: int


class DifferentPeopleIn(In):
    """Two candidates that turned out to be different people."""

    first_id: UUID
    second_id: UUID


MergeField = Literal[
    "first_name", "middle_name", "last_name", "preferred_name", "suffix", "current_title",
    "current_employer", "career_status", "location_city", "location_state", "location_country",
    "preferred_location", "relocation", "relationship_status", "profile_summary", "source",
]  # fmt: skip


class MergeIn(In):
    """Merge another candidate into this one."""

    candidate_id: UUID = Field(description="The record to merge into this one.")
    take: list[MergeField] = Field(
        default=[], description="Where both have a value, use the other record's for these."
    )


# --- AI ------------------------------------------------------------------------


class AiProviderOut(BaseModel):
    """An AI provider."""

    id: str
    name: str
    cloud: bool
    preferred_models: list[str] = Field(description="Models to list first.")


class AiOptions(BaseModel):
    """The chosen model and the providers on offer."""

    provider: str
    model: str
    providers: list[AiProviderOut]


class AiChoiceIn(In):
    """Choose the model that reads resumes."""

    provider: Line
    model: Line
    allow_cloud: bool = Field(
        default=False, description="Must be true to send resume text to a cloud provider."
    )


# --- Finding candidates ------------------------------------------------------

Sort = Literal["relevance", "name", "title", "employer", "added", "last_contact"]
Filter = Annotated[
    Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] | None,
    BeforeValidator(_blank_to_none),
]


class CandidateFilters(In):
    """Search words and filters. All of them must match."""

    q: Filter = Field(
        default=None,
        description='Words, "phrases", prefix*, AND, OR, NOT and (brackets).',
    )
    about: Filter = Field(
        default=None, description="What to look for by meaning. Sent to the AI provider."
    )
    title: Filter = None
    past_titles: bool = Field(default=True, description="Also look at earlier jobs' titles.")
    employer: Filter = None
    location: Filter = None
    education: Filter = None
    status: list[Relationship] = []
    term: list[UUID] = Field(
        default=[],
        description="Any chosen industry, function or level; every chosen skill or leadership.",
    )
    tag: list[UUID] = Field(default=[], description="Every chosen tag.")
    owner: UUID | None = None
    group: UUID | None = Field(default=None, description="Shared with this group of yours.")
    scope: Literal["mine", "shared", "held"] | None = Field(
        default=None,
        description="Only your own, only those that others share, or only the holding area.",
    )
    min_years: int | None = Field(default=None, ge=0, le=80)
    board: bool = False
    ma: bool = False
    added_from: date | None = None
    added_to: date | None = None
    contacted_since: date | None = None
    not_contacted_since: date | None = Field(
        default=None, description="Last contact was before this date, or never."
    )
    hide_archived: bool = False
    sort: Sort | None = Field(default=None, description="Default: relevance, or newest first.")


class Selection(In):
    """Some candidates: either by id, or all that match a search."""

    candidate_ids: list[UUID] = Field(default=[], max_length=1000)
    filters: CandidateFilters | None = None

    @model_validator(mode="after")
    def check_choice(self) -> Self:
        """Require exactly one of the two."""
        if bool(self.candidate_ids) == (self.filters is not None):
            raise ValueError("Choose candidates, or a search.")
        return self


class TransferIn(Selection):
    """Candidates to give to someone."""

    owner_id: UUID


class ShareManyIn(Selection, SharingIn):
    """Candidates to share, or to stop sharing."""


class TagManyIn(Selection):
    """Tags to put on candidates, or to take off."""

    tags: list[Line] = Field(min_length=1, max_length=100)
    remove: bool = False


class Changed(BaseModel):
    """The result of changing many candidates."""

    candidates: int


class Held(BaseModel):
    """What someone who has left still owns."""

    owner: Person
    candidates: int
    projects: int
    imports: int
    documents: list[DocumentOut] = Field(description="Resumes nobody has checked yet.")


class PagedFilters(CandidateFilters):
    """Filters plus the page to return."""

    page: int = Field(default=1, ge=1, le=100_000)


class Question(In):
    """A question such as "CFOs in Texas who took a company public"."""

    question: Line


class Understood(BaseModel):
    """What the AI made of a question."""

    filters: CandidateFilters
    left_out: str | None = Field(
        description="The part that needs searching by meaning, if that is off."
    )


class MeaningStatus(BaseModel):
    """Whether candidates can be found by meaning."""

    on: bool
    provider: str
    model: str
    waiting: int = Field(description="Candidates that cannot be found by meaning yet.")
    reader: Reader = Field(description="The model that turns a question into filters.")


class SavedSearchIn(In):
    """A search to keep."""

    name: Line
    filters: CandidateFilters


class SavedSearchOut(BaseModel):
    """A search that was kept."""

    id: UUID
    name: str
    filters: CandidateFilters
    new: int | None = Field(
        description="Candidates added since you last opened it; null if it searches by meaning."
    )


class OrganizationOut(BaseModel):
    """A company or school."""

    id: UUID
    names: list[str] = Field(description="Every wording on your candidates, most common first.")
    distinct: int = Field(description="More than 1 if a person joined different names.")
    candidates: int


class OrganizationPair(BaseModel):
    """Two names that may be one company or school."""

    first: OrganizationOut
    second: OrganizationOut


class OrganizationPage(BaseModel):
    """One page of companies or schools."""

    items: list[OrganizationOut]
    alike: list[OrganizationPair]
    total: int
    page: int
    page_size: int


class TwoOrganizations(In):
    """Two companies, or two schools."""

    first_id: UUID
    second_id: UUID


ExportField = Literal[
    "name", "title", "employer", "city", "state", "country", "email", "phone", "linkedin",
    "status", "industries", "functions", "levels", "leadership", "skills", "education", "tags",
    "owner", "source", "last_contact", "added", "archived",
]  # fmt: skip


class ExportRequest(CandidateFilters):
    """The list to export, as shown on screen."""

    format: Literal["csv", "xlsx"] = "xlsx"
    fields: list[ExportField] = Field(min_length=1)


# --- Dashboard ---------------------------------------------------------------


# --- Projects ----------------------------------------------------------------


class ProjectIn(In):
    """Work to hire one or more executives."""

    name: Line
    client: OptionalLine = None
    description: OptionalProse = None
    starts_on: date | None = None
    finishes_on: date | None = None

    @model_validator(mode="after")
    def check_dates(self) -> Self:
        """Refuse a project that finishes before it starts."""
        if self.starts_on and self.finishes_on and self.finishes_on < self.starts_on:
            raise ValueError("The finish date is before the start date.")
        return self


class SlateRow(BaseModel):
    """A slate in a project."""

    id: UUID
    title: str
    role: str | None
    candidates: int = Field(description="How many of its candidates you may open.")


class ProjectRow(BaseModel):
    """A project in a list."""

    id: UUID
    name: str
    client: str | None
    description: str | None
    starts_on: date | None
    finishes_on: date | None
    closed_at: datetime | None
    owner: Person
    is_mine: bool
    is_held: bool = Field(description="The owner has left, so only administrators can open it.")
    is_shared: bool
    can_edit: bool
    slates: list[SlateRow]


class ProjectOut(ProjectRow):
    """A project and who may open it."""

    sharing: Sharing = Field(description="What everyone who can sign in may do.")
    shares: list[ShareOut] = Field(description="Groups it is shared with. Empty unless yours.")


class SlateIn(In):
    """A position to fill."""

    title: Line
    role: OptionalLine = None
    job_description: OptionalProse = None


class SlateNoteIn(In):
    """A note that stays with a slate."""

    content: Prose
    visibility: Visibility = Visibility.TEAM


class SlateNoteCreate(SlateNoteIn):
    """A new note, about the slate or about one candidate on it."""

    entry_id: UUID | None = None


class SlateNoteOut(Out):
    """A note on a slate."""

    id: UUID
    visibility: Visibility
    content: str
    created_at: datetime
    updated_at: datetime | None
    author: Person
    files: list[AttachmentOut] = []


class SlateCandidateOut(BaseModel):
    """A candidate on a slate."""

    id: UUID = Field(description="The place on the slate, not the candidate.")
    candidate_id: UUID
    display_name: str
    current_title: str | None
    current_employer: str | None
    relationship_status: Relationship
    stage: Stage
    added_at: datetime
    is_mine: bool
    hidden_from: int = Field(
        description="How many people can open the project but not this candidate. Yours only."
    )
    elsewhere: list[SlateRef] = Field(description="Other slates they are on that you may open.")
    notes: list[SlateNoteOut]


class SlateOut(BaseModel):
    """A slate with everything on it that you may see."""

    id: UUID
    title: str
    role: str | None
    job_description: str | None
    project_id: UUID
    project: str
    is_closed: bool
    can_edit: bool
    files: list[AttachmentOut]
    notes: list[SlateNoteOut]
    candidates: list[SlateCandidateOut]


class SlateAddIn(In):
    """Candidates to put on a slate."""

    candidate_ids: list[UUID] = Field(min_length=1, max_length=1000)


class StageIn(In):
    """How far a candidate is."""

    stage: Stage


class RecentCandidate(BaseModel):
    """A candidate this person opened lately."""

    id: UUID
    display_name: str
    current_title: str | None
    current_employer: str | None
    viewed_at: datetime


class Activity(BaseModel):
    """A recent change to any candidate."""

    id: UUID
    at: datetime
    user: str | None
    candidate_id: UUID
    candidate_name: str
    entity: str
    action: str


class Dashboard(BaseModel):
    """Numbers and lists for the first screen."""

    total: int
    needs_review: int
    added_last_30_days: int
    archived: int
    resumes_waiting: int
    recently_viewed: list[RecentCandidate]
    activity: list[Activity]
