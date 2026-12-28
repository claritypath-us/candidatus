"""Database tables. Migrations in ``migrations/versions`` must match."""

from datetime import date, datetime
from typing import Any, ClassVar
from uuid import UUID, uuid4

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Computed,
    DateTime,
    ForeignKey,
    Index,
    LargeBinary,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from candidatus.enums import (
    CareerStatus,
    ChangeSource,
    ContactKind,
    Direction,
    DocumentStatus,
    EmployeeBand,
    IdentityKind,
    ImportState,
    InteractionType,
    ItemStatus,
    NoteType,
    OrganizationKind,
    PassageKind,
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

_CODES = (
    CareerStatus, ChangeSource, ContactKind, Direction, DocumentStatus, EmployeeBand,
    IdentityKind, ImportState, InteractionType, ItemStatus, NoteType, OrganizationKind,
    PassageKind, Relationship, Relocation,
    RevenueBand, Role, Sharing, Stage, TermKind, TextMethod, Verification, Visibility,
)  # fmt: skip


class Base(DeclarativeBase):
    """Shared column types and constraint names."""

    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s",
            "pk": "pk_%(table_name)s",
        }
    )
    type_annotation_map: ClassVar[dict[Any, Any]] = {
        datetime: DateTime(timezone=True),
        str: Text(),
        dict[str, Any]: JSONB(none_as_null=True),
        # Codes are plain text; Pydantic validates them on the way in.
        **{code: String(32) for code in _CODES},
    }


class User(Base):
    """A person who can sign in."""

    __tablename__ = "users"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    email: Mapped[str] = mapped_column(unique=True)
    name: Mapped[str]
    role: Mapped[Role]
    # Google's permanent id for the account, known after the first sign-in.
    google_id: Mapped[str | None] = mapped_column(unique=True)
    default_sharing: Mapped[Sharing] = mapped_column(default=Sharing.PRIVATE)
    # New candidates are shared with this group, if there is one, instead of with everyone.
    default_group_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("groups.id", ondelete="SET NULL", use_alter=True)
    )
    # While this is off, everything the person owns is held for administrators.
    is_active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    groups: Mapped[list["Group"]] = relationship(secondary="group_members", viewonly=True)


class Group(Base):
    """People who share candidates with each other."""

    __tablename__ = "groups"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(unique=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    members: Mapped[list[User]] = relationship(secondary="group_members", order_by=User.name)


class GroupMember(Base):
    """Someone in a group."""

    __tablename__ = "group_members"

    group_id: Mapped[UUID] = mapped_column(
        ForeignKey("groups.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )


class CandidateShare(Base):
    """A group that may open a candidate. ``access`` is never private."""

    __tablename__ = "candidate_shares"

    candidate_id: Mapped[UUID] = mapped_column(
        ForeignKey("candidates.id", ondelete="CASCADE"), primary_key=True
    )
    group_id: Mapped[UUID] = mapped_column(
        ForeignKey("groups.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    access: Mapped[Sharing]
    group: Mapped[Group] = relationship()


class LoginSession(Base):
    """A signed-in browser. Only a hash of its cookie is stored."""

    __tablename__ = "login_sessions"

    token_hash: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    last_seen_at: Mapped[datetime] = mapped_column(server_default=func.now())
    user: Mapped[User] = relationship()


class SignInLink(Base):
    """A one-time link that signs someone in without Google. Only a hash of it is stored."""

    __tablename__ = "sign_in_links"

    token_hash: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    expires_at: Mapped[datetime]
    user: Mapped[User] = relationship()


class Term(Base):
    """One entry in an extendable list, such as an industry or a skill."""

    __tablename__ = "terms"
    __table_args__ = (UniqueConstraint("kind", "normalized_name"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    kind: Mapped[TermKind]
    name: Mapped[str]
    normalized_name: Mapped[str]
    parent_id: Mapped[UUID | None] = mapped_column(ForeignKey("terms.id"), index=True)
    is_active: Mapped[bool] = mapped_column(default=True)


class Tag(Base):
    """A free-form label."""

    __tablename__ = "tags"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    name: Mapped[str]
    normalized_name: Mapped[str] = mapped_column(unique=True)


class Organization(Base):
    """A company or school. Its name is shown as candidates have it, so it is not kept here."""

    __tablename__ = "organizations"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    kind: Mapped[OrganizationKind]


class OrganizationName(Base):
    """One spelling of an organization, reduced by ``text.organization_key``."""

    __tablename__ = "organization_names"
    __table_args__ = (
        Index(
            "ix_organization_names_key_trgm",
            "key",
            postgresql_using="gin",
            postgresql_ops={"key": "gin_trgm_ops"},
        ),
    )

    kind: Mapped[OrganizationKind] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(primary_key=True)
    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    )


class DifferentOrganizations(Base):
    """Two organizations with similar names that someone has checked and found to be different."""

    __tablename__ = "different_organizations"

    first_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), primary_key=True
    )
    second_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), primary_key=True, index=True
    )


class Candidate(Base):
    """One person, with one permanent id."""

    __tablename__ = "candidates"
    __table_args__ = (
        Index(
            "ix_candidates_normalized_name_trgm",
            "normalized_name",
            postgresql_using="gin",
            postgresql_ops={"normalized_name": "gin_trgm_ops"},
        ),
        Index("ix_candidates_created_at_id", "created_at", "id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    first_name: Mapped[str | None]
    middle_name: Mapped[str | None]
    last_name: Mapped[str | None]
    preferred_name: Mapped[str | None]
    suffix: Mapped[str | None]
    display_name: Mapped[str]
    normalized_name: Mapped[str]
    current_title: Mapped[str | None]
    current_employer: Mapped[str | None]
    # Set when the candidate is reindexed, like the two others that point to organizations.
    current_company_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("organizations.id"), index=True
    )
    career_status: Mapped[CareerStatus | None]
    location_city: Mapped[str | None]
    location_state: Mapped[str | None]
    location_country: Mapped[str | None]
    preferred_location: Mapped[str | None]
    relocation: Mapped[Relocation | None]
    relationship_status: Mapped[Relationship] = mapped_column(index=True)
    profile_summary: Mapped[str | None]
    source: Mapped[str | None]
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    # What everyone who can sign in may do. Groups are in ``shares``.
    sharing: Mapped[Sharing] = mapped_column(default=Sharing.PRIVATE)
    created_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now())
    last_verified_at: Mapped[datetime | None]
    archived_at: Mapped[datetime | None]
    # Set when this turned out to be the same person as another record. The row stays as it was, so
    # the merge can be undone, but lists and searches leave it out.
    merged_into_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("candidates.id", ondelete="CASCADE"), index=True
    )

    owner: Mapped[User] = relationship(foreign_keys=[owner_id])
    creator: Mapped[User | None] = relationship(foreign_keys=[created_by])
    shares: Mapped[list[CandidateShare]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True
    )
    contacts: Mapped[list["Contact"]] = relationship(
        order_by="Contact.position", cascade="all, delete-orphan", passive_deletes=True
    )
    positions: Mapped[list["Position"]] = relationship(
        order_by=lambda: (Position.is_current.desc(), Position.start_date.desc().nulls_last()),
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    education: Mapped[list["Education"]] = relationship(
        order_by=lambda: Education.graduation_year.desc().nulls_last(),
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    terms: Mapped[list["CandidateTerm"]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True
    )
    tags: Mapped[list[Tag]] = relationship(secondary="candidate_tags", order_by=Tag.name)


class Contact(Base):
    """An email, phone, link or other name. The first of a kind is the main one."""

    __tablename__ = "candidate_contacts"
    __table_args__ = (Index("ix_candidate_contacts_lookup", "kind", "normalized_value"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    candidate_id: Mapped[UUID] = mapped_column(
        ForeignKey("candidates.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[ContactKind]
    value: Mapped[str]
    normalized_value: Mapped[str]
    position: Mapped[int]
    source: Mapped[ChangeSource]
    verification: Mapped[Verification]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


_PARTIAL_DATE = r"~ '^\d{4}(-(0[1-9]|1[0-2]))?$'"


class Position(Base):
    """One job. Dates are ``YYYY`` or ``YYYY-MM``, as precise as the source was."""

    __tablename__ = "candidate_positions"
    __table_args__ = (
        CheckConstraint(f"start_date {_PARTIAL_DATE}", name="start_date"),
        CheckConstraint(f"end_date {_PARTIAL_DATE}", name="end_date"),
        CheckConstraint("NOT (is_current AND end_date IS NOT NULL)", name="current_has_no_end"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    candidate_id: Mapped[UUID] = mapped_column(
        ForeignKey("candidates.id", ondelete="CASCADE"), index=True
    )
    employer: Mapped[str]
    company_id: Mapped[UUID | None] = mapped_column(ForeignKey("organizations.id"), index=True)
    title: Mapped[str]
    function_id: Mapped[UUID | None] = mapped_column(ForeignKey("terms.id"))
    industry_id: Mapped[UUID | None] = mapped_column(ForeignKey("terms.id"))
    ownership_id: Mapped[UUID | None] = mapped_column(ForeignKey("terms.id"))
    location: Mapped[str | None]
    start_date: Mapped[str | None]
    end_date: Mapped[str | None]
    is_current: Mapped[bool] = mapped_column(default=False)
    responsibilities: Mapped[str | None]
    achievements: Mapped[str | None]
    revenue_band: Mapped[RevenueBand | None]
    employee_band: Mapped[EmployeeBand | None]
    team_size: Mapped[int | None]
    pnl_responsibility: Mapped[str | None]
    geographic_scope: Mapped[str | None]
    board_experience: Mapped[bool] = mapped_column(default=False)
    ma_experience: Mapped[bool] = mapped_column(default=False)
    source: Mapped[ChangeSource]
    verification: Mapped[Verification]


class Education(Base):
    """A degree, certification or license."""

    __tablename__ = "candidate_education"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    candidate_id: Mapped[UUID] = mapped_column(
        ForeignKey("candidates.id", ondelete="CASCADE"), index=True
    )
    is_certification: Mapped[bool] = mapped_column(default=False)
    institution: Mapped[str | None]
    school_id: Mapped[UUID | None] = mapped_column(ForeignKey("organizations.id"), index=True)
    degree: Mapped[str | None]
    field_of_study: Mapped[str | None]
    graduation_year: Mapped[int | None]
    source: Mapped[ChangeSource]
    verification: Mapped[Verification]


class CandidateTerm(Base):
    """An industry, function, leadership area, level or skill a candidate has."""

    __tablename__ = "candidate_terms"

    candidate_id: Mapped[UUID] = mapped_column(
        ForeignKey("candidates.id", ondelete="CASCADE"), primary_key=True
    )
    term_id: Mapped[UUID] = mapped_column(ForeignKey("terms.id"), primary_key=True, index=True)
    source: Mapped[ChangeSource]
    verification: Mapped[Verification]
    term: Mapped[Term] = relationship()


class CandidateTag(Base):
    """A tag on a candidate."""

    __tablename__ = "candidate_tags"

    candidate_id: Mapped[UUID] = mapped_column(
        ForeignKey("candidates.id", ondelete="CASCADE"), primary_key=True
    )
    tag_id: Mapped[UUID] = mapped_column(
        ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Note(Base):
    """A dated recruiter note."""

    __tablename__ = "candidate_notes"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    candidate_id: Mapped[UUID] = mapped_column(
        ForeignKey("candidates.id", ondelete="CASCADE"), index=True
    )
    note_type: Mapped[NoteType]
    visibility: Mapped[Visibility]
    content: Mapped[str]
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime | None]
    author: Mapped[User] = relationship()


class Interaction(Base):
    """A call, email, meeting or other contact."""

    __tablename__ = "candidate_interactions"
    __table_args__ = (Index(None, "candidate_id", "occurred_on"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    candidate_id: Mapped[UUID] = mapped_column(ForeignKey("candidates.id", ondelete="CASCADE"))
    interaction_type: Mapped[InteractionType]
    occurred_on: Mapped[date]
    direction: Mapped[Direction | None]
    summary: Mapped[str | None]
    outcome: Mapped[str | None]
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    author: Mapped[User] = relationship()


class Document(Base):
    """A resume file and everything read from it. ``candidate_id`` is set on approval."""

    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint(f"document_date {_PARTIAL_DATE}", name="document_date"),
        Index(None, "status", "uploaded_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    candidate_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("candidates.id", ondelete="CASCADE"), index=True
    )
    # Whose profile it was uploaded from. Nothing is added to them before approval.
    target_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("candidates.id", ondelete="CASCADE"), index=True
    )
    # The batch whose pause and cancel buttons apply to it.
    import_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("imports.id", ondelete="SET NULL"), index=True
    )
    filename: Mapped[str]
    mime_type: Mapped[str]
    file_size: Mapped[int]
    # Not unique: two people may each hold the same file privately.
    sha256: Mapped[str] = mapped_column(index=True)
    document_date: Mapped[str | None]
    uploaded_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    uploaded_at: Mapped[datetime] = mapped_column(server_default=func.now())
    reviewed_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None]

    status: Mapped[DocumentStatus]
    error: Mapped[str | None]
    attempts: Mapped[int] = mapped_column(default=0)
    claimed_at: Mapped[datetime | None]

    # Pages are separated by form feeds.
    text: Mapped[str | None]
    text_method: Mapped[TextMethod | None]
    page_count: Mapped[int | None]
    read_ms: Mapped[int | None]

    draft: Mapped[dict[str, Any] | None]
    model: Mapped[str | None]
    parse_ms: Mapped[int | None]
    input_tokens: Mapped[int | None]
    output_tokens: Mapped[int | None]


class DocumentFile(Base):
    """The original file, unchanged. Kept apart so lists never load it."""

    __tablename__ = "document_files"

    document_id: Mapped[UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True
    )
    content: Mapped[bytes] = mapped_column(LargeBinary)


class ImportBatch(Base):
    """Many resumes, or the rows of one spreadsheet, added together."""

    __tablename__ = "imports"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    name: Mapped[str]
    is_list: Mapped[bool] = mapped_column(default=False)
    state: Mapped[ImportState]
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    author: Mapped[User] = relationship()


class ImportItem(Base):
    """One file or row of a batch. ``status`` is empty while its document tells the progress."""

    __tablename__ = "import_items"
    __table_args__ = (Index(None, "import_id", "position"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    import_id: Mapped[UUID] = mapped_column(ForeignKey("imports.id", ondelete="CASCADE"))
    position: Mapped[int]
    filename: Mapped[str]
    status: Mapped[ItemStatus | None]
    error: Mapped[str | None]
    document_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    candidate_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("candidates.id", ondelete="SET NULL"), index=True
    )
    # A spreadsheet row, only until it is saved or skipped.
    data: Mapped[dict[str, Any] | None]


class IdentityKey(Base):
    """Something that identifies the person in a profile or resume, such as an email address.

    Two records with the same key are probably about one person. Text keys are fingerprints that
    nearly identical resumes share.
    """

    __tablename__ = "identity_keys"
    __table_args__ = (Index(None, "kind", "value"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    candidate_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("candidates.id", ondelete="CASCADE"), index=True
    )
    document_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[IdentityKind]
    value: Mapped[str]


class DifferentPeople(Base):
    """Two candidates that someone has checked and found to be different people."""

    __tablename__ = "different_people"

    first_id: Mapped[UUID] = mapped_column(
        ForeignKey("candidates.id", ondelete="CASCADE"), primary_key=True
    )
    second_id: Mapped[UUID] = mapped_column(
        ForeignKey("candidates.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    decided_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    decided_at: Mapped[datetime] = mapped_column(server_default=func.now())


class CandidateMerge(Base):
    """Two records joined into one, with what is needed to undo it."""

    __tablename__ = "candidate_merges"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    kept_id: Mapped[UUID] = mapped_column(
        ForeignKey("candidates.id", ondelete="CASCADE"), index=True
    )
    merged_id: Mapped[UUID] = mapped_column(
        ForeignKey("candidates.id", ondelete="CASCADE"), index=True
    )
    record: Mapped[dict[str, Any]]
    merged_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    merged_at: Mapped[datetime] = mapped_column(server_default=func.now())
    request_id: Mapped[str]
    undone_at: Mapped[datetime | None]
    undo_request_id: Mapped[str | None]
    author: Mapped[User] = relationship()
    merged: Mapped[Candidate] = relationship(foreign_keys=[merged_id])


class ProjectShare(Base):
    """A group that may open a project. ``access`` is never private."""

    __tablename__ = "project_shares"

    project_id: Mapped[UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True
    )
    group_id: Mapped[UUID] = mapped_column(
        ForeignKey("groups.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    access: Mapped[Sharing]
    group: Mapped[Group] = relationship()


class Project(Base):
    """Work to hire one or more executives. Owned and shared like a candidate."""

    __tablename__ = "projects"
    __table_args__ = (CheckConstraint("finishes_on >= starts_on", name="dates"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    name: Mapped[str]
    client: Mapped[str | None]
    description: Mapped[str | None]
    starts_on: Mapped[date | None]
    finishes_on: Mapped[date | None]
    closed_at: Mapped[datetime | None]
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    # What everyone who can sign in may do. Groups are in ``shares``.
    sharing: Mapped[Sharing] = mapped_column(default=Sharing.PRIVATE)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    owner: Mapped[User] = relationship()
    shares: Mapped[list[ProjectShare]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True
    )


class Slate(Base):
    """One position to fill in a project, with the people considered for it."""

    __tablename__ = "slates"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str]
    role: Mapped[str | None]
    job_description: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    project: Mapped[Project] = relationship()


class SlateCandidate(Base):
    """A candidate on a slate. Lists show it only to people who may open the candidate too."""

    __tablename__ = "slate_candidates"
    __table_args__ = (UniqueConstraint("slate_id", "candidate_id"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    slate_id: Mapped[UUID] = mapped_column(ForeignKey("slates.id", ondelete="CASCADE"))
    candidate_id: Mapped[UUID] = mapped_column(
        ForeignKey("candidates.id", ondelete="CASCADE"), index=True
    )
    stage: Mapped[Stage] = mapped_column(default=Stage.CONSIDERING)
    added_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    added_at: Mapped[datetime] = mapped_column(server_default=func.now())
    slate: Mapped[Slate] = relationship()
    candidate: Mapped[Candidate] = relationship()


class SlateNote(Base):
    """A note on a slate, or on one candidate there. Never shown outside the slate."""

    __tablename__ = "slate_notes"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    slate_id: Mapped[UUID] = mapped_column(ForeignKey("slates.id", ondelete="CASCADE"), index=True)
    slate_candidate_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("slate_candidates.id", ondelete="CASCADE"), index=True
    )
    visibility: Mapped[Visibility]
    content: Mapped[str]
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime | None]
    author: Mapped[User] = relationship()


class Attachment(Base):
    """A file on a note, a logged contact, a slate or a slate's note; exactly one of these."""

    __tablename__ = "attachments"
    __table_args__ = (
        CheckConstraint(
            "num_nonnulls(note_id, interaction_id, slate_id, slate_note_id) = 1", name="one_parent"
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    note_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("candidate_notes.id", ondelete="CASCADE"), index=True
    )
    interaction_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("candidate_interactions.id", ondelete="CASCADE"), index=True
    )
    slate_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("slates.id", ondelete="CASCADE"), index=True
    )
    slate_note_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("slate_notes.id", ondelete="CASCADE"), index=True
    )
    filename: Mapped[str]
    file_size: Mapped[int]
    uploaded_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    uploaded_at: Mapped[datetime] = mapped_column(server_default=func.now())


class AttachmentFile(Base):
    """The file itself. Kept apart so lists never load it."""

    __tablename__ = "attachment_files"

    attachment_id: Mapped[UUID] = mapped_column(
        ForeignKey("attachments.id", ondelete="CASCADE"), primary_key=True
    )
    content: Mapped[bytes] = mapped_column(LargeBinary)


class AppSetting(Base):
    """A choice made in Settings, such as which AI reads resumes."""

    __tablename__ = "app_settings"

    name: Mapped[str] = mapped_column(primary_key=True)
    value: Mapped[dict[str, Any]]


class CandidateSearch(Base):
    """Search text for one candidate, rebuilt whenever the candidate changes.

    ``team_text`` leaves out restricted notes; ``full_text`` includes them.
    """

    __tablename__ = "candidate_search"
    __table_args__ = (
        Index(None, "team_text", postgresql_using="gin"),
        Index(None, "full_text", postgresql_using="gin"),
    )

    candidate_id: Mapped[UUID] = mapped_column(
        ForeignKey("candidates.id", ondelete="CASCADE"), primary_key=True
    )
    team_text: Mapped[str] = mapped_column(TSVECTOR)
    restricted_text: Mapped[str] = mapped_column(TSVECTOR)
    full_text: Mapped[str] = mapped_column(
        TSVECTOR, Computed("team_text || restricted_text", persisted=True)
    )


DIMENSIONS = 1024


class Passage(Base):
    """A part of a profile, for searching by meaning and for showing why someone was found.

    Notes and contact details are never part of a passage, because passages go to the AI provider.
    """

    __tablename__ = "candidate_passages"
    __table_args__ = (
        Index(
            "ix_candidate_passages_embedding",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    candidate_id: Mapped[UUID] = mapped_column(
        ForeignKey("candidates.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[PassageKind]
    heading: Mapped[str]
    text: Mapped[str]
    # Empty until the model has read it, or when another model has taken over.
    embedding: Mapped[Any | None] = mapped_column(Vector(DIMENSIONS))
    model: Mapped[str | None] = mapped_column(index=True)


class SavedSearch(Base):
    """A search someone wants to repeat."""

    __tablename__ = "saved_searches"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str]
    filters: Mapped[dict[str, Any]]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    opened_at: Mapped[datetime] = mapped_column(server_default=func.now())


class CandidateView(Base):
    """When someone last opened a candidate."""

    __tablename__ = "candidate_views"

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    candidate_id: Mapped[UUID] = mapped_column(
        ForeignKey("candidates.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    viewed_at: Mapped[datetime] = mapped_column(server_default=func.now())


class AuditEntry(Base):
    """One recorded change. Never holds note text."""

    __tablename__ = "audit_log"
    __table_args__ = (Index(None, "candidate_id", "at"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    at: Mapped[datetime] = mapped_column(server_default=func.now(), index=True)
    user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    request_id: Mapped[str]
    # No foreign key: the fact that a deletion happened must outlive the candidate.
    candidate_id: Mapped[UUID | None]
    entity: Mapped[str]
    entity_id: Mapped[UUID | None]
    action: Mapped[str]
    changes: Mapped[dict[str, Any]] = mapped_column(default=dict)
    source: Mapped[ChangeSource]
    restricted: Mapped[bool] = mapped_column(default=False)
    user: Mapped[User | None] = relationship()
