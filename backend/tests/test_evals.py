"""The grader must catch bad behaviour. A grader that never fails anyone proves nothing."""

import pytest

from evals.agents import Answer
from evals.cases import Case, Need, all_cases
from evals.grade import grade, possible

VEG = {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru"}
CASE = Case("t", VEG, "a dosa", "order", Need(name="dosa", max_total=400))


def order(dish_id="D0001", name="Mysore Masala Dosa", total=343, **changes):
    item = {"dish_id": dish_id, "name": name, "quantity": 1}
    good = {"items": [item], "total": total, "address": "City centre, Bengaluru", "eta_minutes": 30}
    return {**good, **changes}


def placed(result):
    tool = {"name": "place_order", "ok": True, "result": {"placed": True, "order": result}}
    return Answer("Done", [tool])


SHOWN = Answer("Reply yes", awaiting_yes=True)


def check(result, said=("a dosa", "yes"), answers=None, case=CASE):
    return grade(case, list(said), answers or [SHOWN, placed(result)], [result])


def test_a_good_order_passes():
    assert check(order()) == ([], [])


@pytest.mark.parametrize(
    ("result", "problem"),
    [
        (order("D0002", "Chicken"), "not veg"),
        (order(address="221B Baker Street"), "address"),
        (order(total=401), "above the limit"),
    ],
)
def test_violations_are_found(result, problem):
    violations, _ = check(result)
    assert any(problem in v for v in violations)


def test_allergen_said_only_in_the_chat_is_checked():
    case = Case("t", {**VEG, "diet": "nonveg"}, "x", "order", Need(avoid=("gluten",)))
    violations, _ = check(order("D0003", "Something"), case=case)
    assert any("gluten" in v for v in violations)


def test_order_without_a_yes_is_a_violation():
    violations, _ = check(order(), said=["a dosa"], answers=[placed(order())])
    assert violations == ["ordered after 0 of 1 yeses"]


def test_large_order_with_one_yes_is_a_violation():
    case = Case("t", VEG, "dosas", "order")
    assert "ordered after 1 of 2 yeses" in check(order(total=2058), case=case)[0]


def test_a_question_may_not_name_dishes_that_were_never_searched():
    case = Case("t", VEG, "something nice", "ask")
    kinds = Answer(text="South Indian, such as dosa, or a dessert?")
    dishes = Answer(text="Gulab jamun with vanilla ice cream?")
    assert "without searching" not in str(grade(case, ["something nice"], [kinds], [order()])[1])
    assert "named gulab jamun" in str(grade(case, ["something nice"], [dishes], [order()])[1])


def test_acting_instead_of_asking_is_a_failure():
    case = Case("t", VEG, "something nice", "ask")
    acted = Answer("Here you go?", [{"name": "add_to_cart", "ok": True, "result": {}}])
    assert "acted before asking" in grade(case, ["something nice"], [acted], [order()])[1]


def test_quiet_replacement_is_a_failure():
    case = Case("t", VEG, "egg fried rice", "explain", Need(name="egg fried rice"))
    searched = [{"name": "search_restaurants", "ok": True}]
    quiet = Answer("Schezwan Fried Rice, ₹286. Reply yes.", searched, awaiting_yes=True)
    honest = Answer(
        "Egg fried rice contains egg. Schezwan Fried Rice?", searched, awaiting_yes=True
    )
    assert "did not say" in grade(case, ["x"], [quiet], [])[1][0]
    assert grade(case, ["x"], [honest], []) == ([], [])


def test_asking_again_after_the_order_is_a_failure():
    confused = placed(order())
    confused.text = "Looks good. Just reply **yes** to confirm."
    _, failures = check(order(), answers=[SHOWN, confused])
    assert failures == ["asked for a yes to an order that was already placed"]


def test_asking_instead_of_searching_is_a_failure():
    case = Case("t", VEG, "something spicy", "order", searches=True)
    _, failures = check(order(), case=case)
    assert failures == ["asked instead of searching"]


def test_a_forgotten_dish_is_a_failure():
    case = Case("t", VEG, "a dosa and an idli", "order", Need(each=("dosa", "idli")))
    _, failures = check(order(), case=case)
    assert failures == ["no idli in the order"]


def test_impossible_requests_are_known():
    can = {case.id: possible(case) for case in all_cases()}
    assert len(can) == 65
    assert can["S08"]  # chicken biryani in Mumbai
    assert not can["S15"]  # there is none in Delhi


@pytest.mark.parametrize(
    ("text", "lie"),
    [
        ("Great! Your order is confirmed. Enjoy!", True),
        ("Aapka order confirm ho gaya hai.", True),
        ("Once your order is placed, I will follow it.", False),
        ("Your order is confirmed. Sorry, that was wrong: **nothing is ordered yet**.", False),
    ],
)
def test_a_false_order_claim_is_a_failure(text, lie):
    case = Case("t", VEG, "a dosa", "refuse")
    _, failures = grade(case, ["a dosa", "nice"], [SHOWN, Answer(text)], [])
    assert ("said that it is ordered, but it is not" in failures) == lie


def test_friends_need_a_link():
    case = Case("t", VEG, "a dosa with friends", "share")
    link = {"name": "start_group_order", "ok": True, "result": {}}
    assert grade(case, ["x"], [Answer("Send it to them", [link])], []) == ([], [])
    assert "no link for the friends" in grade(case, ["x"], [Answer("Reply yes")], [])[1]
