"""Shapes of the data that goes in and out. Shared by the REST API and the MCP tools."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    EmailStr,
    Field,
    StringConstraints,
    WithJsonSchema,
    model_validator,
)

from app.config import settings
from app.domain.cities import parse_city
from app.domain.lifecycle import OrderStatus
from app.domain.rules import Diet, parse_allergens, parse_diet

# The schema lists the values in place. Agents often miss them behind a "$ref".
DietField = Annotated[
    Diet,
    BeforeValidator(parse_diet),
    WithJsonSchema({"type": "string", "enum": [diet.value for diet in Diet]}),
]
AllergensField = Annotated[list[str], AfterValidator(parse_allergens)]
CityField = Annotated[str, AfterValidator(parse_city)]
BudgetField = Annotated[int, Field(gt=0, le=100_000)]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


# ---------- accounts ----------


class _Location(BaseModel):
    """Exact coordinates are optional. Without them we use the city centre."""

    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)

    @model_validator(mode="after")
    def both_or_neither(self):
        if (self.lat is None) != (self.lng is None):
            raise ValueError("Send both lat and lng, or neither.")
        return self


class SignupIn(_Location):
    email: EmailStr
    password: Annotated[str, Field(min_length=8, max_length=128)]
    name: ShortText
    city: CityField
    address: ShortText
    diet: DietField = Diet.NONVEG
    allergens: AllergensField = []
    budget: BudgetField = settings.default_budget


class LoginIn(BaseModel):
    email: EmailStr
    password: Annotated[str, Field(max_length=128)]


class ProfileUpdate(_Location):
    """Only the fields that are sent are changed."""

    name: ShortText | None = None
    city: CityField | None = None
    address: ShortText | None = None
    diet: DietField | None = None
    allergens: AllergensField | None = None
    budget: BudgetField | None = None


class ProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    email: str
    name: str
    city: str
    address: str
    diet: Diet
    allergens: list[str]
    budget: int


class EvalProfile(BaseModel):
    """Body of POST /api/eval/token, as fixed by the brief."""

    diet: DietField
    allergens: AllergensField = []
    city: CityField
    budget: BudgetField = settings.default_budget


class TokenOut(BaseModel):
    token: str


# ---------- restaurants and dishes ----------


SortBy = Annotated[
    Literal["rating", "price", "price_high", "eta"],
    Field(description="price: cheapest first, price_high: most expensive first, eta: fastest"),
]


class SearchFilters(BaseModel):
    query: str | None = Field(
        default=None, max_length=100, description="Dish, cuisine or restaurant name"
    )
    cuisine: str | None = Field(default=None, max_length=50)
    diet: DietField | None = Field(
        default=None, description="Can only make the user's saved diet stricter"
    )
    avoid_allergens: AllergensField = Field(
        default=[], description="Extra allergens to avoid, added to the saved ones"
    )
    max_price: int | None = Field(default=None, gt=0, description="Highest price of one dish")
    min_rating: float | None = Field(default=None, ge=0, le=5, description="Restaurant rating")
    max_eta_minutes: int | None = Field(default=None, gt=0)
    min_spice: int | None = Field(default=None, ge=0, le=5, description="Spicy is 4 or more")
    max_spice: int | None = Field(default=None, ge=0, le=5, description="Mild is 2 or less")
    sort_by: SortBy = "rating"
    limit: int = Field(default=8, ge=1, le=20, description="Number of restaurants")


class DishOut(BaseModel):
    id: str
    name: str
    price: int
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    rating: float
    eta_minutes: int


class BlockedDish(BaseModel):
    id: str
    name: str
    reasons: list[str]


class RestaurantOut(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    summary: str
    rating: float
    price_band: int
    is_open: bool
    open_hours: str
    distance_km: float


class SearchHit(BaseModel):
    restaurant: RestaurantOut
    matching_dishes: int
    top_dishes: list[DishOut]


class SearchOut(BaseModel):
    results: list[SearchHit]
    restaurants_found: int
    exact_match: bool
    message: str
    blocked_examples: list[BlockedDish]


class MenuOut(BaseModel):
    restaurant: RestaurantOut
    can_order: bool
    message: str
    dishes: list[DishOut]
    blocked_dishes: list[BlockedDish]


# ---------- cart and orders ----------


class CartItemIn(BaseModel):
    dish_id: str = Field(max_length=20)
    quantity: int = 1
    replace_cart: bool = False


class QuantityIn(BaseModel):
    quantity: int


class LineItem(BaseModel):
    friend: int | None = Field(
        default=None,
        description="Group orders: number of the friend who chose this. It is safe for that "
        "friend, not checked for the user. Empty means it is for the user",
    )
    dish_id: str
    name: str
    quantity: int
    unit_price: int
    line_total: int


class CartOut(BaseModel):
    restaurant_id: str | None
    restaurant_name: str | None
    items: list[LineItem]
    total: int
    eta_minutes: int | None
    usual_budget: int  # a preference, never a limit
    above_usual_budget: bool
    friends_can_choose: bool  # a group order is open
    problems: list[str]


class PreviewIn(BaseModel):
    max_total: int | None = Field(
        default=None, gt=0, description="Limit the user gave for this order, such as 'under 300'"
    )


class PreviewOut(BaseModel):
    confirmation_id: str
    expires_at: datetime
    restaurant_name: str
    items: list[LineItem]
    total: int
    address: str
    eta_minutes: int
    usual_budget: int  # a preference, never a limit
    above_usual_budget: bool
    needs_second_yes: bool
    next_step: str


class PlaceIn(BaseModel):
    confirmation_id: str = Field(max_length=100)
    second_code: str | None = Field(default=None, max_length=100)


class StatusStep(BaseModel):
    status: OrderStatus
    at: datetime


class OrderOut(BaseModel):
    order_id: str
    status: OrderStatus
    restaurant_name: str
    items: list[LineItem]
    total: int
    address: str
    eta_minutes: int
    placed_at: datetime
    can_cancel: bool
    history: list[StatusStep]


class PlaceOut(BaseModel):
    placed: bool
    message: str
    order: OrderOut | None = None
    reason: str | None = None  # why a second yes is needed
    second_code: str | None = None


# ---------- group orders ----------


class FriendIn(BaseModel):
    """Diet has no default: a wrong guess could put meat on a vegetarian's plate."""

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]
    diet: DietField
    allergens: AllergensField = []


class FriendOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    number: int
    name: str


class YouOut(FriendOut):
    diet: Diet
    allergens: list[str]


class HostGroupOut(BaseModel):
    code: str
    order_id: str | None  # empty while friends can still choose
    friends: list[FriendOut]  # without their allergies, which are private


class GroupLine(LineItem):
    person: str
    yours: bool


class GroupOut(BaseModel):
    host_name: str
    restaurant_name: str
    order_status: OrderStatus | None  # empty while friends can still choose
    you: YouOut | None
    lines: list[GroupLine]


class GroupLinkOut(BaseModel):
    link: str
    message: str


# ---------- chat ----------


class ChatIn(BaseModel):
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class ChatTurn(BaseModel):
    """One message and its answer. The events look the same as in the live stream."""

    message: str
    events: list[dict]


class ChatOut(BaseModel):
    turns: list[ChatTurn]
    awaiting_yes: bool
