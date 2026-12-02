"""Ownership-engine tests: recursive, multi-path, control, and cycle handling.

Pure unit tests — no database connection. The engine is fed
:class:`~modules.group.group_service.OwnershipGraph` instances built from
``OwnershipEdge`` snapshots, and the two ORM-to-edge adapters are exercised with
transient (never persisted) model objects.

Scenarios come straight from ``24-ownership-consolidation.md``:

* ``A -> B 60 %`` and ``B -> C 100 %`` means ``C`` is 60 % effectively held.
* ``A -> C 30 %`` plus ``A -> B -> C 40 % x 100 %`` means 70 %.
* ``A -> B -> A`` is a cross-holding and must raise, never loop.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import UUID

import pytest

from model.group import GroupMembership, Ownership
from modules.group import group_service
from modules.group.group_service import (
    CONTROL_THRESHOLD,
    HUNDRED,
    ZERO,
    OwnershipEdge,
    OwnershipGraph,
    ShareholderValuation,
    aggregate_multiple_paths,
    build_valuation,
    membership_edges,
    multiply_path,
    ownership_edges,
    quantize_pct,
)


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------
def _entity(number: int) -> UUID:
    """Deterministic UUID so path/cycle ordering is stable in assertions."""
    return UUID(int=number)


A, B, C, D = _entity(1), _entity(2), _entity(3), _entity(4)


def _edge(parent: UUID, child: UUID, pct: str, control: str | None = None):
    return OwnershipEdge(
        parent_entity_id=parent,
        child_entity_id=child,
        pct=Decimal(pct),
        control_pct=None if control is None else Decimal(control),
    )


def _graph(*edges: OwnershipEdge) -> OwnershipGraph:
    return OwnershipGraph.from_edges(edges)


def _membership(entity: UUID, parent: UUID | None, pct: str) -> GroupMembership:
    return GroupMembership(
        group_id=_entity(99),
        entity_id=entity,
        parent_entity_id=parent,
        ownership_pct=Decimal(pct),
        effective_from=date(2026, 1, 1),
    )


def _ownership(
    shareholder: UUID,
    entity: UUID,
    direct: str,
    control: str | None = None,
    *,
    has_control: bool = False,
) -> Ownership:
    return Ownership(
        shareholder_id=shareholder,
        entity_id=entity,
        direct_pct=Decimal(direct),
        effective_pct=Decimal(direct),
        control_pct=Decimal(control if control is not None else direct),
        has_control=has_control,
        effective_from=date(2026, 1, 1),
    )


# ----------------------------------------------------------------------
# Percentage arithmetic
# ----------------------------------------------------------------------
def test_single_hop_keeps_the_percentage() -> None:
    """One hop is the direct percentage, unchanged."""
    assert multiply_path([Decimal("60")]) == Decimal("60.000")


def test_two_hops_multiply() -> None:
    """60 % of 100 % is 60 %."""
    assert multiply_path([Decimal("60"), Decimal("100")]) == Decimal("60.000")


def test_three_hops_multiply() -> None:
    """50 % x 50 % x 50 % is 12.5 %."""
    assert multiply_path(
        [Decimal("50"), Decimal("50"), Decimal("50")]
    ) == Decimal("12.500")


def test_path_result_is_rounded_to_stored_precision() -> None:
    """33.333 % x 33.333 % = 11.111 % after ROUND_HALF_UP to 3 decimals."""
    assert multiply_path([Decimal("33.333"), Decimal("33.333")]) == Decimal("11.111")


def test_zero_hops_means_full_ownership() -> None:
    """An empty path is the entity itself, which is 100 % owned."""
    assert multiply_path([]) == HUNDRED


def test_aggregate_multiple_paths_sums_every_route() -> None:
    """30 % direct plus 40 % x 100 % through B gives 70 %."""
    assert aggregate_multiple_paths(
        [[Decimal("30")], [Decimal("40"), Decimal("100")]]
    ) == Decimal("70.000")


def test_quantize_pct_uses_half_up() -> None:
    """Stored precision is 3 decimals with commercial rounding."""
    assert quantize_pct(Decimal("33.3335")) == Decimal("33.334")


# ----------------------------------------------------------------------
# Graph: direct, effective, multiple paths
# ----------------------------------------------------------------------
def test_direct_edge_is_reported_directly() -> None:
    """``direct_pct`` only looks at one-hop holdings."""
    graph = _graph(_edge(A, B, "60"))
    assert graph.direct_pct(A, B) == Decimal("60.000")
    assert graph.direct_pct(A, C) == ZERO


def test_chain_yields_effective_ownership() -> None:
    """A 60 % of B, B 100 % of C -> A effectively holds 60 % of C."""
    graph = _graph(_edge(A, B, "60"), _edge(B, C, "100"))
    assert graph.effective_pct(A, C) == Decimal("60.000")
    assert graph.direct_pct(A, C) == ZERO


def test_multiple_paths_are_aggregated() -> None:
    """30 % direct plus 40 % through B aggregates to 70 %."""
    graph = _graph(_edge(A, C, "30"), _edge(A, B, "40"), _edge(B, C, "100"))
    paths = graph.paths(A, C)
    assert graph.effective_pct(A, C) == Decimal("70.000")
    assert len(paths) == 2
    assert sorted(path.hops for path in paths) == [1, 2]
    assert sorted(path.effective_pct for path in paths) == [
        Decimal("30.000"),
        Decimal("40.000"),
    ]


def test_unrelated_entities_have_no_ownership() -> None:
    """No path means 0 %, not an error."""
    graph = _graph(_edge(A, B, "60"))
    assert graph.effective_pct(B, D) == ZERO
    assert graph.paths(B, D) == []


def test_entity_owns_itself_fully() -> None:
    """A source equal to the target is 100 %."""
    graph = _graph(_edge(A, B, "60"))
    assert graph.effective_pct(A, A) == HUNDRED
    assert graph.control_pct(A, A) == HUNDRED
    assert graph.has_control(A, A) is True


def test_roots_and_upstream() -> None:
    """Roots are nodes nothing holds; upstream is everything that reaches it."""
    graph = _graph(_edge(A, B, "60"), _edge(B, C, "100"))
    assert graph.roots() == (A,)
    assert graph.upstream(C) == frozenset({A, B})
    assert graph.entity_ids == frozenset({A, B, C})


def test_parallel_holdings_of_the_same_pair_are_summed() -> None:
    """Two rows between the same pair are two distinct paths."""
    graph = _graph(_edge(A, C, "30"), _edge(A, C, "10"))
    assert graph.effective_pct(A, C) == Decimal("40.000")


def test_aggregate_above_one_hundred_is_refused() -> None:
    """A register claiming 200 % is inconsistent, not a bigger number."""
    graph = _graph(_edge(A, C, "100"), _edge(A, B, "100"), _edge(B, C, "100"))
    with pytest.raises(ValueError, match="melebihi 100"):
        graph.effective_pct(A, C)


# ----------------------------------------------------------------------
# Cycle detection (cross-holding)
# ----------------------------------------------------------------------
def test_cycle_is_detected_and_normalised() -> None:
    """A -> B -> A is reported once, starting at the smallest node."""
    graph = _graph(_edge(A, B, "60"), _edge(B, A, "40"))
    assert graph.cycles() == [(A, B, A)]


def test_cycle_raises_instead_of_returning_a_number() -> None:
    """Rule 24: a cross-holding is an error, not a percentage."""
    graph = _graph(_edge(A, B, "60"), _edge(B, A, "40"))
    with pytest.raises(ValueError, match="Siklus kepemilikan"):
        graph.effective_pct(A, B)


def test_self_holding_is_a_cycle() -> None:
    """An entity holding its own shares is a one-node cycle."""
    graph = _graph(_edge(A, A, "100"))
    assert graph.cycles() == [(A, A)]
    with pytest.raises(ValueError, match="Siklus kepemilikan"):
        graph.effective_pct(A, A)


def test_three_node_cycle_is_rotated_to_the_smallest_node() -> None:
    """B -> C -> A -> B is the same cycle as A -> B -> C -> A."""
    graph = _graph(_edge(B, C, "10"), _edge(C, A, "10"), _edge(A, B, "10"))
    assert graph.cycles() == [(A, B, C, A)]


def test_acyclic_graph_reports_no_cycle() -> None:
    """A clean holding tree never reports a cycle."""
    graph = _graph(_edge(A, B, "60"), _edge(B, C, "100"))
    assert graph.cycles() == []
    graph.assert_acyclic()


def test_path_enumeration_is_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    """A malformed graph must fail fast instead of enumerating for ever."""
    monkeypatch.setattr(group_service, "MAX_PATHS", 1)
    graph = _graph(_edge(A, C, "30"), _edge(A, C, "10"))
    with pytest.raises(ValueError, match="melebihi batas"):
        graph.paths(A, C)


# ----------------------------------------------------------------------
# Control vs ownership
# ----------------------------------------------------------------------
def test_control_uses_the_control_percentage() -> None:
    """40 % of shares but 60 % of votes is control without majority ownership."""
    graph = _graph(_edge(A, B, "40", control="60"))
    assert graph.effective_pct(A, B) == Decimal("40.000")
    assert graph.control_pct(A, B) == Decimal("60.000")
    assert graph.has_control(A, B) is True


def test_control_falls_back_to_ownership_when_not_given() -> None:
    """Without a separate control figure the ownership percentage rules."""
    graph = _graph(_edge(A, B, "55"))
    assert graph.control_pct(A, B) == Decimal("55.000")


def test_control_threshold_is_strictly_above_fifty() -> None:
    """Exactly 50 % is not control; 50.001 % is."""
    assert CONTROL_THRESHOLD == Decimal("50")
    assert _graph(_edge(A, B, "50")).has_control(A, B) is False
    assert _graph(_edge(A, B, "50.001")).has_control(A, B) is True


def test_explicit_agreement_confers_control_below_the_threshold() -> None:
    """A special arrangement can confer control with a minority stake."""
    graph = _graph(_edge(A, B, "30"))
    assert graph.has_control(A, B) is False
    assert graph.has_control(A, B, explicit=True) is True


def test_control_aggregates_through_multiple_hops() -> None:
    """60 % control of B, which fully controls C, is 60 % control of C."""
    graph = _graph(
        _edge(A, B, "100", control="60"),
        _edge(B, C, "100", control="100"),
    )
    assert graph.control_pct(A, C) == Decimal("60.000")
    assert graph.has_control(A, C) is True


# ----------------------------------------------------------------------
# Table adapters (rows -> edges)
# ----------------------------------------------------------------------
def test_membership_edges_skip_group_roots() -> None:
    """A member row without a parent is a root, so it yields no edge."""
    rows = [_membership(B, A, "60"), _membership(A, None, "100")]
    edges = membership_edges(rows)
    assert len(edges) == 1
    assert edges[0].parent_entity_id == A
    assert edges[0].child_entity_id == B
    assert edges[0].pct == Decimal("60")


def test_membership_rows_build_the_group_chain() -> None:
    """A -> B 60 % plus B -> C 100 % is 60 % of C, straight from the rows."""
    rows = [_membership(B, A, "60"), _membership(C, B, "100")]
    graph = OwnershipGraph.from_edges(membership_edges(rows))
    assert graph.effective_pct(A, C) == Decimal("60.000")
    assert graph.roots() == (A,)


def test_ownership_edges_skip_individual_shareholders() -> None:
    """An individual cannot be a parent in the entity graph."""
    held_by_entity = _ownership(_entity(10), C, "50", control="55")
    held_by_person = _ownership(_entity(11), C, "50")
    edges = ownership_edges([(held_by_entity, A), (held_by_person, None)])
    assert len(edges) == 1
    assert edges[0].parent_entity_id == A
    assert edges[0].child_entity_id == C
    assert edges[0].control_pct == Decimal("55")


# ----------------------------------------------------------------------
# Shareholder valuations
# ----------------------------------------------------------------------
def test_valuation_of_an_individual_is_direct_only() -> None:
    """A person cannot own an entity through anything but their own shares."""
    row = _ownership(_entity(11), C, "20")
    valuation = build_valuation(row, None, _graph(), C)
    assert isinstance(valuation, ShareholderValuation)
    assert valuation.shareholder_id == row.shareholder_id
    assert valuation.direct_pct == Decimal("20.000")
    assert valuation.effective_pct == Decimal("20.000")
    assert valuation.control_pct == Decimal("20.000")
    assert valuation.has_control is False
    assert valuation.path_count == 1


def test_valuation_of_an_entity_holder_adds_indirect_paths() -> None:
    """A holds 50 % of C directly and 50 % through B: effective 100 %."""
    direct = _ownership(_entity(10), C, "50", control="50")
    via_b = _ownership(_entity(12), B, "100")
    b_in_c = _ownership(_entity(13), C, "50")
    graph = OwnershipGraph.from_edges(
        ownership_edges([(direct, A), (via_b, A), (b_in_c, B)])
    )

    valuation = build_valuation(direct, A, graph, C)
    assert valuation.direct_pct == Decimal("50.000")
    assert valuation.effective_pct == Decimal("100.000")
    assert valuation.control_pct == Decimal("100.000")
    assert valuation.has_control is True
    assert valuation.path_count == 2


def test_valuation_keeps_an_explicit_control_flag() -> None:
    """``ownerships.has_control`` wins even below 50 % (special agreement)."""
    row = _ownership(_entity(11), C, "20", has_control=True)
    valuation = build_valuation(row, None, _graph(), C)
    assert valuation.has_control is True


def test_valuation_refuses_a_cross_holding() -> None:
    """Valuing a row inside a cycle raises instead of inventing a number."""
    row = _ownership(_entity(10), B, "60")
    graph = _graph(_edge(A, B, "60"), _edge(B, A, "40"))
    with pytest.raises(ValueError, match="Siklus"):
        build_valuation(row, A, graph, B)


def test_valuation_of_self_owned_entity_stays_direct() -> None:
    """An entity holding itself is not walked through the graph."""
    row = _ownership(_entity(10), C, "100")
    valuation = build_valuation(row, C, _graph(), C)
    assert valuation.effective_pct == Decimal("100.000")
    assert valuation.path_count == 1



