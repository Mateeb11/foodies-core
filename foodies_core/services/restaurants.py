from __future__ import annotations

from uuid import UUID

from ..geo import haversine_m, inside_geofence
from ..models import LocationResolution, NearbyRestaurant, Restaurant, RestaurantMatch
from ..repositories import RestaurantRepo
from ..text import normalize, similarity

MIN_MATCH_SCORE = 0.5


class RestaurantService:
    def __init__(self, repo: RestaurantRepo):
        self.repo = repo

    async def list(self) -> list[Restaurant]:
        return await self.repo.list_active()

    async def get(self, restaurant_id: UUID) -> Restaurant:
        return await self.repo.get(restaurant_id)

    async def find(self, query: str, limit: int = 3) -> list[RestaurantMatch]:
        """Fuzzy name match in English or Arabic. Empty query → every restaurant with score 1."""
        restaurants = await self.repo.list_active()
        if not normalize(query):
            return [RestaurantMatch(**r.model_dump(), score=1.0) for r in restaurants]
        matches = []
        for r in restaurants:
            fields = [r.name, r.name_ar, r.slug.replace("-", " "), r.cuisine]
            score = max(similarity(query, f) for f in fields)
            if score >= MIN_MATCH_SCORE:
                matches.append(RestaurantMatch(**r.model_dump(), score=round(score, 3)))
        matches.sort(key=lambda m: (-m.score, m.name))
        return matches[:limit]

    async def nearby(self, lat: float, lng: float, limit: int = 5) -> list[NearbyRestaurant]:
        out = []
        for r in await self.repo.list_active():
            d = haversine_m(lat, lng, r.lat, r.lng)
            out.append(NearbyRestaurant(**r.model_dump(), distance_m=round(d, 1),
                                        inside=inside_geofence(d, r.geofence_m)))
        out.sort(key=lambda n: n.distance_m)
        return out[:limit]

    async def resolve_location(self, lat: float, lng: float) -> LocationResolution:
        nearby = await self.nearby(lat, lng)
        inside = next((n for n in nearby if n.inside), None)
        return LocationResolution(
            inside=Restaurant(**inside.model_dump(include=set(Restaurant.model_fields))) if inside else None,
            nearby=nearby,
        )
