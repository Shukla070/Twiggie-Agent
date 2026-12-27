"""The model client: joining streamed pieces, and moving to the second provider."""

from datetime import datetime
from types import SimpleNamespace as Obj

import pytest
from openai import OpenAIError

from app.agent import llm
from app.agent.prompt import system_prompt

pytestmark = pytest.mark.anyio


EMPTY_CART = Obj(items=[], friends_can_choose=False)


def piece(content=None, calls=None, usage=None):
    return Obj(usage=usage, choices=[Obj(delta=Obj(content=content, tool_calls=calls))])


def call(index, id=None, name=None, arguments=None):
    return Obj(index=index, id=id, function=Obj(name=name, arguments=arguments))


def provider(name, *pieces, fails_at=None, price=1):
    async def create(**_):
        async def stream():
            for number, item in enumerate(pieces):
                if number == fails_at:
                    raise OpenAIError("down")
                yield item
            if fails_at == len(pieces):
                raise OpenAIError("down")

        return stream()

    client = Obj(chat=Obj(completions=Obj(create=create)))
    return llm.Provider(name, "model", client, input_price=price, output_price=price * 2)


async def ask(monkeypatch, *providers):
    monkeypatch.setattr(llm, "providers", lambda: list(providers))
    usage, text = llm.Usage(), []
    return await llm.ask([], [], usage, text.append), usage, text


async def test_tool_calls_that_arrive_in_pieces_are_joined(monkeypatch):
    pieces = [
        piece(calls=[call(0, "a", "view_cart", "{}")]),
        piece(calls=[call(1, "b", "get_menu", '{"restaurant')]),
        piece(calls=[call(1, arguments='_id": "R001"}')]),
        Obj(usage=Obj(prompt_tokens=1_000_000, completion_tokens=500_000), choices=[]),
    ]
    message, usage, _ = await ask(monkeypatch, provider("one", *pieces))
    first, second = message["tool_calls"]
    assert first["function"]["name"] == "view_cart"
    assert llm.arguments_of(second) == {"restaurant_id": "R001"}
    assert usage.cost_usd == 2


async def test_second_provider_answers_if_the_first_is_down(monkeypatch):
    down, up = provider("one", fails_at=0), provider("two", piece("Hello"))
    message, usage, text = await ask(monkeypatch, down, up)
    assert (message["content"], text, usage.providers) == ("Hello", ["Hello"], {"two"})


async def test_a_half_written_answer_is_not_started_again(monkeypatch):
    half, up = provider("one", piece("Hel"), fails_at=1), provider("two", piece("Hello"))
    with pytest.raises(llm.ModelUnavailable):
        await ask(monkeypatch, half, up)


async def test_no_provider(monkeypatch):
    with pytest.raises(llm.ModelUnavailable):
        await ask(monkeypatch)


@pytest.mark.parametrize(("message", "warned"), [("Egg fried rice", True), ("a dosa", False)])
async def test_prompt_points_out_an_allergen_in_the_message(message, warned):
    user = Obj(diet="nonveg", allergens=["egg"], budget=500, city="Pune")
    prompt = system_prompt(user, message, datetime(2026, 12, 23, 20), EMPTY_CART, None)
    assert ("allergic to egg, which their message mentions" in prompt) == warned


@pytest.mark.parametrize(
    ("message", "language"),
    [
        ("mujhe do masala dosa chahiye", "Hinglish"),
        ("Kuch teekha khilao, 250 ke andar", "Hinglish"),
        ("मुझे कुछ तीखा खाना है", "Devanagari"),
        ("do you have aloo paratha or gulab jamun?", "English"),  # Hindi dishes, English words
        ("yes", "English"),
    ],
)
def test_prompt_names_the_language_of_the_answer(message, language):
    user = Obj(diet="veg", allergens=[], budget=500, city="Pune")
    last_line = system_prompt(
        user, message, datetime(2026, 12, 23, 20), EMPTY_CART, None
    ).splitlines()[-1]
    assert language in last_line
