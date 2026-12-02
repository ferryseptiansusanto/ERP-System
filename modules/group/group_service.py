"""Ownership engine for reporting groups (PSAK 65 / IFRS 10).

The domain tables in :mod:`model.group` store the *facts* — who holds what, for
which period. This module turns those facts into the numbers consolidation
needs: direct, effective, and control ownership, aggregated across every
ownership path, with cycle detection for cross-holdings.

Semantics
---------
* Percentages are ``Decimal`` between 0 and 100 and are rounded to the stored
  ``Numeric(6, 3)`` precision with ``ROUND_HALF_UP``. ``float`` is never used.
* A path ``A -> B -> C`` with ``60 %`` and ``100 %`` yields ``60 %``: each hop
  multiplies and divides by 100, so a percentage never leaves the 0-100 domain.
* Where several paths reach the same entity their effective percentages are
  *summed* (``A -> C 30 %`` plus ``A -> B -> C 40 % x 100 % = 40 %`` gives
  ``70 %``), as required by ``24-ownership-consolidation.md``.
* An entity owns itself at 100 %; a missing path yields 0 %.
* Control is separate from ownership: an edge may carry its own
  ``control_pct``, and ``has_control`` is true when that aggregate exceeds
  :data:`CONTROL_THRESHOLD` *or* when an explicit agreement says so (the
  ``ownerships.has_control`` flag).
* Cross-holdings are an error, not a number: :meth:`OwnershipGraph.assert_acyclic`
  raises ``ValueError`` naming the cycle. Path enumeration is also guarded so a
  malformed graph can never loop for ever.

Everything here is a stateless query/calculation helper: functions receive the
``Session``, never open or commit one, and return frozen dataclass snapshots
instead of ORM objects. Persisting the computed ``effective_pct`` /
``control_pct`` / ``has_control`` back into ``ownerships`` belongs to the group
module logic (``*_logic.py``), which owns the transaction.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Dict, FrozenSet, Iterable, List, Optional, Sequence, Tuple
from uuid import UUID

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from model.group import GroupMembership, Ownership, Shareholder

#: Percentage precision shared with ``Numeric(6, 3)`` in the database.
PERCENT_QUANTUM = Decimal("0.001")
HUNDRED = Decimal("100")
ZERO = Decimal("0.000")
#: Above this percentage a holding normally confers control (PSAK 65).
CONTROL_THRESHOLD = Decimal("50")
#: Safety valve: a malformed graph must never enumerate paths for ever.
MAX_PATHS = 5000


# ----------------------------------------------------------------------
# Percentage arithmetic
# ----------------------------------------------------------------------
def quantize_pct(value: Decimal) -> Decimal:
    """Round a percentage to the 3 decimals the database stores."""
    return value.quantize(PERCENT_QUANTUM, rounding=ROUND_HALF_UP)


def multiply_path(percentages: Sequence[Decimal]) -> Decimal:
    """Return the effective percentage of one ownership path.

    An empty sequence means "zero hops", i.e. the source *is* the target, which
    is 100 %. Each additional hop multiplies and divides by 100::

        multiply_path([Decimal("60"), Decimal("100")]) == Decimal("60.000")
    """
    if not percentages:
        return quantize_pct(HUNDRED)
    result = Decimal(percentages[0])
    for pct in percentages[1:]:
        result = result * Decimal(pct) / HUNDRED
    return quantize_pct(result)


def aggregate_multiple_paths(paths: Iterable[Sequence[Decimal]]) -> Decimal:
    """Sum the effective percentages of every path reaching the same entity."""
    total = ZERO
    for path in paths:
        total += multiply_path(path)
    return quantize_pct(total)


# ----------------------------------------------------------------------
# Snapshots (never return ORM objects to the caller)
# ----------------------------------------------------------------------
@dataclass(frozen=True)
class OwnershipEdge:
    """One ``parent -> child`` holding, already filtered to a single period."""

    parent_entity_id: UUID
    child_entity_id: UUID
    pct: Decimal
    #: Control percentage when it differs from the ownership percentage.
    control_pct: Optional[Decimal] = None

    @property
    def control(self) -> Decimal:
        """Control weight of this edge (falls back to the ownership weight)."""
        return self.pct if self.control_pct is None else self.control_pct

    def as_control_edge(self) -> "OwnershipEdge":
        """Return the same edge expressed in control terms."""
        return OwnershipEdge(
            parent_entity_id=self.parent_entity_id,
            child_entity_id=self.child_entity_id,
            pct=self.control,
            control_pct=self.control,
        )


@dataclass(frozen=True)
class OwnershipPath:
    """A single ownership chain from a source entity down to a target entity."""

    entity_ids: Tuple[UUID, ...]
    percentages: Tuple[Decimal, ...]

    @property
    def hops(self) -> int:
        """Number of edges in the path (0 when source equals target)."""
        return len(self.percentages)

    @property
    def effective_pct(self) -> Decimal:
        """Percentage of the target reached through this path."""
        return multiply_path(self.percentages)


@dataclass(frozen=True)
class ShareholderValuation:
    """Calculated ownership of one shareholder in one entity.

    Mirrors the derived columns of ``ownerships`` so a logic layer can persist
    the numbers in a single ``get_db_session()`` block.
    """

    shareholder_id: UUID
    entity_id: UUID
    direct_pct: Decimal
    effective_pct: Decimal
    control_pct: Decimal
    has_control: bool
    path_count: int


def _normalize_cycle(nodes: Tuple[UUID, ...]) -> Tuple[UUID, ...]:
    """Rotate a closed cycle so its smallest node comes first (stable output)."""
    body = nodes[:-1]
    if not body:
        return nodes
    start = min(range(len(body)), key=lambda index: str(body[index]))
    rotated = body[start:] + body[:start]
    return rotated + (rotated[0],)


@dataclass(frozen=True)
class OwnershipGraph:
    """Directed graph of ``parent -> child`` holdings for one period."""

    edges: Tuple[OwnershipEdge, ...] = ()

    @classmethod
    def from_edges(cls, edges: Iterable[OwnershipEdge]) -> "OwnershipGraph":
        """Build a graph, keeping only edges that carry both endpoints."""
        return cls(
            tuple(
                edge
                for edge in edges
                if edge.parent_entity_id is not None and edge.child_entity_id is not None
            )
        )

    # -- structure -----------------------------------------------------
    def adjacency(self) -> Dict[UUID, Tuple[OwnershipEdge, ...]]:
        """Map every parent entity to its outgoing edges in a stable order."""
        buckets: Dict[UUID, List[OwnershipEdge]] = {}
        for edge in self.edges:
            buckets.setdefault(edge.parent_entity_id, []).append(edge)
        return {
            parent: tuple(
                sorted(items, key=lambda item: (str(item.child_entity_id), str(item.pct)))
            )
            for parent, items in buckets.items()
        }

    @property
    def entity_ids(self) -> FrozenSet[UUID]:
        """Every entity mentioned by at least one edge."""
        parents = {edge.parent_entity_id for edge in self.edges}
        children = {edge.child_entity_id for edge in self.edges}
        return frozenset(parents | children)

    def roots(self) -> Tuple[UUID, ...]:
        """Top-level entities: nothing inside this graph holds them."""
        parents = {edge.parent_entity_id for edge in self.edges}
        children = {edge.child_entity_id for edge in self.edges}
        return tuple(sorted(parents - children, key=str))

    def upstream(self, target: UUID) -> FrozenSet[UUID]:
        """Every entity that reaches ``target``, directly or transitively."""
        incoming: Dict[UUID, List[UUID]] = {}
        for edge in self.edges:
            incoming.setdefault(edge.child_entity_id, []).append(edge.parent_entity_id)
        found: set[UUID] = set()
        stack: List[UUID] = [target]
        while stack:
            node = stack.pop()
            for parent in incoming.get(node, ()):
                if parent not in found:
                    found.add(parent)
                    stack.append(parent)
        return frozenset(found)

    # -- path enumeration ----------------------------------------------
    def paths(self, source: UUID, target: UUID) -> List[OwnershipPath]:
        """Every simple path from ``source`` to ``target``.

        A node is never visited twice inside one path, so a cross-holding can
        never make this loop for ever; the cycle itself is reported by
        :meth:`cycles` instead.
        """
        if source == target:
            return [OwnershipPath((source,), ())]
        adjacency = self.adjacency()
        found: List[OwnershipPath] = []

        def walk(node: UUID, nodes: Tuple[UUID, ...], pcts: Tuple[Decimal, ...]) -> None:
            for edge in adjacency.get(node, ()):
                child = edge.child_entity_id
                if child in nodes:
                    continue
                next_nodes = nodes + (child,)
                next_pcts = pcts + (edge.pct,)
                if child == target:
                    if len(found) >= MAX_PATHS:
                        raise ValueError(
                            f"Jalur kepemilikan melebihi batas {MAX_PATHS}; "
                            "periksa kembali struktur grup."
                        )
                    found.append(OwnershipPath(next_nodes, next_pcts))
                else:
                    walk(child, next_nodes, next_pcts)

        walk(source, (source,), ())
        return found

    def direct_pct(self, source: UUID, target: UUID) -> Decimal:
        """Sum of the *direct* holdings of ``source`` in ``target``."""
        total = sum(
            (
                edge.pct
                for edge in self.edges
                if edge.parent_entity_id == source and edge.child_entity_id == target
            ),
            ZERO,
        )
        return quantize_pct(total)

    # -- cycle detection -----------------------------------------------
    def cycles(self) -> List[Tuple[UUID, ...]]:
        """Return every cross-holding cycle as a closed node list.

        ``A -> B -> A`` is reported as ``(A, B, A)``. Output is normalised (the
        smallest node first) and de-duplicated so callers can show it directly.
        """
        adjacency = self.adjacency()
        visited: set[UUID] = set()
        in_stack: set[UUID] = set()
        stack: List[UUID] = []
        found: List[Tuple[UUID, ...]] = []
        seen: set[Tuple[UUID, ...]] = set()

        def visit(node: UUID) -> None:
            visited.add(node)
            in_stack.add(node)
            stack.append(node)
            for edge in adjacency.get(node, ()):
                child = edge.child_entity_id
                if child in in_stack:
                    start = stack.index(child)
                    cycle = _normalize_cycle(tuple(stack[start:]) + (child,))
                    if cycle not in seen:
                        seen.add(cycle)
                        found.append(cycle)
                elif child not in visited:
                    visit(child)
            stack.pop()
            in_stack.discard(node)

        for node in sorted(adjacency, key=str):
            if node not in visited:
                visit(node)
        return found

    def assert_acyclic(self) -> None:
        """Raise ``ValueError`` when the graph contains a cross-holding."""
        cycles = self.cycles()
        if not cycles:
            return
        rendered = "; ".join(
            " -> ".join(str(node) for node in cycle) for cycle in cycles[:3]
        )
        raise ValueError(f"Siklus kepemilikan (cross-holding) terdeteksi: {rendered}")

    # -- derived percentages -------------------------------------------
    def effective_pct(self, source: UUID, target: UUID) -> Decimal:
        """Aggregated effective ownership of ``source`` in ``target``."""
        self.assert_acyclic()
        if source == target:
            return quantize_pct(HUNDRED)
        total = aggregate_multiple_paths(
            path.percentages for path in self.paths(source, target)
        )
        return self._guard_total(total, source, target)

    def control_pct(self, source: UUID, target: UUID) -> Decimal:
        """Aggregated *control* percentage, weighted by each edge's control."""
        self.assert_acyclic()
        if source == target:
            return quantize_pct(HUNDRED)
        control_graph = OwnershipGraph.from_edges(
            edge.as_control_edge() for edge in self.edges
        )
        total = aggregate_multiple_paths(
            path.percentages for path in control_graph.paths(source, target)
        )
        return self._guard_total(total, source, target)

    def has_control(self, source: UUID, target: UUID, *, explicit: bool = False) -> bool:
        """True when ``source`` controls ``target`` (PSAK 65).

        Control normally follows the aggregated control percentage, but an
        explicit agreement may confer control below the threshold, hence
        ``explicit``.
        """
        self.assert_acyclic()
        if source == target or explicit:
            return True
        return self.control_pct(source, target) > CONTROL_THRESHOLD


    def _guard_total(self, total: Decimal, source: UUID, target: UUID) -> Decimal:
        """Refuse an aggregate above 100 %: the register is then inconsistent."""
        if total > HUNDRED:
            raise ValueError(
                f"Total kepemilikan {source} pada {target} melebihi 100% "
                f"({total}); data kepemilikan tidak konsisten."
            )
        return total


# ----------------------------------------------------------------------
# Loaders: turn the period-filtered tables into a graph
# ----------------------------------------------------------------------
def membership_edges(rows: Iterable[GroupMembership]) -> Tuple[OwnershipEdge, ...]:
    """Edges implied by ``group_memberships`` rows (``parent -> entity``).

    A member row without ``parent_entity_id`` is a root of the group, so it
    contributes no edge.
    """
    return tuple(
        OwnershipEdge(
            parent_entity_id=row.parent_entity_id,
            child_entity_id=row.entity_id,
            pct=row.ownership_pct,
        )
        for row in rows
        if row.parent_entity_id is not None
    )


def ownership_edges(
    pairs: Iterable[Tuple[Ownership, Optional[UUID]]],
) -> Tuple[OwnershipEdge, ...]:
    """Edges implied by ``ownerships`` rows held by another entity.

    ``pairs`` yields ``(ownership_row, shareholder_entity_id)``. A row whose
    shareholder is an individual (``shareholders.entity_id`` is NULL) can never
    be a parent in an entity graph, so it is skipped here and valued on its own.
    """
    return tuple(
        OwnershipEdge(
            parent_entity_id=holder_entity_id,
            child_entity_id=ownership.entity_id,
            pct=ownership.direct_pct,
            control_pct=ownership.control_pct,
        )
        for ownership, holder_entity_id in pairs
        if holder_entity_id is not None
    )


def _membership_period(as_of: date):
    """Rows still in force on ``as_of`` (``effective_to`` NULL = open ended)."""
    return and_(
        GroupMembership.effective_from <= as_of,
        or_(
            GroupMembership.effective_to.is_(None),
            GroupMembership.effective_to >= as_of,
        ),
    )


def _ownership_period(as_of: date):
    """Same period filter for ``ownerships``."""
    return and_(
        Ownership.effective_from <= as_of,
        or_(
            Ownership.effective_to.is_(None),
            Ownership.effective_to >= as_of,
        ),
    )


def load_membership_graph(
    session: Session, group_id: UUID, as_of_date: Optional[date] = None
) -> OwnershipGraph:
    """Ownership graph of one reporting group, filtered to ``as_of_date``."""
    stmt = select(GroupMembership).where(
        GroupMembership.group_id == group_id,
        GroupMembership.is_active.is_(True),
        GroupMembership.parent_entity_id.is_not(None),
    )
    if as_of_date is not None:
        stmt = stmt.where(_membership_period(as_of_date))
    return OwnershipGraph.from_edges(membership_edges(session.scalars(stmt).all()))


def load_shareholder_graph(
    session: Session, as_of_date: Optional[date] = None
) -> OwnershipGraph:
    """Entity-level graph built from ``ownerships`` (shareholder -> entity)."""
    stmt = (
        select(Ownership, Shareholder.entity_id)
        .join(Shareholder, Shareholder.id == Ownership.shareholder_id)
        .where(Ownership.is_active.is_(True), Shareholder.entity_id.is_not(None))
    )
    if as_of_date is not None:
        stmt = stmt.where(_ownership_period(as_of_date))
    return OwnershipGraph.from_edges(ownership_edges(session.execute(stmt).all()))


def calculate_effective_ownership(
    session: Session,
    group_id: UUID,
    target_entity_id: UUID,
    as_of_date: Optional[date] = None,
    *,
    root_entity_id: Optional[UUID] = None,
) -> Decimal:
    """Effective ownership of one entity inside a reporting group.

    ``target_entity_id`` is the entity being valued — a domain argument, not the
    active context: the active company always comes from
    :mod:`core.context`. With ``root_entity_id`` the result is that holding
    company's stake. Without it every top-level entity of the group is used as a
    starting point and the paths are summed, which is how a group reports a
    stake held through several chains. A cross-holding raises ``ValueError``
    instead of returning a number.
    """
    graph = load_membership_graph(session, group_id, as_of_date)
    graph.assert_acyclic()
    if root_entity_id is not None:
        return graph.effective_pct(root_entity_id, target_entity_id)

    total = ZERO
    for root in graph.roots():
        total += graph.effective_pct(root, target_entity_id)
    if total > HUNDRED:
        raise ValueError(
            f"Total kepemilikan grup pada {target_entity_id} melebihi 100% "
            f"({total}); data kepemilikan tidak konsisten."
        )
    return quantize_pct(total)



def detect_cycles(
    session: Session, group_id: UUID, as_of_date: Optional[date] = None
) -> List[Tuple[UUID, ...]]:
    """Cross-holding cycles inside a reporting group (empty list when clean)."""
    return load_membership_graph(session, group_id, as_of_date).cycles()


# ----------------------------------------------------------------------
# Shareholder valuations (the derived columns of ``ownerships``)
# ----------------------------------------------------------------------
def build_valuation(
    ownership: Ownership,
    holder_entity_id: Optional[UUID],
    graph: OwnershipGraph,
    target_entity_id: UUID,
) -> ShareholderValuation:
    """Value one ownership row; the pure part of the calculation below.

    A shareholder that is itself an entity is walked through ``graph``, so the
    effective percentage includes every indirect path. An individual (or the
    entity holding itself) keeps its own numbers and can never be a parent.
    """
    direct = quantize_pct(ownership.direct_pct)
    if holder_entity_id is None or holder_entity_id == target_entity_id:
        effective = direct
        control = quantize_pct(ownership.control_pct)
        path_count = 1
    else:
        graph.assert_acyclic()
        effective = graph.effective_pct(holder_entity_id, target_entity_id)
        control = graph.control_pct(holder_entity_id, target_entity_id)
        path_count = len(graph.paths(holder_entity_id, target_entity_id))
    return ShareholderValuation(
        shareholder_id=ownership.shareholder_id,
        entity_id=target_entity_id,
        direct_pct=direct,
        effective_pct=effective,
        control_pct=control,
        has_control=bool(ownership.has_control) or control > CONTROL_THRESHOLD,
        path_count=path_count,
    )


def calculate_shareholder_valuations(
    session: Session, target_entity_id: UUID, as_of_date: Optional[date] = None
) -> List[ShareholderValuation]:
    """Direct, effective, control percentage and control flag per shareholder.

    One snapshot per active ``ownerships`` row of ``target_entity_id``. Nothing
    is written: the group logic persists the numbers when it decides to.
    """
    stmt = (
        select(Ownership, Shareholder.entity_id)
        .join(Shareholder, Shareholder.id == Ownership.shareholder_id)
        .where(
            Ownership.entity_id == target_entity_id,
            Ownership.is_active.is_(True),
        )
    )
    if as_of_date is not None:
        stmt = stmt.where(_ownership_period(as_of_date))
    pairs = session.execute(stmt).all()
    if not pairs:
        return []

    graph = load_shareholder_graph(session, as_of_date)
    return [
        build_valuation(ownership, holder_entity_id, graph, target_entity_id)
        for ownership, holder_entity_id in pairs
    ]



__all__ = [
    "CONTROL_THRESHOLD",
    "HUNDRED",
    "MAX_PATHS",
    "PERCENT_QUANTUM",
    "ZERO",
    "OwnershipEdge",
    "OwnershipGraph",
    "OwnershipPath",
    "ShareholderValuation",
    "aggregate_multiple_paths",
    "build_valuation",
    "calculate_effective_ownership",
    "calculate_shareholder_valuations",
    "detect_cycles",
    "load_membership_graph",
    "load_shareholder_graph",
    "membership_edges",
    "multiply_path",
    "ownership_edges",
    "quantize_pct",
]





