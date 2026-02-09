from pydantic import BaseModel, Field
from typing import List, Optional, Literal

Order = Literal["date", "relevance", "viewCount", "rating", "title"]
SafeSearch = Literal["none", "moderate", "strict"]
ScoringMode = Literal[
    "ratio_then_views_per_day",
    "views_per_day_then_ratio",
    "ratio_only",
    "views_only",
]

class Settings(BaseModel):
    days_back: int = Field(default=90, ge=1, le=365)
    max_results_per_query: int = Field(default=25, ge=1, le=50)
    order: Order = "date"
    relevance_language: str = Field(default="en", min_length=2, max_length=10)
    region_code: Optional[str] = Field(default=None, min_length=2, max_length=2)
    safe_search: SafeSearch = "none"

    min_minutes: int = Field(default=8, ge=1, le=300)
    max_minutes: Optional[int] = Field(default=None, ge=1, le=600)
    min_views: int = Field(default=0, ge=0, le=10_000_000_000)
    max_age_days: Optional[int] = Field(default=None, ge=1, le=365)

    require_english: bool = True
    english_max_non_ascii_ratio: float = Field(default=0.10, ge=0.0, le=1.0)

    title_exclude_words: List[str] = Field(default_factory=lambda: [
        "trailer", "clip", "scene", "shorts", "edit", "teaser", "reaction"
    ])
    title_must_contain: List[str] = Field(default_factory=list)
    title_must_not_contain: List[str] = Field(default_factory=list)

    min_subs: Optional[int] = Field(default=None, ge=0, le=1_000_000_000)
    max_subs: Optional[int] = Field(default=None, ge=0, le=1_000_000_000)

    enable_mid_range: bool = True
    mid_range_min_subs: int = Field(default=5_000, ge=0)
    mid_range_max_subs: int = Field(default=50_000, ge=0)
    subs_5k_50k_ratio_thr: float = Field(default=2.0, ge=0.0, le=100.0)

    enable_big_range: bool = True
    big_range_min_subs: int = Field(default=100_000, ge=0)
    subs_100k_plus_ratio_thr: float = Field(default=1.5, ge=0.0, le=100.0)

    near_miss_factor: float = Field(default=0.9, ge=0.0, le=1.0)

    max_final_results: int = Field(default=25, ge=1, le=200)
    scoring_mode: ScoringMode = "ratio_then_views_per_day"
