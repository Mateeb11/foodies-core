"""Pydantic models shared by repositories, services and consumers (the agent serialises these as JSON)."""

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

# --- Vocabularies (mirror the CHECK constraints in foodies-db) ---------------------------------------

CUISINES = ("indian", "burger", "italian", "saudi", "lebanese", "japanese", "healthy", "cafe")
CATEGORIES = ("starter", "main", "side", "drink", "dessert")
ALLERGENS = ("gluten", "dairy", "egg", "peanut", "tree_nut", "sesame", "soy", "fish", "shellfish", "mustard")
PREFERENCE_KINDS = ("allergy", "diet", "like", "dislike", "budget", "spice", "cuisine", "other")
DIETS = ("vegetarian", "vegan", "pescatarian")
PROVIDERS = ("openrouter", "gemini", "openai", "anthropic")

Cuisine = Literal["indian", "burger", "italian", "saudi", "lebanese", "japanese", "healthy", "cafe"]
Category = Literal["starter", "main", "side", "drink", "dessert"]
Allergen = Literal["gluten", "dairy", "egg", "peanut", "tree_nut", "sesame", "soy", "fish", "shellfish", "mustard"]
PreferenceKind = Literal["allergy", "diet", "like", "dislike", "budget", "spice", "cuisine", "other"]
PreferenceStatus = Literal["active", "superseded", "retracted"]
PreferenceSource = Literal["stated", "inferred"]
OrderLifecycle = Literal["draft", "confirmed", "cancelled"]
KitchenStatus = Literal["draft", "confirmed", "preparing", "served", "cancelled"]
Provider = Literal["openrouter", "gemini", "openai", "anthropic"]


# --- Restaurants and menus ---------------------------------------------------------------------------


class Restaurant(BaseModel):
    id: UUID
    slug: str
    name: str
    name_ar: str
    cuisine: Cuisine
    description: str
    district: str
    lat: float
    lng: float
    geofence_m: int
    is_active: bool


class RestaurantMatch(Restaurant):
    score: float  # 0..1


class NearbyRestaurant(Restaurant):
    distance_m: float
    inside: bool


class LocationResolution(BaseModel):
    inside: Restaurant | None
    nearby: list[NearbyRestaurant]


class MenuItem(BaseModel):
    id: UUID
    restaurant_id: UUID
    slug: str
    name: str
    name_ar: str
    description: str
    category: Category
    price: Decimal
    is_vegetarian: bool
    is_vegan: bool
    spice_level: int
    ingredients: list[str]
    allergens: list[Allergen]
    dish_family: str
    tags: list[str]
    is_available: bool


class MenuItemCard(BaseModel):
    id: UUID
    restaurant_id: UUID
    restaurant_name: str
    name: str
    name_ar: str
    description: str
    category: Category
    price: Decimal
    is_vegetarian: bool
    is_vegan: bool
    spice_level: int
    allergens: list[Allergen]
    is_available: bool


# --- Memory: preferences, affinities, ratings ---------------------------------------------------------


class Preference(BaseModel):
    id: UUID
    user_id: UUID
    kind: PreferenceKind
    subject: str
    value: str | None
    strength: int
    status: PreferenceStatus
    superseded_by: UUID | None
    source: PreferenceSource
    evidence: str | None
    conversation_id: UUID | None
    created_at: datetime
    updated_at: datetime


class PreferenceChange(BaseModel):
    """Result of remembering a preference. `previous` is the row it superseded (None if new or unchanged)."""

    preference: Preference
    previous: Preference | None = None

    @property
    def superseded(self) -> bool:
        return self.previous is not None


class Affinity(BaseModel):
    attribute_type: Literal["dish_family", "cuisine", "tag", "spice", "term"]
    attribute_value: str
    score: float
    signals: int
    last_signal_at: datetime


class RatedItem(BaseModel):
    rating_id: UUID
    stars: int
    comment: str | None
    rated_at: datetime
    order_item_id: UUID
    menu_item_id: UUID
    item_name: str
    restaurant_id: UUID
    restaurant_name: str
    cuisine: Cuisine
    dish_family: str
    tags: list[str]
    spice_level: int
    category: Category


class Constraints(BaseModel):
    """Hard limits derived from active preferences."""

    allergens: set[str] = Field(default_factory=set)
    diet: str | None = None
    max_spice: int | None = None
    budget: Decimal | None = None
    hard_dislikes: set[str] = Field(default_factory=set)  # dislikes with strength -2


# --- Orders and ratings -------------------------------------------------------------------------------


class Rating(BaseModel):
    id: UUID
    order_item_id: UUID
    menu_item_id: UUID
    stars: int
    comment: str | None
    created_at: datetime


class RatingIn(BaseModel):
    order_item_id: UUID
    stars: int = Field(ge=1, le=5)
    comment: str | None = None


class OrderLineIn(BaseModel):
    menu_item_id: UUID
    quantity: int = Field(1, ge=1, le=20)
    note: str | None = None


class OrderLine(BaseModel):
    id: UUID
    menu_item_id: UUID
    name: str
    unit_price: Decimal
    quantity: int
    note: str | None
    line_total: Decimal
    rating: Rating | None = None


class OrderRow(BaseModel):
    """An order as stored (lifecycle only). Services turn it into `Order` with the derived status."""

    id: UUID
    user_id: UUID
    restaurant_id: UUID
    restaurant_name: str
    conversation_id: UUID | None
    lifecycle: OrderLifecycle
    total: Decimal
    created_at: datetime
    confirmed_at: datetime | None
    items: list[OrderLine]


class Order(OrderRow):
    status: KitchenStatus  # derived at read time (status.py)
    seconds_since_confirmed: int | None


# --- Conversations ------------------------------------------------------------------------------------


class Conversation(BaseModel):
    id: UUID
    user_id: UUID
    title: str
    current_restaurant_id: UUID | None
    created_at: datetime
    updated_at: datetime


class ConversationOverview(Conversation):
    email: str
    display_name: str
    message_count: int
    helpful_count: int
    unhelpful_count: int


class ToolCallLog(BaseModel):
    name: str
    args: dict[str, Any] = Field(default_factory=dict)
    ok: bool
    summary: str


class Feedback(BaseModel):
    message_id: UUID
    helpful: bool
    comment: str | None
    created_at: datetime


class Message(BaseModel):
    id: UUID
    conversation_id: UUID
    role: Literal["user", "assistant"]
    content: str
    tool_calls: list[ToolCallLog] | None
    created_at: datetime
    feedback: Feedback | None = None


class FeedbackWithContext(Feedback):
    conversation_id: UUID
    message_excerpt: str
    user_email: str


class FeedbackStats(BaseModel):
    total: int
    helpful: int
    not_helpful: int
    helpful_pct: float | None
    recent: list[FeedbackWithContext]  # all, newest first


# --- Users and admin ----------------------------------------------------------------------------------


class Profile(BaseModel):
    id: UUID
    email: str
    display_name: str
    locale: Literal["en", "ar"]
    created_at: datetime


class UserOverview(BaseModel):
    id: UUID
    email: str
    display_name: str
    created_at: datetime
    active_preferences: int
    orders_count: int
    ratings_count: int
    conversations_count: int
    last_active_at: datetime | None


class UserSummary(BaseModel):
    user_id: UUID
    summary: str
    model: str
    generated_at: datetime


class AdminUserDetail(BaseModel):
    profile: Profile
    preferences: list[Preference]  # all statuses, newest first
    affinities: list[Affinity]
    orders: list[Order]
    summary: UserSummary | None


class UserRef(BaseModel):
    id: UUID
    display_name: str


class CountItem(BaseModel):
    """One bar in an overview list: how many users share it, and who (for links to their profiles)."""

    label: str
    count: int
    users: list[UserRef] = Field(default_factory=list)


class RankedItem(BaseModel):
    """A restaurant or dish ranked by orders (served lines), with its average rating."""

    id: UUID
    name: str
    subtitle: str | None = None  # restaurant name for a dish
    orders: int
    ratings: int
    avg_rating: float | None


class CuisineAffinity(BaseModel):
    cuisine: str
    users: int  # users with a positive affinity for it
    score: float  # summed positive affinity
    user_refs: list[UserRef] = Field(default_factory=list)


class RecentConversation(BaseModel):
    id: UUID
    user_id: UUID
    display_name: str
    email: str
    title: str
    language: Literal["en", "ar"]
    message_count: int
    updated_at: datetime


class AdminOverview(BaseModel):
    """Platform-wide numbers for the admin landing page (`AdminService.overview`). The viewing admin is
    excluded from user counts. Orders count served orders only; revenue and ratings come from them."""

    generated_at: datetime
    users_total: int
    users_active_7d: int
    users_active_30d: int
    conversations: int
    user_messages: int
    orders_served: int
    revenue: Decimal
    avg_order_value: Decimal | None
    ratings: int
    avg_rating: float | None
    feedback_total: int
    feedback_helpful_pct: float | None
    top_restaurants: list[RankedItem]
    top_dishes: list[RankedItem]
    top_cuisines: list[CuisineAffinity]
    allergies: list[CountItem]
    diets: list[CountItem]
    likes: list[CountItem]
    dislikes: list[CountItem]
    spice: list[CountItem]  # "No heat", "Mild", "Medium", "Hot" (active spice preference)
    budget: list[CountItem]  # buckets of the active budget preference (SAR per meal)
    preferences_total: int
    preferences_active: int
    preferences_superseded: int
    preferences_retracted: int
    preferences_per_user: float | None  # all rows / users with at least one preference
    languages: list[CountItem]  # conversations by language ("en", "ar"), from the opening message
    recent: list[RecentConversation]


class AgentSettings(BaseModel):
    provider: Provider
    model: str
    reasoning_effort: Literal["low", "medium", "high"] | None
    thinking_enabled: bool
    thinking_budget: int | None
    genui_enabled: bool
    persona_prompt: str
    updated_at: datetime


class AgentSettingsPatch(BaseModel):
    """Partial update; only fields that are set are written."""

    provider: Provider | None = None
    model: str | None = Field(None, min_length=1)
    reasoning_effort: Literal["low", "medium", "high"] | None = None
    thinking_enabled: bool | None = None
    thinking_budget: int | None = Field(None, ge=128, le=32768)
    genui_enabled: bool | None = None
    persona_prompt: str | None = Field(None, min_length=1)


class ProviderKeyStatus(BaseModel):
    provider: Provider
    has_key: bool
    updated_at: datetime | None


# --- Taste profile and recommendations ----------------------------------------------------------------


class TasteProfile(BaseModel):
    preferences: list[Preference]  # active only
    affinities: list[Affinity]  # top N by |score|
    recent_ratings: list[RatedItem]  # newest first
    constraints: Constraints


class Candidate(BaseModel):
    id: UUID
    name: str
    category: Category
    price: Decimal
    spice_level: int
    is_vegetarian: bool
    allergens: list[Allergen]
    score: float
    reason: str
    warnings: list[str]


class HiddenGroup(BaseModel):
    reason: str  # e.g. "contains peanut", "not vegetarian"
    count: int
    names: list[str]


class Recommendation(BaseModel):
    restaurant_id: UUID
    candidates: list[Candidate]
    hidden: list[HiddenGroup]
