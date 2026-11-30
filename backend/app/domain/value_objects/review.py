"""The monthly review of a campaign: its states, the kinds of event stored and the causes of a reopening."""

from enum import StrEnum


class ReviewState(StrEnum):
    """Where a campaign stands in a month. Derived, never stored: only the review events are."""

    IN_PROGRESS = "in_progress"
    PENDING_REVIEW = "pending_review"
    REVIEWED = "reviewed"
    CLOSED = "closed"


class ReviewKind(StrEnum):
    """The two kinds of event stored: a review, and a reopening that returns the campaign to pending review."""

    REVIEWED = "reviewed"
    REOPENED = "reopened"


class ReviewCause(StrEnum):
    """Why a review was reopened: the user withdrew it, an edit of a flight changed its billing after it, or an edit of
    the campaign changed a cost of its margin (desk-costs)."""

    WITHDRAWN = "withdrawn"
    ADJUSTMENT = "adjustment"
    CARRYOVER = "carryover"
    CARRYOVER_BILLABLE = "carryover_billable"
    FIXED_COST = "fixed_cost"
    EXTRA_COST = "extra_cost"
    REBATE_EXCEPTION = "rebate_exception"

    @property
    def names_a_flight(self) -> bool:
        """The three edits of a flight name the flight they changed; a withdrawal and the costs of a campaign name
        none."""
        return self in (ReviewCause.ADJUSTMENT, ReviewCause.CARRYOVER, ReviewCause.CARRYOVER_BILLABLE)
