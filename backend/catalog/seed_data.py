"""Department taxonomy seed data.

Ported from the previous FastAPI build's `app/db/seeds/run.py`. Platform-side
departments, layered over the institute's flat WooCommerce categories to give
reporting a usable grouping.
"""

from __future__ import annotations

from catalog.models import Department

DEPARTMENTS: list[dict[str, str | int]] = [
    {"slug": "it", "name_fa": "کامپیوتر و فناوری اطلاعات", "name_en": "IT", "display_order": 1},
    {"slug": "accounting", "name_fa": "حسابداری و مالی", "name_en": "Accounting", "display_order": 2},
    {"slug": "design", "name_fa": "گرافیک و طراحی", "name_en": "Design", "display_order": 3},
    {"slug": "languages", "name_fa": "زبان‌های خارجی", "name_en": "Languages", "display_order": 4},
    {"slug": "media", "name_fa": "عکاسی و سینما", "name_en": "Media", "display_order": 5},
    {"slug": "business", "name_fa": "مدیریت و کسب‌وکار", "name_en": "Business", "display_order": 6},
    {"slug": "arts", "name_fa": "هنر و صنایع دستی", "name_en": "Arts", "display_order": 7},
    {"slug": "soft-skills", "name_fa": "مهارت‌های فردی", "name_en": "Soft Skills", "display_order": 8},
]


def seed_departments() -> int:
    """Insert missing departments, leaving existing rows untouched."""
    created = 0
    for entry in DEPARTMENTS:
        _, was_created = Department.objects.get_or_create(slug=entry["slug"], defaults=entry)
        if was_created:
            created += 1
    return created
