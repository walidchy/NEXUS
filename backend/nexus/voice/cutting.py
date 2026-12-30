"""A network in the ONNX format, cut at values inside it, so that each piece can be run by itself.

The file is a tree of fields (protocol buffers). Only the names in it are read. Nodes and weights are copied as they are, so
no library is needed for it, and what the pieces compute is to the last bit what the whole would.
"""

from collections.abc import Iterable, Iterator, Sequence

_MODEL_GRAPH = 7
_NODE, _GRAPH_NAME, _WEIGHT, _IN, _OUT = 1, 2, 5, 11, 12
_FLOAT, _BOOL = 1, 9
# What decides between a value that is given and the one that the network makes itself.
TOLD = "told"

Bytes = memoryview


def _number(data: Bytes, at: int) -> tuple[int, int]:
    value = shift = 0
    while True:
        byte = data[at]
        value |= (byte & 0x7F) << shift
        at, shift = at + 1, shift + 7
        if byte < 0x80:
            return value, at


def _fields(data: Bytes) -> Iterator[tuple[int, Bytes, Bytes]]:
    """Each field with its number, what it holds, and itself as it stands in the file."""
    at = 0
    while at < len(data):
        begin = at
        tag, at = _number(data, at)
        kind = tag & 7
        if kind == 2:
            size, at = _number(data, at)
        elif kind == 0:
            _, end = _number(data, at)
            size = end - at
        else:
            size = {1: 8, 5: 4}[kind]
        yield tag >> 3, data[at : at + size], data[begin : at + size]
        at += size


def _written(number: int) -> bytes:
    out = bytearray()
    while number > 0x7F:
        out.append(number & 0x7F | 0x80)
        number >>= 7
    return bytes([*out, number])


def _field(number: int, held: bytes | Bytes) -> bytes:
    return b"".join((_written(number << 3 | 2), _written(len(held)), held))


def _named(data: Bytes, number: int) -> str:
    return next(str(held, "utf-8") for field, held, _ in _fields(data) if field == number)


def told(name: str) -> str:
    """What the value is called that may be given in the place of this one."""
    return f"{name}/told"


def _either(name: str, node: Bytes) -> bytes:
    """The node that makes this value, and behind it one that takes what was told in its place, if anything was."""
    own = f"{name}/own"
    _, held, _ = next(_fields(node))
    renamed = b"".join(
        _field(2, own.encode()) if part == 2 and str(text, "utf-8") == name else bytes(whole)
        for part, text, whole in _fields(held)
    )
    takes = b"".join(_field(1, one.encode()) for one in (TOLD, told(name), own))
    return _field(_NODE, renamed) + _field(_NODE, takes + _field(2, name.encode()) + _field(4, b"Where"))


def _value(name: str, kind: int = _FLOAT) -> bytes:
    """A value of numbers, or of yes and no, of any shape."""
    tensor = _written(1 << 3) + _written(kind)
    return _field(1, name.encode()) + _field(2, _field(1, tensor))


class Network:
    def __init__(self, file: bytes) -> None:
        self._around: list[Bytes] = []
        self._nodes: list[tuple[list[str], Bytes]] = []
        self._weights: dict[str, Bytes] = {}
        self._made_by: dict[str, int] = {}
        self._given: dict[str, Bytes] = {}
        for number, held, whole in _fields(memoryview(file)):
            if number == _MODEL_GRAPH:
                self._read(held)
            else:
                self._around.append(whole)

    def _read(self, graph: Bytes) -> None:
        for number, held, whole in _fields(graph):
            if number == _NODE:
                needs = []
                for part, text, _ in _fields(held):
                    if part == 1:
                        needs.append(str(text, "utf-8"))
                    elif part == 2:
                        self._made_by[str(text, "utf-8")] = len(self._nodes)
                self._nodes.append((needs, whole))
            elif number == _WEIGHT:
                self._weights[_named(held, 8)] = whole
            elif number == _IN:
                self._given[_named(held, 1)] = whole

    @property
    def values(self) -> list[str]:
        """The names of everything it computes on the way, in that order."""
        return list(self._made_by)

    def between(self, given: Iterable[str], wanted: Sequence[str], either: Iterable[str] = ()) -> bytes:
        """The network that makes the wanted values out of these, and out of what the whole one is given. The values in
        `either` it makes itself, or takes as they are told: `TOLD` says which."""
        given = set(given)
        instead = {self._made_by[name]: name for name in either}
        needed: set[int] = set()
        weights: dict[str, Bytes] = {}
        inputs: dict[str, bytes | Bytes] = {}
        todo = list(wanted)
        while todo:
            name = todo.pop()
            if name in given:
                inputs[name] = _field(_IN, _value(name))
            elif name in self._weights:
                weights[name] = self._weights[name]
            elif name in self._given:
                inputs[name] = self._given[name]
            elif name and (maker := self._made_by[name]) not in needed:
                needed.add(maker)
                todo += self._nodes[maker][0]
        for name in instead.values():
            inputs[told(name)] = _field(_IN, _value(told(name)))
        if instead:
            inputs[TOLD] = _field(_IN, _value(TOLD, _BOOL))
        nodes = (
            _either(instead[index], self._nodes[index][1]) if index in instead else self._nodes[index][1]
            for index in sorted(needed)
        )
        graph = b"".join(
            (
                *nodes,
                _field(_GRAPH_NAME, b"part"),
                *weights.values(),
                *inputs.values(),
                *(_field(_OUT, _value(name)) for name in wanted),
            )
        )
        return b"".join((*self._around, _field(_MODEL_GRAPH, graph)))
