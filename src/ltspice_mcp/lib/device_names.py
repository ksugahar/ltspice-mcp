"""Which device of a deck an operating-point name belongs to.

A device inside a subcircuit has a different name in each place a result
reports it. Recorded (behaviour ``subckt-device-names``) for ``Mtail`` inside
``Xin`` inside ``Xa``:

=============================  ======================
where                          LTspice
=============================  ======================
the log's device table         ``xa:xin:Mtail``
a device current in the raw    ``Id(xa:xin:Mtail)``
a port current in the raw      ``Ix(xa:xin:n)``
=============================  ======================

LTspice writes the path of instance names and the device's own name, which
reads back to the path ``("xa", "xin", "mtail")``. ngspice names the same
device ``m.xa.xin.mtail`` (its class letter, then the path).

A raw holds the currents of devices inside subcircuits only when LTspice's
"save subcircuit device currents" setting is on; it is off by default, and
the raw then holds only the instances' port currents.
"""

from __future__ import annotations

import itertools
import re
import string
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ltspice_mcp.lib.spice_lex_ops import SECTION_SIGN, section_sign_names

if TYPE_CHECKING:
    from ltspice_mcp.lib.simulator_build import Producer

DevicePath = tuple[str, ...]

#: ASCII capitals to small letters, and nothing else.
_ASCII_FOLD = str.maketrans(string.ascii_uppercase, string.ascii_lowercase)


def fold_name(name: str) -> str:
    """A node, net, trace or device name in the form two names are compared
    in: the one fold of a name, for the deck, the sheet and the result alike.

    Names that differ only in ASCII case are one name to both simulators
    (recorded: ``node-name-case``, ``deck/case_insensitive``), and that is all
    it folds. What LTspice does with names that differ beyond ASCII case
    (``Maß`` and ``MASS``, ``É`` and ``é``) is not recorded, so they compare
    exactly. ngspice-42 replaces each non-ASCII byte of a node name with
    ``_``, so two such names can be one node; that is reported by the lint
    (``node-non-ascii-ngspice``) and not modelled here.
    """
    return name.translate(_ASCII_FOLD)


#: A ``@device[param]`` name, bare or as ngspice wraps it (``v(@m1[vth])``).
_DEVICE_PARAM = re.compile(r"@([^\[\]()]+)\[([^\]]*)\]")
#: A caller's ``dev.param`` shorthand: everything before the last dot is the
#: device, so a flattened subcircuit path (``m.x1.mn.gm``) parses too.
_SHORTHAND = re.compile(r"([a-z][\w.]*)\.([a-z]\w*)")
_CURRENT = re.compile(r"^(i[a-z]?)\(([^)]+)\)$", re.IGNORECASE)
#: A trace of one node or one device: ``V(xa:xin:mid)``, ``Id(a:in:Mtail)``.
_TRACE = re.compile(r"^([a-z]+)\(([^(),]+)\)$", re.IGNORECASE)


@dataclass(frozen=True)
class Naming:
    """How a reader of a deck, or the writer of a result, spells a name
    inside subcircuit instances (:func:`naming_for`).

    ``family`` is the simulator family (``ltspice``, ``ngspice``) or None.
    ``read_as`` is the reader whose spelling this follows.
    """

    family: str | None
    read_as: str | None


def naming_for(producer: Producer) -> Naming:
    """The spelling ``producer`` reads a deck's names in and writes a
    result's names in: the one derivation of a reader's naming facts, for the
    deck side (``hierarchy.SemanticProfile.of``) and a result's writer.

    LTspice writes each instance with its X (recorded:
    ``raw/save_subckt_names*``, ``raw/subckt_names_tran_saved``). ngspice
    spells a path with dots and keeps every X.
    """
    if producer.family == "ngspice":
        return Naming("ngspice", read_as="ngspice")
    if producer.family != "ltspice":
        return Naming(producer.family, read_as=None)
    return Naming("ltspice", read_as="LTspice 26")


def split_path(text: str) -> DevicePath:
    """A device path as a caller writes it, by dots or colons: ``xa.xin.mtail``."""
    return tuple(segment for segment in re.split(r"[.:]", fold_name(text)) if segment)


def instance_readings(written: Sequence[str], *, schematic: bool) -> tuple[DevicePath, ...]:
    """Every path of instances that the instances ``written`` (as a result of
    LTspice writes them, folded) may stand for, each instance by the name it
    has where it was placed: a deck's card, a sheet's reference. The one
    answer to which instances a name inside subcircuits names, for a trace,
    a current and a device-table name alike.

    On a deck's run there is one reading: LTspice writes every card whole.
    On a run of a schematic (``schematic``) an instance written ``s`` is a
    part the sheet names ``s``, which the export writes ``X§S``, or a card a
    directive on the sheet writes, which LTspice writes whole: the name does
    not say which (recorded: ``export/sheet_part_names``,
    ``export/hier_plain_top_run``, ``export/hier_device_logopinfo``), so the
    instance is read both ways, ``s`` and ``xs``, the first reading as written.
    """
    segments = tuple(fold_name(segment) for segment in written)
    if schematic:
        return tuple(itertools.product(*((segment, f"x{segment}") for segment in segments)))
    return (segments,)


def card_path(written: Sequence[str]) -> DevicePath:
    """The instances ``written`` as the netlist's cards name them, without
    LTspice's ``§``: the one name a device or instance is listed and keyed
    by. LTspice writes a deck's card whole and a sheet's part by its
    reference, which its export writes ``X§U1``
    (``export/hier_device_logopinfo``), so a segment written without an X is
    read as a part's and given one. One read as a reading of
    :func:`instance_readings` on a schematic's run."""
    segments = tuple(fold_name(segment) for segment in written)
    return tuple(segment if segment.startswith("x") else f"x{segment}" for segment in segments)


def _table_written(name: str) -> tuple[DevicePath, str] | None:
    """The instances and the device's own name a name of the log's device
    table (or an ngspice ``@`` trace) writes, or None for one of no
    instances in LTspice's form: the path, then the device's own name
    (``xa:xin:mtail``)."""
    low = fold_name(name)
    if ":" not in low:
        return None
    *instances, last = low.split(":")
    return tuple(instances), last


def table_device_path(name: str) -> DevicePath:
    """The device a name in the log's device table (or an ngspice ``@`` trace)
    belongs to, each instance its card (:func:`card_path`): ``xa:xin:mtail``
    is ``("xa", "xin", "mtail")``, ngspice's ``m.xa.xin.mtail`` too. LTspice
    writes a block placed as U1, which its export names ``X§U1``, as ``u1``
    (recorded: ``export/hier_device_logopinfo``, ``u1:D1``): the instance
    ``xu1``."""
    written = _table_written(name)
    if written is None:
        segments = [segment for segment in fold_name(name).split(".") if segment]
        # ngspice writes the device's class letter first: m.x1.mn.
        if len(segments) > 1 and len(segments[0]) == 1:
            segments = segments[1:]
        return tuple(segments)
    instances, own = written
    return (*card_path(instances), own)


@dataclass(frozen=True)
class _Owner:
    """What an operating-point value's name belongs to."""

    #: The owner as the name spells it: ``xa:xin:Mtail``, ``m.x1.mn``.
    text: str
    #: The owner as the netlist's cards name it (:func:`card_path`): the one
    #: it is listed and keyed by.
    path: DevicePath
    #: The owner as the result writes it, folded.
    written: DevicePath
    #: Every path the name may stand for (:func:`instance_readings`).
    readings: tuple[DevicePath, ...]
    #: A port current (``Ix(xa:out)``), which belongs to the instance.
    port: bool = False
    #: The parameter of a ``@device[param]`` name.
    param: str | None = None


def parse_device_param(name: str) -> tuple[str, str] | None:
    """The device and parameter a ``@device[param]`` name holds, bare or as
    ngspice wraps it: ``("m1", "vth")`` for ``v(@m1[vth])``, the log table's
    ``@xa:xin:mtail[gm]`` too. None for any other name. The one reader of the
    form, wherever a result or a caller writes it."""
    match = _DEVICE_PARAM.search(name)
    return None if match is None else (match.group(1), match.group(2))


def parse_shorthand(signal: str) -> tuple[str, str] | None:
    """The device and parameter a caller's ``dev.param`` shorthand names,
    lowercased: ``("x1.mn", "gm")`` for ``X1.MN.gm``. None for another name."""
    match = _SHORTHAND.fullmatch(fold_name(signal))
    return None if match is None else (match.group(1), match.group(2))


def device_param_name(names: Iterable[str], signal: str, *, schematic: bool) -> str | None:
    """The one name among ``names`` a ``dev.param`` shorthand addresses, or None.

    Its literal forms first: ngspice writes a device parameter bare
    (``@m1[gm]``), v-wrapped (``v(@m1[vth])``) or i-wrapped (``i(@m1[id])``)
    depending on the quantity, and LTspice's ``.log`` block is folded into
    ``device_op_points`` under the bare form. Then the device by the end of
    its path (``x1.mn.gm`` for ngspice's ``@m.x1.mn[gm]``, LTspice's
    ``@x1:mn[gm]``), refused when more than one
    matches: never a guess.
    The one rule behind both readers of the shorthand.
    """
    parsed = parse_shorthand(signal)
    if parsed is None:
        return None
    dev, param = parsed
    by_lower = {fold_name(name): name for name in names}
    for form in (f"@{dev}[{param}]", f"v(@{dev}[{param}])", f"i(@{dev}[{param}])"):
        if form in by_lower:
            return by_lower[form]
    return find_device_param(by_lower.values(), *parsed, schematic=schematic)


def _param_owner(name: str, *, schematic: bool) -> _Owner | None:
    """The device a ``@device[param]`` name holds a parameter of, as the log's
    table writes it, or ngspice spells it; None for any other name. Its
    instances are read as a trace's are (:func:`instance_readings`): the table
    and the raw name one instance alike (``export/sheet_part_names``,
    ``export/hier_device_logopinfo``)."""
    parsed = parse_device_param(name)
    if parsed is None:
        return None
    device, param = parsed
    path = table_device_path(device)
    written = _table_written(device)
    if written is None:
        return _Owner(device, path, path, (path,), param=param)
    instances, own = written
    readings = tuple(
        (*reading, own) for reading in instance_readings(instances, schematic=schematic)
    )
    return _Owner(device, path, (*instances, own), readings, param=param)


def _owner(name: str, *, schematic: bool) -> _Owner | None:
    """What the value ``name`` belongs to: a device for ``@device[param]`` or
    ``Id(xa:xin:Mtail)``, the instance for a port current ``Ix(xa:out)``. Its
    instances are read by :func:`instance_readings` (``schematic`` for a
    result of a run of a schematic)."""
    if (owner := _param_owner(name, schematic=schematic)) is not None:
        return owner
    current = _CURRENT.match(name)
    if current is None:
        return None
    text = current.group(2)
    written, readings = _trace_paths(text, schematic=schematic)
    path = _card_of(written, colons=":" in text)
    if fold_name(current.group(1)) == "ix" and len(written) > 1:
        # The port's name follows the instance's path.
        return _Owner(
            text,
            path[:-1],
            written[:-1],
            tuple(reading[:-1] for reading in readings),
            port=True,
        )
    return _Owner(text, path, written, readings)


def _trace_paths(text: str, *, schematic: bool) -> tuple[DevicePath, tuple[DevicePath, ...]]:
    """The path a raw's name for a node or device writes (LTspice's ``:`` or
    ngspice's ``.`` between instances), folded, and every path it may stand
    for (:func:`instance_readings`). A name with no colon, ngspice's dotted
    path among them, keeps every X and has one reading."""
    if ":" not in text:
        path = split_path(text)
        return path, (path,)
    *instances, last = fold_name(text).split(":")
    readings = instance_readings(instances, schematic=schematic)
    return (*instances, last), tuple((*reading, last) for reading in readings)


def _card_of(written: DevicePath, *, colons: bool) -> DevicePath:
    if not colons:
        return written
    return (*card_path(written[:-1]), written[-1])


def raw_name(scope: Iterable[str], name: str) -> str:
    """How an LTspice raw, and so ``.save``, names a node or device inside
    subcircuit instances, the reverse of :func:`trace_keys`'s reading: the
    instances as written (``xa:xin:mid``). ``.save`` takes only this spelling
    (recorded: ``raw/save_subckt_names*``)."""
    instances = (fold_name(segment) for segment in scope)
    return ":".join((*instances, fold_name(name)))


def spelled_name(scope: Iterable[str], name: str, naming: Naming) -> str:
    """A node or device inside the instances ``scope``, as ``naming``'s reader
    spells it in a trace and a ``.save``: LTspice's :func:`raw_name`, or
    ngspice's dotted path (``xa.xin.mid``). The one speller of a path."""
    if naming.family == "ngspice":
        return ".".join((*(fold_name(segment) for segment in scope), fold_name(name)))
    return raw_name(scope, name)


def device_address(path: Sequence[str], naming: Naming) -> str:
    """How a device at ``path`` (its instances, then its own name) is named
    to select it: ngspice's device name, its class letter before a nested
    path (``m.xa.mn``, ``m1`` at the top); for LTspice the path as the
    ``operating_point`` selector reads it on either build (``xa:mn``,
    :func:`device_query`)."""
    lowered = [fold_name(segment) for segment in path]
    if naming.family == "ngspice":
        device = ".".join(lowered)
        return f"{lowered[-1][0]}.{device}" if len(lowered) > 1 else device
    return ":".join(lowered)


TraceKey = tuple[str, DevicePath]


def trace_keys(name: str, *, schematic: bool) -> tuple[TraceKey, ...]:
    """Every key the trace ``name`` may stand for, however a build or
    simulator spells it: its function and the path to its node or device, an
    instance by the name it has where it was placed (a deck's card name, a
    sheet's reference). The one answer to which instance path a trace's name
    names; ``schematic`` for a result of a run of a schematic
    (``trace_names.from_schematic``).

    LTspice's ``V(xa:xin:mid)``, ngspice's ``v(xa.xin.mid)`` and a caller's
    ``V(xa.xin.mid)`` are all ``("v", ("xa", "xin", "mid"))``. A name of
    another form is its own key.

    A deck's trace has one key. LTspice writes a sheet's part by its reference
    (``Ix(x1:IN)``, ``Id(mb1:M1)``) and a card a directive on the sheet writes
    (``XMB2``) whole (``xmb2``; recorded: ``export/hier_plain_top_run``,
    ``export/sheet_part_names``). The name alone does not say which an
    instance of a schematic's run is, so each instance is read both ways and
    the name has a key for each reading, as written first
    (:func:`instance_readings`). Two results' traces are paired by these keys
    only through :func:`pair_traces`.
    """
    match = _TRACE.match(name.strip())
    if match is None:
        return (("", (fold_name(name.strip()),)),)
    function = fold_name(match.group(1))
    _, readings = _trace_paths(match.group(2), schematic=schematic)
    return tuple((function, reading) for reading in readings)


def _deck_key(name: str) -> TraceKey:
    """The one key of ``name`` read as a deck's run writes it, each instance
    its card (:func:`trace_keys` with no schematic): what a deck's own
    ``.save`` and ``.meas`` name, and what its cards are."""
    (key,) = trace_keys(name, schematic=False)
    return key


@dataclass(frozen=True)
class TracePairing:
    """Which trace of one result is which of another (:func:`pair_traces`), by
    index into each list."""

    pairs: tuple[tuple[int, int], ...]
    #: A trace of ``here`` not paired because its keys meet more than one
    #: trace of ``there``, or meet one trace that another trace here meets
    #: too: never guessed between. Each to the traces there it meets.
    ambiguous: Mapping[int, tuple[int, ...]]
    #: The same, from ``there``'s side.
    ambiguous_there: Mapping[int, tuple[int, ...]]


def pair_traces(
    here: Sequence[tuple[str, tuple[TraceKey, ...]]],
    there: Sequence[tuple[str, tuple[TraceKey, ...]]],
    *,
    same_spelling: bool,
) -> TracePairing:
    """Pair the traces of two results, each a name and its keys
    (:func:`trace_keys`). The one rule for pairing two results' traces.

    Two results of one build's spelling and one kind of run (both a
    schematic's or both a deck's: ``same_spelling``) name an instance alike,
    so a name both write, in any case, pairs first. The traces left pair by
    their keys: a trace here and one there are one when a key of each is the
    same and neither meets another trace so; a trace that meets more than
    one, or one another trace meets too, is not paired."""
    pairs: list[tuple[int, int]] = []
    left_here = list(range(len(here)))
    left_there = list(range(len(there)))
    if same_spelling:
        by_name: dict[str, list[int]] = {}
        for j, (name, _) in enumerate(there):
            by_name.setdefault(fold_name(name), []).append(j)
        mine: dict[str, list[int]] = {}
        for i, (name, _) in enumerate(here):
            mine.setdefault(fold_name(name), []).append(i)
        for name, indices in mine.items():
            theirs = by_name.get(name, [])
            if len(indices) == 1 and len(theirs) == 1:
                pairs.append((indices[0], theirs[0]))
        named_here = {i for i, _ in pairs}
        named_there = {j for _, j in pairs}
        left_here = [i for i in left_here if i not in named_here]
        left_there = [j for j in left_there if j not in named_there]
    index: dict[TraceKey, list[int]] = {}
    for j in left_there:
        for key in dict.fromkeys(there[j][1]):
            index.setdefault(key, []).append(j)
    meets = {
        i: tuple(dict.fromkeys(j for key in here[i][1] for j in index.get(key, ())))
        for i in left_here
    }
    met_by: dict[int, list[int]] = {}
    for i, found in meets.items():
        for j in found:
            met_by.setdefault(j, []).append(i)
    by_keys = [
        (i, found[0])
        for i, found in meets.items()
        if len(found) == 1 and len(met_by[found[0]]) == 1
    ]
    paired_here = {i for i, _ in by_keys}
    paired_there = {j for _, j in by_keys}
    return TracePairing(
        tuple(sorted(pairs + by_keys)),
        {i: found for i, found in meets.items() if found and i not in paired_here},
        {j: tuple(found) for j, found in met_by.items() if j not in paired_there},
    )


def owner_path(name: str, *, schematic: bool) -> DevicePath | None:
    """The device or instance an operating-point value's name belongs to, as
    the netlist's cards name it (:func:`card_path`): a device for
    ``@device[param]`` or ``Id(xa:xin:Mtail)``, the instance for a port
    current ``Ix(xa:out)``. None for a node voltage."""
    owner = _owner(name, schematic=schematic)
    return None if owner is None else owner.path


def current_device(name: str) -> str | None:
    """The device's own name a device current belongs to: ``mtail`` for
    ``Id(xa:xin:Mtail)`` on either build. None for a port current or any other
    name."""
    owner = _owner(name, schematic=False)
    if owner is None or owner.port or owner.param is not None:
        return None
    return owner.path[-1]


def _within(path: DevicePath, want: DevicePath) -> int | None:
    """Where ``want`` ends in ``path``, at its first place, or None."""
    if not want:
        return None
    for i in range(len(path) - len(want) + 1):
        if path[i : i + len(want)] == want:
            return i + len(want)
    return None


def _ending(path: DevicePath, want: DevicePath) -> int | None:
    """``len(path)`` when ``path`` ends with ``want``, else None."""
    return len(path) if want and path[-len(want) :] == want else None


def _equal(path: DevicePath, want: DevicePath) -> int | None:
    """``len(path)`` when ``path`` is ``want``, else None."""
    return len(path) if path == want else None


class AmbiguousName(ValueError):
    """A name that reaches more than one thing where one is needed, never
    chosen between: other readings of a name that matches nothing as the
    result writes it (an instance's X dropped, a table's split spelling)
    selecting different things, or a ``dev.param`` shorthand reaching more
    than one device. ``candidates`` names each, as the result writes it."""

    def __init__(self, wanted: str, candidates: Sequence[str]) -> None:
        self.wanted = wanted
        self.candidates = tuple(candidates)
        super().__init__(ambiguous_detail(wanted, self.candidates))


def ambiguous_detail(wanted: str, candidates: Sequence[str]) -> str:
    """What a refusal of a name :class:`AmbiguousName` raises for says: the
    one wording every reader gives."""
    return (
        f"{wanted!r} could be any of {', '.join(candidates)} in this result, and is not "
        "chosen between: name one as the result writes it."
    )


def _name_readings(want: DevicePath) -> list[DevicePath]:
    """The other readings of a name a caller writes: each segment with a
    leading X dropped or kept, as :func:`instance_readings` reads a result's
    instance written ``s`` as ``xs`` too. Any segment may be an instance (a
    selector names one as ``xin``); a device's own name does not start with X,
    the letter of a subcircuit instance. The name as written is not among them."""
    options = [
        (segment, segment[1:]) if len(segment) > 1 and segment.startswith("x") else (segment,)
        for segment in want
    ]
    return [reading for reading in itertools.product(*options) if reading != want]


def _select(
    wanted: str,
    owned: Sequence[tuple[str, _Owner]],
    want: DevicePath,
    match: Callable[[DevicePath, DevicePath], int | None],
    *,
    readings: bool,
    literal: Callable[[_Owner], bool] = lambda _owner: False,
) -> frozenset[str]:
    """The names of ``owned`` that ``wanted`` (its path ``want``) selects. The
    one rule every reader of a name inside subcircuits follows: the device
    selector, the ``dev.param`` shorthand and a path name. A device is one
    identity, its path with its own name, whether its table's name or its
    currents' names carry it, so a name selects all of a device or none of it.

    In order, the first step that selects anything answers: the name as the
    result writes a device (``literal``, or ``want`` matching to the end of a
    device's written path); the name as the result writes an instance; then
    each other reading: where the result's instances may be read otherwise
    (``readings``: a schematic's run, :func:`instance_readings`), the name
    with an instance's X dropped (:func:`_name_readings`). One reading matched as a part of a path is one selection,
    under however many parents it reaches (``xin`` under ``xa`` and ``xb``).
    Two other readings that select different things raise
    :class:`AmbiguousName`, naming the places."""

    def ends_a_device(owner: _Owner, path: DevicePath) -> bool:
        return not owner.port and match(owner.written, path) == len(owner.written)

    devices = frozenset(
        name for name, owner in owned if literal(owner) or ends_a_device(owner, want)
    )
    if devices:
        return devices
    found = frozenset(name for name, owner in owned if match(owner.written, want) is not None)
    if found:
        return found
    chosen: dict[frozenset[str], set[str]] = {}
    written = dict(owned)

    def take(hits: list[tuple[str, int]]) -> None:
        if hits:
            chosen.setdefault(frozenset(name for name, _ in hits), set()).update(
                ":".join(written[name].written[:end]) for name, end in hits
            )

    for reading in _name_readings(want) if readings else ():
        # A segment read without its X is an instance's, the letter of a
        # subcircuit instance: a reading whose last segment lost one names no
        # device's own name.
        take(
            [
                (name, end)
                for name, owner in owned
                if (end := match(owner.written, reading)) is not None
                and not (reading[-1] != want[-1] and ends_a_device(owner, reading))
            ]
        )
    if len(chosen) > 1:
        raise AmbiguousName(wanted, sorted(set().union(*chosen.values())))
    return next(iter(chosen), frozenset())


def section_sign_spellings(name: str) -> tuple[str, ...]:
    """The other names a result may give what ``name`` names when a segment
    of it carries LTspice's ``§`` (``R§Load``): the part's own name, which
    LTspice's results use (``I(Load)``, recorded: ``export/load_name_op``),
    then the name without the marker, which ngspice's copy of the deck gives
    it (``spice_lex_ops.section_sign_names``). None for a name without one."""
    if SECTION_SIGN not in name:
        return ()
    parts = re.split(r"([(),.:\s]+)", name)
    own = "".join(_own(part, 1) for part in parts)
    bare = "".join(_own(part, 0) for part in parts)
    return tuple(dict.fromkeys(spelled for spelled in (own, bare) if spelled != name))


def _own(segment: str, which: int) -> str:
    """``segment``'s name without the marker (``which`` 0) or its own (1)."""
    names = section_sign_names(segment)
    return names[which] if names else segment


def device_query(wanted: str, *, schematic: bool, among: Iterable[str]) -> Callable[[str], bool]:
    """A test of whether an operating-point value's name belongs to what
    ``wanted`` names: the device as the simulator spells it (``m.xa.xleaf.m0``,
    which ``inspect``'s hierarchy addresses use), its path or part of it
    (``mtail``, ``xin.mtail``, ``xa.xin.mtail``; dots or colons), or an
    instance it is inside, each name of ``among`` read by :func:`_select`:
    as the result writes it first, then by its readings, refused
    (:class:`AmbiguousName`) where those reach more than one instance.

    A name exported with LTspice's ``§`` (``R§Load``) names the part by the
    one of its names (:func:`section_sign_spellings`) that a name of ``among``,
    every name of the result, belongs to: ``Load`` in LTspice's results,
    ``RLoad`` in ngspice's. Where both are there, they are two parts and the
    name answers to neither, as ``trace_names.find_trace`` refuses it."""
    owned = [
        (name, owner) for name in among if (owner := _owner(name, schematic=schematic)) is not None
    ]

    def query(spelled: str) -> frozenset[str]:
        literal = fold_name(spelled.strip())
        return _select(
            spelled,
            owned,
            split_path(spelled),
            _within,
            readings=schematic,
            literal=lambda owner: fold_name(owner.text) == literal,
        )

    spellings = section_sign_spellings(wanted)
    if not spellings:
        selected = query(wanted)
    else:
        found = [chosen for chosen in map(query, (wanted, *spellings)) if chosen]
        selected = found[0] if len(found) == 1 else frozenset()
    return lambda name: name in selected


def find_device_param(
    names: Iterable[str], device: str, param: str, *, schematic: bool
) -> str | None:
    """The one name among ``names`` that holds ``param`` of ``device``: the
    device as the simulator spells it, or the end of its path (``x1.mn`` for
    ``MN`` inside ``X1``, wherever ``X1`` is), whichever build or simulator
    wrote it, read by :func:`_select`. None when there is not exactly one;
    :class:`AmbiguousName` where the readings reach more than one instance."""
    asked = (device, *section_sign_spellings(device))
    literals = {fold_name(spelled) for spelled in asked}
    wants = [want for spelled in asked if (want := split_path(spelled))]
    owned = [
        (name, owner)
        for name in names
        if (owner := _param_owner(name, schematic=schematic)) is not None
        and owner.param is not None
        and fold_name(owner.param) == fold_name(param)
    ]

    found: frozenset[str] = frozenset()
    for want in wants:
        found = _select(
            device,
            owned,
            want,
            _ending,
            readings=schematic,
            literal=lambda owner: fold_name(owner.text) in literals,
        )
        if found:
            break
    # One value needs one device: a name that reaches more is refused, naming
    # each device it reaches.
    if len(found) > 1:
        reached = dict(owned)
        raise AmbiguousName(device, sorted({":".join(reached[name].written) for name in found}))
    return next(iter(found)) if found else None


@dataclass(frozen=True)
class DeckSignal:
    """What a run's reader makes of a signal a deck names in a ``.save`` or a
    ``.meas`` (:func:`deck_signal`).

    ``key`` is the trace it stores or reads (:func:`trace_keys`, the reading
    of a deck's own names: its instances are its cards), None when
    it stores or reads none; ``why`` says why it is None, or why the reading
    is not established, in which case ``established`` is False and ``key``
    is None too. ``spelled`` is the name as the reader spells it, where the
    deck spelled it otherwise and the reader's spelling is known.
    """

    key: TraceKey | None
    why: str | None = None
    established: bool = True
    spelled: str | None = None


#: Where LTspice's spelling of a name inside subcircuit instances is
#: recorded, for a ``.save`` and a ``.meas``.
_SPELLING_RECORDED = (
    "recorded: raw/save_subckt_names*, deck/meas_subckt_node_*: LTspice "
    "stores and measures a node inside instances only spelled with each "
    "instance's X (xa:xin:mid)"
)


def deck_signal(
    text: str,
    naming: Naming,
    instances: Collection[str],
    *,
    saved: bool,
    marked: Collection[str] = (),
) -> DeckSignal:
    """What ``naming``'s reader stores for ``text`` named in a ``.save``
    (``saved``), or reads for it named in a ``.meas``, in a deck whose
    top-level subcircuit instances are ``instances``, folded
    (:func:`fold_name`), with the own names of those LTspice exported with a
    ``§`` in ``marked`` (``U1`` for ``X§U1``, whose name in ``instances`` is
    ``xu1``).

    A name outside every subcircuit is stored and read as written, in any
    ASCII case. A path through instances:

    - ngspice stores a path spelled with dots; a ``.save`` of one spelled
      with colons stores nothing (ngspice-42, measured). A ``.meas`` of a
      colon path is read as the dotted path the run stores, as every reader
      of the result reads it; ngspice's own ``.meas`` does not parse it
      ("can't parse 'x1:mid': ignored", measured), but a run in batch mode
      with a raw evaluates no top-level ``.meas`` (lint
      ``meas-ngspice-batch``), so the server's reading is the one that counts.
    - LTspice stores and measures a path only in its own spelling
      (:data:`_SPELLING_RECORDED`), whose first segment must name an instance
      of the deck. Otherwise it stores and reads nothing for it. A dotted
      path in an LTspice deck, and a segment that names an instance in both
      spellings or one exported with a ``§``, are not recorded: the reading
      is not established.
    """
    # A probe's spaces are no part of its name: ``v( a )`` is ``v(a)``.
    text = re.sub(r"\s+", "", text)
    match = _TRACE.match(text)
    if match is None:
        return DeckSignal(_deck_key(text))
    function, node = match.group(1), match.group(2).strip()
    if ":" not in node and "." not in node:
        return DeckSignal(_deck_key(text))
    if naming.family == "ngspice":
        if ":" in node and saved:
            dotted = f"{function}({node.replace(':', '.')})"
            return DeckSignal(
                None,
                "ngspice stores a name inside subcircuit instances only spelled with dots: "
                f"a .save of {text.strip()} stores nothing (ngspice-42, measured)",
                spelled=dotted,
            )
        return DeckSignal(_deck_key(text))
    if naming.family != "ltspice":
        return DeckSignal(
            None,
            f"how {naming.family or 'this simulator'} spells a name inside subcircuit "
            "instances is not modelled",
            established=False,
        )
    if ":" not in node:
        return DeckSignal(
            None,
            "whether LTspice reads a name inside subcircuit instances spelled with dots "
            "as one spelled with colons is not recorded",
            established=False,
        )
    first = fold_name(node.split(":", 1)[0])
    with_x = first in instances
    without_x = f"x{first}" in instances
    if first in {fold_name(name) for name in marked} or (with_x and without_x):
        return DeckSignal(
            None,
            f"{first!r} names more than one instance of the deck as LTspice spells it, "
            "or one exported with a §, and which one it reads is not recorded",
            established=False,
        )
    if not with_x and not without_x and not saved:
        return DeckSignal(
            None,
            f"{text} names no instance of the deck ({first!r} or {('x' + first)!r}), "
            f"so LTspice measures nothing for it ({_SPELLING_RECORDED})",
        )
    if with_x:
        return DeckSignal(_deck_key(text))
    spelled = None
    if with_x or without_x:
        key = _deck_key(text)
        *scope, name = key[1]
        spelled = f"{function}({spelled_name(scope, name, naming)})"
    names = (
        f"names nothing; it is spelled {spelled}"
        if spelled is not None
        else f"names no instance of the deck ({first!r} as {naming.read_as} spells it)"
    )
    return DeckSignal(
        None,
        f"to {naming.read_as} {text} {names}, and it stores and measures nothing for it "
        f"({_SPELLING_RECORDED})",
        spelled=spelled,
    )


def find_trace_by_path(names: Iterable[str], signal: str, *, schematic: bool) -> str | None:
    """The one trace among ``names`` that ``signal`` names by a path through
    subcircuit instances, as LTspice writes it, read by :func:`_select`
    (as written first, then by the readings of :func:`instance_readings`):
    ``V(xa.xin.mid)`` is LTspice's ``V(xa:xin:mid)``. None when ``signal`` names no such path or
    not exactly one trace; :class:`AmbiguousName` where the readings reach
    more than one."""
    if _TRACE.match(signal.strip()) is None:
        return None
    function, want = _deck_key(signal)
    if len(want) < 2:
        return None
    # Every match ends with the path's last segment: a cheap test first.
    tail = f"{want[-1]})"
    owned = []
    for name in names:
        match = _TRACE.match(name.strip())
        if match is None or not fold_name(name).endswith(tail):
            continue
        if fold_name(match.group(1)) != function:
            continue
        written, readings = _trace_paths(match.group(2), schematic=schematic)
        owned.append((name, _Owner(name, written, written, readings)))
    found = _select(signal, owned, want, _equal, readings=schematic)
    return next(iter(found)) if len(found) == 1 else None


def path_text(path: DevicePath) -> str:
    """A device path as a caller writes it: ``xa.xin.mtail``."""
    return ".".join(path)


def device_names(
    table_names: Iterable[str], raw_traces: Iterable[str], *, schematic: bool
) -> dict[str, dict[str, str | None]]:
    """Each device's name in the log's device table and in the raw's currents.

    ``table_names`` are the table's device names (``xa:xin:mtail``),
    ``raw_traces`` every trace name of the raw. A device the table lists with
    no current in the raw has ``raw`` None, as a device inside a subcircuit
    with currents and no table entry has ``op_table`` None. Port currents name
    an instance, not a device, and are left out, as is a top-level part with
    no table entry, whose name is the same everywhere.
    """
    names: dict[str, dict[str, str | None]] = {}
    for name in table_names:
        entry = names.setdefault(
            path_text(table_device_path(name)), {"op_table": None, "raw": None}
        )
        entry["op_table"] = name
    for trace in raw_traces:
        owner = _owner(trace, schematic=schematic)
        if owner is None or owner.port or owner.param is not None:
            continue
        key = path_text(owner.path)
        if key in names or len(owner.path) > 1:
            names.setdefault(key, {"op_table": None, "raw": None})["raw"] = owner.text
    return dict(sorted(names.items()))
