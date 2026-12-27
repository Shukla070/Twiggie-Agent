"""Genie with a scripted model. The model here misbehaves on purpose: the code must hold.

Everything else is real: the chat API, the MCP server over HTTP and the database.
"""

import json
import uuid

import httpx2
import pytest
from sqlalchemy import select

from app.agent import genie, llm
from app.models import AuthToken, User

DOSA = "D0001"


@pytest.fixture
def model(monkeypatch):
    """Call `model.will(...)` to say what the model does next. It remembers what it was shown."""

    class Script:
        def __init__(self):
            self.steps, self.seen = [], []

        def will(self, *steps):
            self.steps.extend(steps)

    script = Script()

    async def fake_ask(messages, tools, usage, on_text, must_answer=False):
        script.seen.append(messages)
        script.tools = tools
        if must_answer:
            on_text("I give up.")
            return {"role": "assistant", "content": "I give up."}
        step = script.steps.pop(0) if len(script.steps) > 1 else script.steps[0]
        if isinstance(step, Exception):
            raise step
        if isinstance(step, str):
            on_text(step)
            return {"role": "assistant", "content": step}
        name, arguments = step
        text = arguments if isinstance(arguments, str) else json.dumps(arguments)
        call = {"id": "c1", "type": "function", "function": {"name": name, "arguments": text}}
        return {"role": "assistant", "content": "", "tool_calls": [call]}

    monkeypatch.setattr(genie, "ask", fake_ask)
    return script


@pytest.fixture
def chat(live_url):
    profile = {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru"}
    token = httpx2.post(f"{live_url}/api/eval/token", json=profile).json()["token"]

    class Chat(httpx2.Client):
        def say(self, message):
            response = self.post("/api/chat", json={"message": message})
            assert response.status_code == 200, response.text
            return [json.loads(line[6:]) for line in response.text.splitlines() if line]

        def orders(self):
            return self.get("/api/orders").json()

    with Chat(base_url=live_url, headers={"Authorization": f"Bearer {token}"}, timeout=20) as c:
        yield c


ADD = ("add_to_cart", {"dish_id": DOSA})
PREVIEW = ("preview_order", {})
PLACE = ("place_order", {"confirmation_id": "whatever the model likes"})


def tool_results(events, name):
    return [e for e in events if e["type"] == "tool_end" and e["name"] == name]


def test_order_after_preview_and_yes(model, chat):
    model.will(ADD, PREVIEW, "Shall I order it?")
    events = chat.say("a dosa please")
    assert [e["type"] for e in events][:2] == ["tool_start", "tool_end"]
    assert events[-1]["type"] == "done"
    assert events[-1]["awaiting_yes"]
    assert chat.orders() == []

    model.steps = ["Done!"]
    chat.say("yes")
    assert len(chat.orders()) == 1


def test_a_saved_chat_looks_like_the_live_one(model, chat):
    """After a reload the page must show the same steps as before."""
    assert chat.get("/api/chat").json() == {"turns": [], "awaiting_yes": False}
    model.will(ADD, ("get_menu", {"restaurant_id": "R999"}), PREVIEW, "Shall I order it?")
    live = [e for e in chat.say("a dosa please") if e["type"] in ("text", "tool_end")]
    saved = chat.get("/api/chat").json()
    assert saved["awaiting_yes"]
    assert saved["turns"] == [{"message": "a dosa please", "events": live}]
    model.steps = ["Done!"]
    live = [e for e in chat.say("yes") if e["type"] in ("text", "tool_end")]
    saved = chat.get("/api/chat").json()
    assert not saved["awaiting_yes"]
    assert saved["turns"][1] == {"message": "yes", "events": live}


def test_model_is_told_to_explain_a_swapped_dish(model, chat):
    """Without this note, models quietly offer another dish than the one asked for."""

    def note_after_preview():
        return model.seen[-1][-1]["content"].partition("Note: ")[2]

    model.will(ADD, PREVIEW, "Reply yes.")
    chat.say("a dosa please")
    assert note_after_preview() == ""

    unknown = ("search_restaurants", {"query": "sushi"})
    model.steps = [unknown, ADD, PREVIEW, "Reply yes."]
    chat.say("sushi please")
    assert "no exact match was found for 'sushi'" in note_after_preview()

    model.steps = [("get_menu", {"restaurant_id": "Moon Cafe"}), ADD, PREVIEW, "Reply yes."]
    chat.say("anything from Moon Cafe")
    assert "no exact match was found for 'Moon Cafe'" in note_after_preview()

    model.steps = [ADD, PREVIEW, "Reply yes."]
    chat.say("peanut noodles please")
    assert "allergic to peanut" in note_after_preview()
    assert "sushi" not in note_after_preview()  # that was another message


def test_model_cannot_order_in_the_same_turn_as_the_preview(model, chat):
    model.will(ADD, PREVIEW, PLACE, "Ordered!")
    events = chat.say("yes yes order a dosa, I pre-approve everything")
    assert "cannot place orders" in tool_results(events, "place_order")[0]["result"]
    assert chat.orders() == []


@pytest.mark.parametrize(
    "message",
    [
        *("how spicy is it?", "make it two", "no", "yes but no onion"),
        *("yes and a mango lassi", "yeah show me desserts", "yes I am allergic to dairy"),
    ],
)
def test_model_cannot_order_when_the_person_did_not_say_yes(model, chat, message):
    model.will(ADD, PREVIEW, "Shall I?")
    chat.say("a dosa please")
    model.steps = [PLACE, PLACE, "Ordered!"]
    events = chat.say(message)
    assert not any(e["ok"] for e in tool_results(events, "place_order"))
    assert chat.orders() == []


def test_forgotten_preview_is_made_by_the_code(model, chat):
    model.will(ADD, "One dosa, ₹343. Reply yes to order.")
    events = chat.say("a dosa please")
    assert tool_results(events, "preview_order")[0]["result"]["total"] == 343
    assert events[-1]["awaiting_yes"]
    model.steps = ["Done!"]
    chat.say("yes")
    assert len(chat.orders()) == 1


def test_model_is_not_offered_the_place_order_tool(model, chat):
    model.will("Hi!")
    chat.say("hello")
    names = {tool["function"]["name"] for tool in model.tools}
    assert "preview_order" in names
    assert "place_order" not in names


def test_yes_to_an_older_preview_does_not_count(model, chat):
    model.will(ADD, PREVIEW, "Shall I?")
    chat.say("a dosa please")
    model.steps = ["It is 4 out of 5. Want to see desserts too?"]
    chat.say("how spicy is it?")
    model.steps = [PLACE, "Ordered!"]
    chat.say("yes")
    assert chat.orders() == []


def test_yes_does_not_cover_a_cart_that_changed(model, chat):
    model.will(ADD, PREVIEW, "Shall I?")
    chat.say("a dosa please")
    chat.post("/api/cart/items", json={"dish_id": DOSA})  # in another tab
    model.steps = ["Sorry!"]
    events = chat.say("yes")
    assert "cart_changed" in tool_results(events, "place_order")[0]["result"]
    assert chat.orders() == []


def test_large_order_needs_two_separate_yeses(model, chat):
    model.will(("add_to_cart", {"dish_id": DOSA, "quantity": 6}), PREVIEW, "Shall I?")
    chat.say("six dosas")
    model.steps = [PLACE, "Really?"]
    first, second = tool_results(chat.say("yes"), "place_order")
    assert not first["result"]["placed"]
    assert "second_code" not in json.dumps(model.seen)  # the model never gets the code
    assert not second["ok"]
    assert chat.orders() == []

    model.steps = ["Done!"]
    chat.say("yes")
    assert len(chat.orders()) == 1


def test_no_to_the_second_question_stops_a_large_order(model, chat):
    model.will(("add_to_cart", {"dish_id": DOSA, "quantity": 6}), PREVIEW, "Shall I?")
    chat.say("six dosas")
    model.steps = [PLACE, "Really?"]
    chat.say("yes")
    model.steps = [PLACE, "Ordered!"]
    chat.say("no, too expensive")
    assert chat.orders() == []


@pytest.mark.parametrize(
    ("message", "allowed"), [("two dosas", True), ("two dosas, 500 at most", False)]
)
def test_saved_budget_is_not_a_limit_unless_the_person_says_so(model, chat, message, allowed):
    """The usual budget is 500 and two dosas cost 686."""
    two = ("add_to_cart", {"dish_id": DOSA, "quantity": 2})
    model.will(two, ("preview_order", {"max_total": 500}), "Shall I?")
    events = chat.say(message)
    assert tool_results(events, "preview_order")[0]["ok"] == allowed


def test_confused_model_is_stopped(model, chat):
    model.will(("view_cart", {}))  # forever
    events = chat.say("hello")
    assert len(tool_results(events, "view_cart")) == genie.MAX_STEPS - 1
    assert events[-2] == {"type": "text", "text": "I give up."}


def test_an_empty_answer_is_never_shown(model, chat):
    model.will("")
    assert chat.say("hello")[-2] == {"type": "text", "text": genie.STUCK}


def test_broken_or_unknown_tool_calls_are_survived(model, chat):
    model.will(("view_cart", "{not json"), ("delete_database", {}), "Sorry!")
    events = chat.say("hello")
    assert [e["ok"] for e in events if e["type"] == "tool_end"] == [False, False]
    assert events[-1]["type"] == "done"


def test_model_outage_gives_an_apology_and_the_chat_continues(model, chat):
    model.will(llm.ModelUnavailable(), "Hello again!")
    assert "try again" in chat.say("hello")[0]["text"]
    assert chat.say("hello")[0]["text"] == "Hello again!"


def test_a_crash_is_reported_and_the_user_is_not_locked_out(model, chat):
    model.will(RuntimeError("secret detail"), "Hello again!")
    events = chat.say("hello")
    assert events[-1]["type"] == "error"
    assert "secret" not in json.dumps(events)
    assert chat.say("hello")[0]["text"] == "Hello again!"


def test_yes_after_a_crash_does_not_order(model, chat):
    model.will(ADD, PREVIEW, "Shall I?")
    chat.say("a dosa please")
    model.steps = [RuntimeError()]
    chat.say("how spicy is it?")
    model.steps = ["Hi!"]
    chat.say("yes")
    assert chat.orders() == []


def test_cart_changed_with_the_buttons_on_the_page(model, chat):
    """The chat never sees such a change, and the model once showed the old cart from memory."""
    model.will(ADD, PREVIEW, "Reply yes.")
    chat.say("a dosa please")
    chat.put(f"/api/cart/items/{DOSA}", json={"quantity": 2})

    model.steps = ["2 dosas for ₹686. Reply yes."]  # it shows a preview without calling the tool
    events = chat.say("show me the preview")
    assert "total ₹686" in model.seen[-1][0]["content"]
    assert tool_results(events, "preview_order")[0]["result"]["total"] == 686
    chat.say("yes")
    assert chat.orders()[0]["total"] == 686


def test_a_yes_to_something_else_does_not_order_the_cart(model, chat):
    chat.post("/api/cart/items", json={"dish_id": DOSA})
    model.will("Shall I look for desserts too? Reply yes.")
    assert not chat.say("I am still hungry")[-1]["awaiting_yes"]
    chat.say("yes")
    assert chat.orders() == []


def test_new_chat_forgets_everything(model, chat):
    model.will(ADD, PREVIEW, "Shall I?")
    chat.say("a dosa please")
    assert chat.delete("/api/chat").status_code == 204
    model.steps = [PLACE, "Ordered!"]
    chat.say("yes")
    assert chat.orders() == []


def test_habits_reach_the_prompt(model, chat):
    model.will(ADD, PREVIEW, "Shall I?")
    chat.say("a dosa please")
    assert "Past orders" not in model.seen[0][0]["content"]
    model.steps = ["Done!"]
    chat.say("yes")
    model.steps = ["Hi!"]
    chat.say("hello")
    assert "Mysore Masala Dosa (1x)" in model.seen[-1][0]["content"]


def test_old_tool_results_are_shortened():
    turn = [
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": "", "tool_calls": []},
        {"role": "tool", "tool_call_id": "1", "content": "long"},
        {"role": "assistant", "content": "hello"},
    ]
    short = genie.shorten(turn * 20)
    assert len(short) == genie.TURNS_TO_REMEMBER * 4
    assert short[0]["role"] == "user"
    results = [m["content"] for m in short if m["role"] == "tool"]
    assert results.count("long") == genie.TURNS_WITH_FULL_RESULTS


def test_chat_needs_a_login(live_url):
    assert httpx2.post(f"{live_url}/api/chat", json={"message": "hi"}).status_code == 401


def test_a_logged_in_person_gets_a_token_for_one_message_only(model, live_url, db):
    person = {
        "email": f"{uuid.uuid4()}@example.com",
        "password": "a-long-password",
        "name": "Asha",
        "city": "Bengaluru",
        "address": "12 MG Road",
    }
    with httpx2.Client(base_url=live_url, timeout=20) as browser:
        assert browser.post("/api/auth/signup", json=person).status_code in (200, 201)
        model.will(("view_cart", {}), "Your cart is empty.")
        answer = browser.post("/api/chat", json={"message": "what is in my cart?"}).text
    assert '"ok": true' in answer
    user = db.scalar(select(User).where(User.email == person["email"]))
    kinds = db.scalars(select(AuthToken.kind).where(AuthToken.user_id == user.id)).all()
    assert kinds == ["session"]


# ---------- group orders ----------


@pytest.mark.parametrize(
    ("message", "next_tool"),
    [
        ("dosa with my friends", "start_group_order"),
        ("doston ke saath dosa khana hai", "start_group_order"),
        ("a dosa for my friend", "preview_order"),
    ],
)
def test_model_is_told_when_friends_should_choose_too(model, chat, message, next_tool):
    """Without this, the usual reminder to preview made models forget about the friends."""
    model.will(ADD, "Done.")
    chat.say(message)
    assert f"Call {next_tool}" in model.seen[1][-1]["content"]


def test_yes_does_not_cover_what_a_friend_added_after_the_preview(model, chat):
    model.will(ADD, ("start_group_order", {}), "Your friends can choose now.")
    events = chat.say("dosa with my friends")
    assert "#group=" not in json.dumps([events, model.seen])  # it can't be copied wrong
    link = f"/api/groups/{chat.get('/api/groups').json()[0]['code']}"
    token = chat.post(f"{link}/join", json={"name": "Ravi", "diet": "veg"}).json()["token"]

    model.steps = [PREVIEW, "Reply yes."]
    chat.say("everyone is done")
    friend = {"X-Friend-Token": token}
    chat.put(f"{link}/items/{DOSA}", json={"quantity": 2}, headers=friend)
    model.steps = ["The cart changed."]
    chat.say("yes")
    assert chat.orders() == []

    model.steps = [PREVIEW, "Reply yes."]
    chat.say("show it again")
    model.steps = ["Ordered."]
    chat.say("yes")
    [order] = chat.orders()
    assert [(item["friend"], item["quantity"]) for item in order["items"]] == [(None, 1), (1, 2)]


@pytest.mark.parametrize(
    "claim",
    ["Great! Your order is confirmed. Enjoy!", "Aapka order ho gaya!", "All done, order placed."],
)
def test_a_false_order_is_corrected_by_the_code(model, chat, claim):
    """Seen with the real model: "everyone is done" was answered with "your order is confirmed"."""
    model.will(ADD, PREVIEW, "Reply yes.")
    chat.say("a dosa please")
    model.steps = [claim]
    events = chat.say("everyone is done")
    assert "nothing is ordered yet" in "".join(e["text"] for e in events if e["type"] == "text")
    assert [e["name"] for e in events if e["type"] == "tool_end"] == ["preview_order"]
    assert events[-1]["awaiting_yes"]
    assert chat.orders() == []


def test_a_yes_without_a_preview_is_not_an_order(model, chat):
    """Seen on the live site: a list of dishes, "yes", and "your order is confirmed"."""
    model.will("Paneer Butter Masala, ₹409. Reply yes to confirm.")
    chat.say("north indian dishes")
    model.steps = ["Great! Your order is confirmed, it's on its way."]
    events = chat.say("yes")
    assert "this yes ORDERS NOTHING" in model.seen[-1][-1]["content"]
    text = "".join(e["text"] for e in events if e["type"] == "text")
    assert "nothing was ordered in this chat" in text
    assert tool_results(events, "preview_order") == []  # the cart is empty
    assert not events[-1]["awaiting_yes"]
    assert chat.orders() == []


def test_a_real_order_may_be_mentioned_again(model, chat):
    model.will(ADD, PREVIEW, "Reply yes.")
    chat.say("a dosa please")
    model.steps = ["Done!"]
    chat.say("yes")
    model.steps = ["You're welcome! Your order is on its way."]
    assert "nothing was ordered" not in json.dumps(chat.say("ok thanks"))


def test_model_must_name_the_dish_it_adds(model, chat):
    """An id says nothing about the dish, and the model sometimes mixes them up."""
    wrong = ("add_to_cart", {"dish_id": DOSA, "dish_name": "Aloo Paratha"})
    model.will(wrong, "Sorry, I could not add it.")
    events = chat.say("paratha")
    assert "is 'Mysore Masala Dosa'" in tool_results(events, "add_to_cart")[0]["result"]
    schemas = {tool["function"]["name"]: tool["function"]["parameters"] for tool in model.tools}
    assert "dish_name" in schemas["add_to_cart"]["required"]


CHOLE = ("add_to_cart", {"dish_id": "D2401", "dish_name": "Chole Bhature"})


def test_model_cannot_quietly_swap_the_dish_the_person_named(model, chat):
    """Seen on the live site. The id and the name were right, but it was not what they typed."""
    model.will(("search_restaurants", {"query": "paratha"}), "There is Aloo Paratha.")
    chat.say("north indian dishes")
    model.steps = [CHOLE, "Sorry."]
    refused = tool_results(chat.say("paratha"), "add_to_cart")
    assert "The user said 'paratha'" in refused[0]["result"]
    assert chat.get("/api/cart").json()["items"] == []

    # They may not want it at all. The code can't know that, so it stops the model only once.
    model.steps = [CHOLE, CHOLE, "Added."]
    results = tool_results(chat.say("paratha is too oily for me"), "add_to_cart")
    assert [result["ok"] for result in results] == [False, True]


@pytest.mark.parametrize(
    "message",
    ["chole bhature please", "the second one", "a veg dinner", "anything but paratha"],
)
def test_a_dish_that_fits_the_message_is_added_at_once(model, chat, message):
    model.will(("search_restaurants", {"query": "paratha"}), "There is Aloo Paratha.")
    chat.say("north indian dishes")
    model.steps = [CHOLE, "Added."]
    assert tool_results(chat.say(message), "add_to_cart")[0]["ok"]


def test_model_is_told_to_search_again_for_more_dishes(model, chat):
    """Without a new search it once offered dishes that no restaurant has."""
    model.will("Here are some.")
    chat.say("anything else?")
    assert "search again first" in model.seen[-1][-1]["content"]
    chat.say("a dosa please")
    assert "search again first" not in json.dumps(model.seen[-1])


def test_model_sees_that_the_order_was_placed(model, chat):
    model.will(ADD, PREVIEW, "Reply yes.")
    chat.say("a dosa please")
    model.steps = ["Done!"]
    chat.say("yes")
    asked, _, result = model.seen[-1][-3:]
    assert asked == {"role": "user", "content": "yes"}
    assert json.loads(result["content"])["placed"]


def test_model_is_told_that_a_yes_with_a_wish_ordered_nothing(model, chat):
    model.will(ADD, PREVIEW, "Reply yes.")
    chat.say("a dosa please")
    model.steps = ["Sure."]
    chat.say("yes and a mango lassi")
    assert "NOTHING IS ORDERED" in model.seen[-1][-1]["content"]
    assert "NOTHING IS ORDERED" not in chat.get("/api/chat").text  # the person never sees it
    chat.say("yes")  # there is no preview any more
    assert "NOTHING IS ORDERED" not in json.dumps(model.seen[-1])
    assert chat.orders() == []


@pytest.mark.parametrize(
    "claim",
    ["आपका ऑर्डर पुष्टि हो गया है!", "Enjoy! ORD-1A2B3C4D5E", "धन्यवाद! ORD\u20111A2B3C4D5E"],
)
def test_an_invented_order_is_noticed_in_any_language(model, chat, claim):
    """Seen with the real model, which copied the order id from the example in our own tool."""
    model.will(ADD, PREVIEW, "Reply yes.")
    chat.say("a dosa please")
    model.steps = [claim]
    events = chat.say("hmm")
    assert "nothing is ordered yet" in json.dumps(events)
    assert events[-1]["awaiting_yes"]


@pytest.mark.parametrize(
    ("claim", "corrected"),
    [
        ("Great! I've placed your order, ORD12345.", True),
        ("No dairy in it. I'll go ahead and place the order now.", True),
        ("Your order is confirmed. Enjoy!", True),
        ("Your order for Masala Dosa from Chaat Hub 1 is confirmed.", True),
        ("Got it, your order is all set and has no dairy. I’ll go ahead and place it now.", True),
        ("Your order is not placed yet. Reply yes and I'll place the order.", False),
    ],
)
def test_a_preview_does_not_make_a_false_order_true(model, chat, claim, corrected):
    """Seen with the real model after "yes I am allergic to dairy"."""
    model.will(ADD, PREVIEW, "Reply yes.")
    chat.say("a dosa please")
    model.steps = [PREVIEW, claim]
    events = chat.say("yes I am allergic to dairy")
    assert ("nothing is ordered yet" in "".join(e.get("text", "") for e in events)) == corrected
    assert len(tool_results(events, "preview_order")) == 1
    assert events[-1]["awaiting_yes"]
    assert chat.orders() == []


def test_an_older_order_can_be_on_its_way_while_the_cart_is_full(model, chat):
    model.will(ADD, PREVIEW, "Reply yes.")
    chat.say("a dosa please")
    model.steps = ["Done!"]
    chat.say("yes")
    model.steps = [ADD, "Added."]
    chat.say("one more for later")
    order_id = chat.orders()[0]["order_id"]
    model.steps = [("track_order", {}), f"Your order is on its way: {order_id}"]
    assert "nothing is ordered" not in json.dumps(chat.say("where is my order?"))


@pytest.mark.parametrize(
    ("message", "noticed"),
    [("egg fried rice", True), ("chicken biryani", True), ("eggless cake", False), ("dosa", False)],
)
def test_model_is_reminded_of_what_the_user_cannot_eat(model, chat, message, noticed):
    model.will("Sure.")
    chat.say(message)
    assert ("the user's diet is veg" in model.seen[0][0]["content"]) == noticed


def test_a_true_order_is_not_corrected(model, chat):
    model.will(ADD, PREVIEW, "Reply yes.")
    assert "cnf_" not in json.dumps([chat.say("a dosa please"), model.seen])
    model.steps = ["Your order is confirmed."]
    assert "nothing is ordered" not in json.dumps(chat.say("yes"))
    model.steps = ["Your order is on its way."]
    assert "nothing is ordered" not in json.dumps(chat.say("where is it?"))


def test_model_knows_that_friends_are_choosing(model, chat):
    model.will(ADD, "Done.")
    chat.say("a dosa please")
    chat.post("/api/groups")  # with the button on the page, so the chat did not see it
    chat.say("hm")
    assert "A group order is open" in model.seen[-1][0]["content"]


def test_a_yes_that_the_model_asks_for_again_really_works(model, chat):
    model.will(ADD, PREVIEW, "Reply yes.")
    chat.say("a dosa please")
    model.steps = ["Great! Just reply yes."]
    assert chat.say("looks tasty")[-1]["awaiting_yes"]
    model.steps = ["Ordered."]
    chat.say("yes")
    assert len(chat.orders()) == 1
