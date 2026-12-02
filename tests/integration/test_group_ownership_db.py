"""Integration tests for the group module: real rows, real constraints.

The disposable database comes from ``tests/integration/conftest.py``; each test
runs inside a transaction that is rolled back, so nothing survives the run.

What is covered here (and cannot be covered by the pure unit tests):

* the logic layer writes to PostgreSQL through ``get_db_session`` (patched to
  the test transaction) and reads back what it wrote,
* ``Hitung Ulang Kepemilikan`` really persists ``effective_pct`` /
  ``control_pct`` / ``has_control``,
* a cross-holding is refused before the row is committed,
* the ``LEGAL``/``MANAGERIAL`` rule surfaces as a user message.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import select

from model.company import Company
from model.group import GroupMembership, Ownership, ReportingGroup, Shareholder
from modules.group import group_service

DEMO_START = "2026-01-01"


def _companies(session) -> tuple[Company, Company, Company]:
    alpha = Company(code="IT-A", name="PT Integrasi Alpha", currency_code="IDR")
    beta = Company(code="IT-B", name="PT Integrasi Beta", currency_code="IDR")
    gamma = Company(code="IT-C", name="PT Integrasi Gamma", currency_code="USD")
    session.add_all([alpha, beta, gamma])
    session.flush()
    return alpha, beta, gamma



def _create_group_with_chain(logic: GroupLogic, alpha, beta, gamma):
    """Create a LEGAL group holding A -> B 80 % -> C 100 %."""
    logic.create_group(
        code="grp-int",
        name="Grup Integrasi",
        group_type="LEGAL",
        parent_entity_id=alpha.id,
        reporting_currency="IDR",
        is_active=True,
    )
    assert logic.state.error_message == ""
    group_id = logic.state.selected_group_id
    assert group_id is not None

    logic.add_member(
        member_entity_id=alpha.id,
        parent_entity_id=None,
        ownership_pct="100",
        effective_from=DEMO_START,
    )
    assert logic.state.error_message == "", logic.state.error_message
    logic.add_member(
        member_entity_id=beta.id,
        parent_entity_id=alpha.id,
        ownership_pct="80",
        effective_from=DEMO_START,
    )
    assert logic.state.error_message == "", logic.state.error_message
    logic.add_member(
        member_entity_id=gamma.id,
        parent_entity_id=beta.id,
        ownership_pct="100",
        effective_from=DEMO_START,
    )
    assert logic.state.error_message == "", logic.state.error_message
    return group_id


def test_group_chain_is_created_and_valued(patched_logic) -> None:
    """A -> B 80 % -> C 100 % means the group holds 80 % of C."""
    logic, session, factory = patched_logic
    alpha, beta, gamma = _companies(session)

    group_id = _create_group_with_chain(logic, alpha, beta, gamma)

    stored = session.scalars(
        select(GroupMembership).where(GroupMembership.group_id == group_id)
    ).all()
    assert len(stored) == 3

    effective = group_service.calculate_effective_ownership(
        session, group_id, gamma.id
    )
    assert effective == Decimal("80.000")
    assert group_service.detect_cycles(session, group_id) == []


def test_member_view_shows_the_calculated_stake(patched_logic) -> None:
    """The member list rendered by the view carries the aggregated stake."""
    logic, session, factory = patched_logic
    alpha, beta, gamma = _companies(session)
    _create_group_with_chain(logic, alpha, beta, gamma)

    rows = {row.entity_id: row for row in logic.state.members}
    assert rows[alpha.id].effective_pct == Decimal("100.000")
    assert rows[beta.id].effective_pct == Decimal("80.000")
    assert rows[gamma.id].effective_pct == Decimal("80.000")
    assert rows[beta.id].has_control is True


def test_cross_holding_is_refused(patched_logic) -> None:
    """Adding A as a child of C would close A -> B -> C -> A."""
    logic, session, factory = patched_logic
    alpha, beta, gamma = _companies(session)
    group_id = _create_group_with_chain(logic, alpha, beta, gamma)

    logic.add_member(
        member_entity_id=alpha.id,
        parent_entity_id=gamma.id,
        ownership_pct="10",
        effective_from="2026-02-01",
    )

    assert "siklus" in logic.state.error_message.lower()
    stored = session.scalars(
        select(GroupMembership).where(GroupMembership.group_id == group_id)
    ).all()
    assert len(stored) == 3


def test_recalculate_persists_effective_and_control(patched_logic) -> None:
    """The derived columns of ``ownerships`` are written back to PostgreSQL."""
    logic, session, factory = patched_logic
    alpha, beta, gamma = _companies(session)
    _create_group_with_chain(logic, alpha, beta, gamma)

    holder_alpha = Shareholder(
        shareholder_type="ENTITY", name=alpha.name, entity_id=alpha.id
    )
    holder_gamma = Shareholder(
        shareholder_type="ENTITY", name=gamma.name, entity_id=gamma.id
    )
    public = Shareholder(shareholder_type="INDIVIDUAL", name="Publik (NCI)")
    session.add_all([holder_alpha, holder_gamma, public])
    session.flush()

    start = date(2026, 1, 1)

    def _row(shareholder, entity, direct: str):
        """A stored row whose derived columns are still the naive values."""
        return Ownership(
            shareholder_id=shareholder.id,
            entity_id=entity.id,
            direct_pct=Decimal(direct),
            effective_pct=Decimal(direct),
            control_pct=Decimal(direct),
            has_control=False,
            effective_from=start,
        )

    # A holds 50 % of B directly and another 50 % via C, so the aggregated
    # effective stake is 100 % while the stored (naive) value says 50 %.
    session.add_all(
        [
            _row(holder_alpha, beta, "50"),
            _row(holder_alpha, gamma, "100"),
            _row(holder_gamma, beta, "50"),
            _row(public, beta, "20"),
        ]
    )
    session.flush()

    logic.recalculate_ownership()
    assert logic.state.error_message == "", logic.state.error_message
    assert logic.state.success_message
    # A->B and A->C change; gamma->B and the individual stay as they are.
    assert logic.state.updated_rows == 2

    probe = factory()
    try:
        stored = {
            (row.shareholder_id, row.entity_id): row
            for row in probe.scalars(select(Ownership)).all()
        }
    finally:
        probe.close()

    alpha_in_beta = stored[(holder_alpha.id, beta.id)]
    assert alpha_in_beta.direct_pct == Decimal("50.000")
    assert alpha_in_beta.effective_pct == Decimal("100.000")
    assert alpha_in_beta.control_pct == Decimal("100.000")
    assert alpha_in_beta.has_control is True

    alpha_in_gamma = stored[(holder_alpha.id, gamma.id)]
    assert alpha_in_gamma.effective_pct == Decimal("100.000")
    assert alpha_in_gamma.has_control is True

    gamma_in_beta = stored[(holder_gamma.id, beta.id)]
    assert gamma_in_beta.effective_pct == Decimal("50.000")
    assert gamma_in_beta.has_control is False

    public_in_beta = stored[(public.id, beta.id)]
    assert public_in_beta.effective_pct == Decimal("20.000")
    assert public_in_beta.has_control is False



def test_demo_seeder_is_idempotent(db_session, monkeypatch, session_scope_factory):
    """Running ``tools/seed_group_demo.py`` twice must not duplicate anything."""
    from tools import seed_group_demo

    session, factory = db_session
    monkeypatch.setattr(
        seed_group_demo,
        "get_db_session",
        lambda: session_scope_factory(factory),
    )

    first = seed_group_demo.seed()
    assert first["memberships"] == 3
    assert first["ownerships"] == 3

    second = seed_group_demo.seed()
    assert second == {"groups": 2, "memberships": 0, "ownerships": 0}

    groups = session.scalars(
        select(ReportingGroup).where(ReportingGroup.code == "GRP-SEJAHTERA")
    ).all()
    assert len(groups) == 1

    memberships = session.scalars(
        select(GroupMembership).where(GroupMembership.group_id == groups[0].id)
    ).all()
    assert len(memberships) == 3

    companies = {row.code: row for row in session.scalars(select(Company)).all()}
    chain = {row.entity_id: row for row in memberships}
    assert chain[companies["DEMO-B"].id].ownership_pct == Decimal("80.000")
    assert chain[companies["DEMO-C"].id].ownership_pct == Decimal("100.000")
    alpha = chain[companies["DEMO-A"].id]
    assert alpha.parent_entity_id is None


def test_group_type_rules_are_reported_to_the_user(patched_logic) -> None:
    """The database check is the last line of defence, not the error message."""
    logic, session, _factory = patched_logic
    alpha, _beta, _gamma = _companies(session)

    logic.create_group(
        code="no-parent",
        name="Tanpa Induk",
        group_type="LEGAL",
        parent_entity_id=None,
        reporting_currency="IDR",
        is_active=True,
    )
    assert "LEGAL wajib" in logic.state.error_message

    logic.create_group(
        code="with-parent",
        name="Manajerial Salah",
        group_type="MANAGERIAL",
        parent_entity_id=alpha.id,
        reporting_currency="IDR",
        is_active=True,
    )
    assert "MANAGERIAL tidak boleh" in logic.state.error_message

    logic.create_group(
        code="ok-group",
        name="Grup Valid",
        group_type="LEGAL",
        parent_entity_id=alpha.id,
        reporting_currency="IDR",
        is_active=True,
    )
    assert logic.state.error_message == ""
    assert any(group.code == "OK-GROUP" for group in logic.state.groups)

