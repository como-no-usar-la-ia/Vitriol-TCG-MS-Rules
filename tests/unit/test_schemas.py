"""Tests para schemas Pydantic del Rule Engine Service."""

from datetime import date, datetime

import pytest
from pydantic import ValidationError

from rules_service.api.schemas import (
    BannedCard,
    BannedListResponse,
    CardLegality,
    CardLegalityResponse,
    FormatDetailResponse,
    FormatInfo,
    FormatListResponse,
    HealthResponse,
)


class TestFormatInfo:
    """Tests para FormatInfo schema."""

    def test_valid_format_info(self):
        info = FormatInfo(
            code="standard",
            name="Standard",
            min_cards=60,
            max_copies=4,
            is_singleton=False,
        )
        assert info.code == "standard"
        assert info.banned_count == 0
        assert info.max_cards is None
        assert info.description is None

    def test_full_format_info(self):
        info = FormatInfo(
            code="commander",
            name="Commander",
            description="Formato multiplayer",
            min_cards=100,
            max_cards=100,
            max_copies=1,
            is_singleton=True,
            banned_count=58,
        )
        assert info.is_singleton is True
        assert info.banned_count == 58
        assert info.max_cards == 100

    def test_missing_required_fields(self):
        with pytest.raises(ValidationError):
            FormatInfo(code="standard")


class TestFormatListResponse:
    """Tests para FormatListResponse schema."""

    def test_valid_response(self):
        resp = FormatListResponse(
            game="mtg",
            formats=[
                FormatInfo(
                    code="standard",
                    name="Standard",
                    min_cards=60,
                    max_copies=4,
                    is_singleton=False,
                )
            ],
        )
        assert resp.game == "mtg"
        assert len(resp.formats) == 1

    def test_empty_formats(self):
        resp = FormatListResponse(game="lairen", formats=[])
        assert len(resp.formats) == 0


class TestBannedCard:
    """Tests para BannedCard schema."""

    def test_valid_banned_card(self):
        card = BannedCard(
            canonical_name="The One Ring",
            ban_type="banned",
            announced_date=date(2024, 6, 24),
        )
        assert card.canonical_name == "The One Ring"
        assert card.reason is None
        assert card.effective_date is None

    def test_full_banned_card(self):
        card = BannedCard(
            canonical_name="Black Lotus",
            ban_type="restricted",
            reason="Power level",
            announced_date=date(1994, 1, 1),
            effective_date=date(1994, 2, 1),
        )
        assert card.ban_type == "restricted"
        assert card.reason == "Power level"

    def test_missing_announced_date(self):
        with pytest.raises(ValidationError):
            BannedCard(
                canonical_name="Test",
                ban_type="banned",
            )


class TestBannedListResponse:
    """Tests para BannedListResponse schema."""

    def test_valid_response(self):
        resp = BannedListResponse(
            game="mtg",
            format="standard",
            banned=[],
            total=0,
        )
        assert resp.total == 0


class TestCardLegality:
    """Tests para CardLegality schema."""

    def test_legal_card(self):
        leg = CardLegality(
            format_code="standard",
            format_name="Standard",
            status="legal",
        )
        assert leg.status == "legal"
        assert leg.ban_reason is None

    def test_banned_card(self):
        leg = CardLegality(
            format_code="modern",
            format_name="Modern",
            status="banned",
            ban_reason="Too powerful",
        )
        assert leg.status == "banned"
        assert leg.ban_reason == "Too powerful"


class TestCardLegalityResponse:
    """Tests para CardLegalityResponse schema."""

    def test_valid_response(self):
        resp = CardLegalityResponse(
            card_name="Lightning Bolt",
            game="mtg",
            legalities=[
                CardLegality(
                    format_code="standard",
                    format_name="Standard",
                    status="legal",
                ),
                CardLegality(
                    format_code="modern",
                    format_name="Modern",
                    status="legal",
                ),
            ],
        )
        assert resp.card_name == "Lightning Bolt"
        assert len(resp.legalities) == 2


class TestHealthResponse:
    """Tests para HealthResponse schema."""

    def test_defaults(self):
        resp = HealthResponse()
        assert resp.status == "healthy"
        assert resp.service == "rules-service"
        assert resp.version == "0.1.0"
        assert isinstance(resp.timestamp, datetime)

    def test_custom_values(self):
        ts = datetime(2026, 3, 1)
        resp = HealthResponse(status="degraded", timestamp=ts)
        assert resp.status == "degraded"
        assert resp.timestamp == ts


class TestFormatDetailResponse:
    """Tests para FormatDetailResponse schema."""

    def test_valid_detail(self):
        resp = FormatDetailResponse(
            code="standard",
            name="Standard",
            min_cards=60,
            max_copies=4,
            is_singleton=False,
            is_active=True,
        )
        assert resp.is_active is True
        assert resp.legal_sets is None
        assert resp.banned_date_cutoff is None

    def test_with_legal_sets(self):
        resp = FormatDetailResponse(
            code="standard",
            name="Standard",
            min_cards=60,
            max_copies=4,
            is_singleton=False,
            is_active=True,
            legal_sets=["ONE", "BRO", "DMU"],
            banned_date_cutoff=date(2024, 1, 1),
        )
        assert len(resp.legal_sets) == 3
        assert resp.banned_date_cutoff == date(2024, 1, 1)
