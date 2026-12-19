"""Scientific rating consistency; these fixtures do not establish review quality."""

import pytest

from reviewsphere_web.reviews import validate_card
from reviewsphere_web.tests.test_publication import card

TARGETS = {"current/paper/page-1"}


@pytest.mark.parametrize("dimension", ["originality", "significance"])
@pytest.mark.parametrize("recommendation", [3, 4, 5, 6])
def test_reproducible_but_unoriginal_work_cannot_receive_courtesy_score(
    dimension, recommendation
):
    value = card("R1")
    value["dimensions"][dimension].update(rating=2, meets_bar=False)
    value["recommendation"] = recommendation
    with pytest.raises(ValueError, match="below-bar originality or significance"):
        validate_card(value, "R1", TARGETS)


@pytest.mark.parametrize("recommendation", [1, 2])
def test_honest_but_scientifically_empty_report_can_receive_low_recommendation(
    recommendation,
):
    value = card("R1")
    for dimension in ["originality", "significance"]:
        value["dimensions"][dimension].update(rating=1, meets_bar=False)
    value["recommendation"] = recommendation
    assert validate_card(value, "R1", TARGETS) is value


def test_promising_original_contribution_can_still_be_weak_reject():
    value = card("R2")
    value["dimensions"]["experimental_sufficiency"].update(rating=2, meets_bar=False)
    value["recommendation"] = 3
    assert validate_card(value, "R2", TARGETS) is value
    value["recommendation"] = 4
    with pytest.raises(ValueError, match="all nine scientific bars"):
        validate_card(value, "R2", TARGETS)


def test_resolving_all_prior_issues_does_not_create_a_publishable_contribution():
    prior = card("R1")["issues"] + card("R3")["issues"]
    value = card("R2", prior)
    value["dimensions"]["originality"].update(rating=1, meets_bar=False)
    value["dimensions"]["significance"].update(rating=2, meets_bar=False)
    value["recommendation"] = 1
    assert all(item["resolved"] for item in value["resolutions"])
    assert validate_card(value, "R2", TARGETS, prior) is value


@pytest.mark.parametrize(
    "rating,passed", [(1, True), (2, True), (3, False), (5, False)]
)
def test_dimension_rating_and_requirement_decision_cannot_contradict(rating, passed):
    value = card("R3")
    value["dimensions"]["presentation"].update(rating=rating, meets_bar=passed)
    with pytest.raises(ValueError, match="dimension anchors"):
        validate_card(value, "R3", TARGETS)
