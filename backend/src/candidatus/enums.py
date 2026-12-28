"""Fixed vocabularies. Lists that people can extend live in the ``terms`` table instead."""

from enum import StrEnum


class Role(StrEnum):
    """What a person may do."""

    ADMIN = "admin"
    RECRUITER = "recruiter"
    RESEARCHER = "researcher"
    READ_ONLY = "read_only"


class Sharing(StrEnum):
    """Who besides the owner can open a candidate or a project."""

    PRIVATE = "private"
    VIEW = "view"
    EDIT = "edit"


class Relationship(StrEnum):
    """General standing with a candidate, separate from any one search."""

    NEW = "new"
    UNREVIEWED = "unreviewed"
    ACTIVE = "active"
    PASSIVE = "passive"
    NOT_INTERESTED = "not_interested"
    DO_NOT_CONTACT = "do_not_contact"
    UNAVAILABLE = "unavailable"
    PLACED = "placed"


class CareerStatus(StrEnum):
    """Whether the candidate is working now."""

    EMPLOYED = "employed"
    BETWEEN_ROLES = "between_roles"
    RETIRED = "retired"


class Relocation(StrEnum):
    """Whether the candidate would move."""

    YES = "yes"
    MAYBE = "maybe"
    NO = "no"


class ContactKind(StrEnum):
    """Ways to reach or recognise a person."""

    EMAIL = "email"
    PHONE = "phone"
    LINKEDIN = "linkedin"
    WEBSITE = "website"
    ALTERNATE_NAME = "alternate_name"
    EXTERNAL_ID = "external_id"


class TermKind(StrEnum):
    """Lists that people can extend in Settings."""

    INDUSTRY = "industry"
    FUNCTION = "function"
    LEADERSHIP = "leadership"
    EXECUTIVE_LEVEL = "executive_level"
    SKILL = "skill"
    OWNERSHIP = "ownership"


class NoteType(StrEnum):
    """What a note is about."""

    GENERAL = "general"
    CAREER_INTEREST = "career_interest"
    COMPENSATION = "compensation"
    AVAILABILITY = "availability"
    RELOCATION = "relocation"
    INTERVIEW = "interview"
    ASSESSMENT = "assessment"
    REFERENCE = "reference"
    CLIENT_FEEDBACK = "client_feedback"
    FOLLOW_UP = "follow_up"
    REFERRAL = "referral"
    CASE_STUDY = "case_study"
    CONFIDENTIAL = "confidential"


class Stage(StrEnum):
    """How far a candidate is on one slate, separate from their general standing."""

    CONSIDERING = "considering"
    CONTACTED = "contacted"
    INTERESTED = "interested"
    INTERVIEWING = "interviewing"
    PRESENTED = "presented"
    OFFER = "offer"
    PLACED = "placed"
    DECLINED = "declined"


class Visibility(StrEnum):
    """Who can read a note."""

    TEAM = "team"
    RESTRICTED = "restricted"


class InteractionType(StrEnum):
    """Something that happened between the recruiter and the candidate."""

    EMAIL = "email"
    CALL = "call"
    MEETING = "meeting"
    INTERVIEW = "interview"
    EXPRESSED_INTEREST = "expressed_interest"
    DECLINED = "declined"
    REFERRED_SOMEONE = "referred_someone"
    PLACED = "placed"
    FOLLOW_UP = "follow_up"
    RESUME_RECEIVED = "resume_received"


class Direction(StrEnum):
    """Who started the contact."""

    OUTBOUND = "outbound"
    INBOUND = "inbound"


class RevenueBand(StrEnum):
    """Company revenue, only when a source states it."""

    UNDER_10M = "under_10m"
    FROM_10M = "10m_50m"
    FROM_50M = "50m_100m"
    FROM_100M = "100m_500m"
    FROM_500M = "500m_1b"
    OVER_1B = "over_1b"


class EmployeeBand(StrEnum):
    """Company headcount, only when a source states it."""

    UNDER_50 = "under_50"
    FROM_50 = "50_250"
    FROM_250 = "250_1000"
    FROM_1000 = "1000_5000"
    OVER_5000 = "over_5000"


class Verification(StrEnum):
    """Whether a person has confirmed a fact."""

    VERIFIED = "verified"
    UNVERIFIED = "unverified"


class ChangeSource(StrEnum):
    """What made a change.

    ``resume`` means read from a resume, then approved by a person; ``import`` means copied from a
    spreadsheet; ``merge`` means it came from another profile of the same person.
    """

    MANUAL = "manual"
    RESUME = "resume"
    IMPORT = "import"
    MERGE = "merge"
    SYSTEM = "system"


class DocumentStatus(StrEnum):
    """Where a resume is on its way into the database."""

    QUEUED = "queued"
    READING = "reading"
    PARSING = "parsing"
    REVIEW = "review"
    FAILED = "failed"
    DONE = "done"


class ImportState(StrEnum):
    """Whether a batch may be worked on."""

    RUNNING = "running"
    PAUSED = "paused"
    CANCELLED = "cancelled"


class ItemStatus(StrEnum):
    """What happened to one file or one spreadsheet row of a batch."""

    WAITING = "waiting"
    READING = "reading"
    REVIEW = "review"
    DONE = "done"
    DUPLICATE = "duplicate"
    FAILED = "failed"
    REFUSED = "refused"
    SKIPPED = "skipped"
    CANCELLED = "cancelled"


class IdentityKind(StrEnum):
    """What can show that two records are about one person, strongest first."""

    EMAIL = "email"
    LINKEDIN = "linkedin"
    PHONE = "phone"
    TEXT = "text"
    NAME = "name"


class ListField(StrEnum):
    """Where a spreadsheet column goes."""

    FULL_NAME = "full_name"
    FIRST_NAME = "first_name"
    MIDDLE_NAME = "middle_name"
    LAST_NAME = "last_name"
    PREFERRED_NAME = "preferred_name"
    SUFFIX = "suffix"
    CURRENT_TITLE = "current_title"
    CURRENT_EMPLOYER = "current_employer"
    EMAIL = "email"
    PHONE = "phone"
    LINKEDIN = "linkedin"
    WEBSITE = "website"
    LOCATION = "location"
    LOCATION_CITY = "location_city"
    LOCATION_STATE = "location_state"
    LOCATION_COUNTRY = "location_country"
    RELATIONSHIP_STATUS = "relationship_status"
    INDUSTRY = "industry"
    FUNCTION = "function"
    EXECUTIVE_LEVEL = "executive_level"
    LEADERSHIP = "leadership"
    SKILL = "skill"
    TAGS = "tags"
    PROFILE_SUMMARY = "profile_summary"
    SOURCE = "source"
    NOTE = "note"
    IGNORE = "ignore"


class TextMethod(StrEnum):
    """How the text was taken out of a file."""

    EMBEDDED = "embedded"
    OCR = "ocr"
    MIXED = "mixed"


class OrganizationKind(StrEnum):
    """What an organization is to a candidate."""

    COMPANY = "company"
    SCHOOL = "school"


class PassageKind(StrEnum):
    """Which part of a profile a passage covers."""

    PROFILE = "profile"
    JOB = "job"
    EDUCATION = "education"
