from itertools import chain
from typing import Any, Iterable, Iterator, NamedTuple, Optional

from latex2mathml import commands
from latex2mathml.exceptions import (
    DenominatorNotFoundError,
    DoubleSubscriptsError,
    DoubleSuperscriptsError,
    ExtraLeftOrMissingRightError,
    InvalidAlignmentError,
    InvalidStyleForGenfracError,
    InvalidWidthError,
    LimitsMustFollowMathOperatorError,
    MissingEndError,
    MissingSuperScriptOrSubscriptError,
    NoAvailableTokensError,
    NumeratorNotFoundError,
)
from latex2mathml.symbols_parser import convert_symbol
from latex2mathml.tokenizer import tokenize

MULTIPRIMES = "multiprimes"
MAX_MACRO_DEPTH = 100
# What ends a cell or a row of a table. A script after one has an empty base; in a table's body, \over and \color
# also stop at one.
CELL_BOUNDARIES = ("&", commands.DOUBLEBACKSLASH, commands.CARRIAGERETURN, commands.HLINE, commands.HDASHLINE)


class Node(NamedTuple):
    token: str
    children: Optional[tuple[Any, ...]] = None
    delimiter: Optional[str] = None
    alignment: Optional[str] = None
    text: Optional[str] = None
    attributes: Optional[dict[str, str]] = None
    modifier: Optional[str] = None


class _Tokens(Iterator[str]):
    """The tokens left to read, and those put back to be read before them.

    A cell boundary inside a macro's expansion can end a walk before the expansion is read; what is left of the
    expansion is put back here, with its expansion depth, and read next by the walk that goes on with the table.
    """

    def __init__(self, tokens: Iterable[str]) -> None:
        self._tokens = iter(tokens)
        self._put_back: list[tuple[str, int]] = []
        self.depth = 0  # the expansion depth of the last token read if it was put back, otherwise 0

    def __next__(self) -> str:
        if self._put_back:
            token, self.depth = self._put_back.pop()
            return token
        self.depth = 0
        return next(self._tokens)

    def put_back(self, tokens: Iterable[tuple[str, int]]) -> None:
        """Put tokens, each with its expansion depth, back in front of the rest, in their order."""
        self._put_back.extend(reversed(list(tokens)))

    def pending(self) -> list[tuple[str, int]]:
        """The tokens put back and not yet read, in their order."""
        return self._put_back[::-1]


def walk(data: str, display: str = "inline", macros: Optional[dict[str, tuple[list[str], int]]] = None) -> list[Node]:
    tokens = _Tokens(tokenize(data))
    block = display == "block"
    return _walk(tokens, block=block, macros={} if macros is None else macros)


def _walk(
    tokens: _Tokens,
    terminator: Optional[str] = None,
    limit: int = 0,
    block: bool = False,
    macros: Optional[dict[str, tuple[list[str], int]]] = None,
    depth: int = 0,
    cells: bool = False,
    stops: tuple[str, ...] = (),
) -> list[Node]:
    """Walk the tokens up to the terminator, the limit's number of nodes, or one of the stops.

    cells is true when the walk reads a table's body or the rest of one of its cells. A cell boundary then ends what
    \\over takes as its numerator, and the walks that read the rest of a cell (the argument of \\color and the
    denominator of \\over) stop at one. Outside a table these read on across a line break, as pdflatex does.
    """
    _macros = {} if macros is None else macros
    cell_stops = CELL_BOUNDARIES if cells else ()
    group: list[Node] = []
    token: str
    has_available_tokens = False
    for token in tokens:
        has_available_tokens = True
        if token == terminator:
            delimiter = None
            if terminator == commands.RIGHT:
                delimiter = next(tokens)
            group.append(Node(token=token, delimiter=delimiter))
            break
        elif token in stops:
            group.append(Node(token=token))
            break
        elif (token == commands.RIGHT != terminator) or (token == commands.MIDDLE and terminator != commands.RIGHT):
            raise ExtraLeftOrMissingRightError
        elif token == commands.LEFT:
            delimiter = next(tokens)
            children = tuple(
                _walk(tokens, terminator=commands.RIGHT, macros=_macros)
            )  # make \right as a child of \left
            if len(children) == 0 or children[-1].token != commands.RIGHT:
                raise ExtraLeftOrMissingRightError
            node = Node(token=token, children=children, delimiter=delimiter)
        elif token == commands.OPENING_BRACE:
            children = tuple(_walk(tokens, terminator=commands.CLOSING_BRACE, macros=_macros))
            if len(children) and children[-1].token == commands.CLOSING_BRACE:
                children = children[:-1]
            node = Node(token=commands.BRACES, children=children)
        elif token in (commands.SUBSCRIPT, commands.SUPERSCRIPT):
            # the left operand is empty at the start of a group, a cell or a row
            previous = Node(token="") if _at_cell_start(group) else group.pop()

            if token == previous.token == commands.SUBSCRIPT:
                raise DoubleSubscriptsError
            if (token == previous.token == commands.SUPERSCRIPT) and (
                previous.children is not None
                and len(previous.children) >= 2
                and previous.children[1].token != commands.PRIME
            ):
                raise DoubleSuperscriptsError

            modifier = None
            if previous.token in (commands.LIMITS, commands.NOLIMITS):
                modifier = previous.token
                if _at_cell_start(group):
                    raise LimitsMustFollowMathOperatorError
                previous = group.pop()
                if not previous.token.startswith("\\"):  # TODO: Complete list of operators
                    raise LimitsMustFollowMathOperatorError
            elif block and previous.token in (commands.SUMMATION, commands.PRODUCT):
                # block summation and product should result in limited sub/sup
                modifier = commands.LIMITS

            if token == commands.SUBSCRIPT and previous.token == commands.SUPERSCRIPT and previous.children is not None:
                children = tuple(_walk(tokens, terminator=terminator, limit=1, macros=_macros))
                node = Node(
                    token=commands.SUBSUP,
                    children=(previous.children[0], *children, previous.children[1]),
                    modifier=previous.modifier,
                )
            elif (
                token == commands.SUPERSCRIPT and previous.token == commands.SUBSCRIPT and previous.children is not None
            ):
                children = tuple(_walk(tokens, terminator=terminator, limit=1, macros=_macros))
                node = Node(token=commands.SUBSUP, children=(*previous.children, *children), modifier=previous.modifier)
            elif (
                token == commands.SUPERSCRIPT
                and previous.token == commands.SUPERSCRIPT
                and previous.children is not None
                and previous.children[1].token == commands.PRIME
            ):
                children = tuple(_walk(tokens, terminator=terminator, limit=1, macros=_macros))

                node = Node(
                    token=commands.SUPERSCRIPT,
                    children=(
                        previous.children[0],
                        Node(token=commands.BRACES, children=(previous.children[1], *children)),
                    ),
                    modifier=previous.modifier,
                )
            else:
                try:
                    children = tuple(_walk(tokens, terminator=terminator, limit=1, macros=_macros))
                except NoAvailableTokensError:
                    raise MissingSuperScriptOrSubscriptError
                if previous.token in (commands.OVERBRACE, commands.UNDERBRACE):
                    modifier = previous.token
                node = Node(token=token, children=(previous, *children), modifier=modifier)
        elif token == commands.APOSTROPHE:
            # the left operand is empty at the start of a group, a cell or a row
            previous = Node(token="") if _at_cell_start(group) else group.pop()

            prev_is_super_with_children = (
                previous.token == commands.SUPERSCRIPT and previous.children is not None and len(previous.children) >= 2
            )
            prev_prime = previous.children[1] if prev_is_super_with_children and previous.children else None
            prev_is_prime_token = prev_prime is not None and (
                prev_prime.token in commands.PRIME_UPGRADE
                or prev_prime.token == commands.QPRIME
                or prev_prime.token == MULTIPRIMES
            )

            if prev_is_super_with_children and not prev_is_prime_token:
                raise DoubleSuperscriptsError

            if prev_is_prime_token and previous.children is not None and prev_prime is not None:
                if prev_prime.token in commands.PRIME_UPGRADE:
                    new_prime = Node(token=commands.PRIME_UPGRADE[prev_prime.token])
                elif prev_prime.token == commands.QPRIME:
                    new_prime = Node(token=MULTIPRIMES, text="5")
                else:
                    new_prime = Node(token=MULTIPRIMES, text=str(int(prev_prime.text or "0") + 1))
                node = Node(token=commands.SUPERSCRIPT, children=(previous.children[0], new_prime))
            elif previous.token == commands.SUBSCRIPT and previous.children is not None:
                node = Node(
                    token=commands.SUBSUP,
                    children=(*previous.children, Node(token=commands.PRIME)),
                    modifier=previous.modifier,
                )
            else:
                node = Node(token=commands.SUPERSCRIPT, children=(previous, Node(token=commands.PRIME)))
        elif token in commands.COMMANDS_WITH_TWO_PARAMETERS:
            children = tuple(_walk(tokens, terminator=terminator, limit=2, macros=_macros))
            if token in (commands.OVERSET, commands.STACKREL, commands.UNDERSET):
                children = children[::-1]
            node = Node(token=token, children=children)
        elif token in commands.COMMANDS_WITH_ONE_PARAMETER or (
            token.startswith(commands.MATH) and token not in commands.MATH_NON_FONT_COMMANDS
        ):
            children = tuple(_walk(tokens, terminator=terminator, limit=1, macros=_macros))
            node = Node(token=token, children=children)
        elif token == commands.NOT:
            try:
                next_node = tuple(_walk(tokens, terminator=terminator, limit=1, macros=_macros))[0]
                if next_node.token.startswith("\\"):
                    negated_symbol = r"\n" + next_node.token[1:]
                    symbol = convert_symbol(negated_symbol)
                    if symbol:
                        node = Node(token=negated_symbol)
                        group.append(node)
                        continue
                node = Node(token=token)
                group.extend((node, next_node))
                continue
            except NoAvailableTokensError:
                node = Node(token=token)
        elif token in commands.EXTENSIBLE_ARROWS:
            children = tuple(_walk(tokens, terminator=terminator, limit=1, macros=_macros))
            if children[0].token == commands.OPENING_BRACKET:
                children = (
                    Node(
                        token=commands.BRACES,
                        children=tuple(_walk(tokens, terminator=commands.CLOSING_BRACKET, macros=_macros))[:-1],
                    ),
                    *tuple(_walk(tokens, terminator=terminator, limit=1, macros=_macros)),
                )
            node = Node(token=token, children=children)
        elif token in (commands.HSKIP, commands.HSPACE, commands.KERN, commands.MKERN, commands.MSKIP, commands.MSPACE):
            children = tuple(_walk(tokens, terminator=terminator, limit=1, macros=_macros))
            node = Node(token=token, attributes={"width": _unwrap_token(children[0])})
        elif token in (commands.RAISE, commands.LOWER, commands.MOVELEFT, commands.MOVERIGHT):
            dim_children = tuple(_walk(tokens, terminator=terminator, limit=1, macros=_macros))
            dim = _unwrap_token(dim_children[0]) if dim_children else "0"
            children = tuple(_walk(tokens, terminator=terminator, limit=1, macros=_macros))
            if token == commands.RAISE:
                attributes = {"voffset": dim, "height": f"+{dim}", "depth": f"-{dim}"}
            elif token == commands.LOWER:
                attributes = {"voffset": f"-{dim}", "height": f"-{dim}", "depth": f"+{dim}"}
            elif token == commands.MOVELEFT:
                attributes = {"lspace": f"-{dim}"}
            else:
                attributes = {"lspace": dim}
            node = Node(token=token, children=children, attributes=attributes)
        elif token == commands.RULE:
            dims = []
            for _ in range(2):
                arg = tuple(_walk(tokens, terminator=terminator, limit=1, macros=_macros))[0]
                dims.append(_unwrap_token(arg))
            node = Node(token=token, attributes={"width": dims[0], "height": dims[1]})
        elif token == commands.SMASH:
            children = tuple(_walk(tokens, terminator=terminator, limit=1, macros=_macros))
            attributes = {"height": "0px", "depth": "0px"}
            if children[0].token == commands.OPENING_BRACKET:
                opt = tuple(_walk(tokens, terminator=commands.CLOSING_BRACKET, macros=_macros))[:-1]
                if opt and opt[0].token == "b":
                    attributes = {"depth": "0px"}
                elif opt and opt[0].token == "t":
                    attributes = {"height": "0px"}
                children = tuple(_walk(tokens, terminator=terminator, limit=1, macros=_macros))
            node = Node(token=token, children=children, attributes=attributes)
        elif token == commands.TEXTCOLOR:
            color = next(tokens)
            children = tuple(_walk(tokens, terminator=terminator, limit=1, macros=_macros))
            node = Node(token=commands.COLOR, children=children, attributes={"mathcolor": color})
        elif token in (commands.COLORBOX, commands.FCOLORBOX):
            arg_count = 3 if token == commands.FCOLORBOX else 2
            args = []
            for _ in range(arg_count):
                arg_node = tuple(_walk(tokens, terminator=terminator, limit=1, macros=_macros))[0]
                args.append("".join(c.token for c in arg_node.children) if arg_node.children else "")
            if token == commands.FCOLORBOX:
                attributes = {"mathbackground": args[1], "border-color": args[0]}
            else:
                attributes = {"mathbackground": args[0]}
            node = Node(token=token, text=args[-1], attributes=attributes)
        elif token == commands.COLOR:
            attributes = {"mathcolor": next(tokens)}
            children = tuple(_walk(tokens, terminator=terminator, macros=_macros, cells=cells, stops=cell_stops))
            sibling = None
            if len(children) and children[-1].token in (terminator, *cell_stops):
                children, sibling = children[:-1], children[-1]
            group.append(Node(token=token, children=children, attributes=attributes))
            if sibling is None or sibling.token == terminator or sibling.token in stops:
                group.extend(() if sibling is None else (sibling,))
                break
            node = sibling  # a boundary of the table whose body this walk reads: its next cell follows
        elif token in (commands.LEFTROOT, commands.UPROOT):
            # Consume the numeric argument but discard — MathML has no root index positioning
            tuple(_walk(tokens, terminator=terminator, limit=1, macros=_macros))
            continue
        elif token == commands.MATHCHOICE:
            choices = tuple(_walk(tokens, terminator=terminator, limit=4, macros=_macros))
            # In block (display) mode use arg 0, in inline (text) mode use arg 1
            choice = choices[0] if block else choices[1]
            if choice.children:
                for child in choice.children:
                    group.append(child)
            else:
                group.append(choice)
            continue
        elif token in (commands.CLASS, commands.STYLE):
            attr_name = "class" if token == commands.CLASS else "style"
            attributes = {attr_name: next(tokens)}
            next_node = tuple(_walk(tokens, terminator=terminator, limit=1, macros=_macros))[0]
            node = next_node._replace(attributes=attributes)
        elif token in (
            *commands.BIG.keys(),
            *commands.BIG_OPEN_CLOSE.keys(),
            commands.CLAP,
            commands.EMPH,
            commands.FBOX,
            commands.HBOX,
            commands.LLAP,
            commands.MBOX,
            commands.MIDDLE,
            commands.RLAP,
            commands.TAG,
            commands.TAGSTAR,
            commands.TEXT,
            commands.TEXTBF,
            commands.TEXTIT,
            commands.TEXTMD,
            commands.TEXTNORMAL,
            commands.TEXTRM,
            commands.TEXTSF,
            commands.TEXTTT,
            commands.TEXTUP,
            commands.VERB,
        ):
            node = Node(token=token, text=next(tokens))
        elif token == commands.HREF:
            attributes = {"href": next(tokens)}
            children = tuple(_walk(tokens, terminator=terminator, limit=1, macros=_macros))
            node = Node(token=token, children=children, attributes=attributes)
        elif token in (
            commands.ABOVE,
            commands.ATOP,
            commands.ABOVEWITHDELIMS,
            commands.ATOPWITHDELIMS,
            commands.BRACE,
            commands.BRACK,
            commands.CHOOSE,
            commands.OVER,
        ):
            attributes = None
            delimiter = None

            if token == commands.ABOVEWITHDELIMS:
                delimiter = next(tokens).lstrip("\\") + next(tokens).lstrip("\\")
            elif token == commands.ATOPWITHDELIMS:
                attributes = {"linethickness": "0"}
                delimiter = next(tokens).lstrip("\\") + next(tokens).lstrip("\\")
            elif token == commands.BRACE:
                delimiter = "{}"
            elif token == commands.BRACK:
                delimiter = "[]"
            elif token == commands.CHOOSE:
                delimiter = "()"

            if token in (commands.ABOVE, commands.ABOVEWITHDELIMS):
                dimension_node = tuple(_walk(tokens, terminator=terminator, limit=1, macros=_macros))[0]
                dimension = _unwrap_token(dimension_node)
                attributes = {"linethickness": dimension}
            elif token in (commands.ATOP, commands.BRACE, commands.BRACK, commands.CHOOSE):
                attributes = {"linethickness": "0"}

            denominator = tuple(_walk(tokens, terminator=terminator, macros=_macros, cells=cells, stops=cell_stops))

            sibling = None
            if len(denominator) and denominator[-1].token in (terminator, *cell_stops):
                denominator, sibling = denominator[:-1], denominator[-1]
            start = _cell_start(group) if cells else 0
            numerator = group[start:]

            # an operand is empty when nothing comes before or after the command in its cell, as LaTeX reads it
            if len(denominator) == 0:
                if token in (commands.BRACE, commands.BRACK) or cells:
                    denominator = (Node(token=commands.BRACES, children=()),)
                else:
                    raise DenominatorNotFoundError
            if len(numerator) == 0:
                if token in (commands.BRACE, commands.BRACK) or cells:
                    numerator = [Node(token=commands.BRACES, children=())]
                else:
                    raise NumeratorNotFoundError
            if len(denominator) > 1:
                denominator = (Node(token=commands.BRACES, children=denominator),)

            if len(numerator) == 1:
                children = (*numerator, *denominator)
            else:
                children = (Node(token=commands.BRACES, children=tuple(numerator)), *denominator)
            group = [
                *group[:start],
                Node(token=commands.FRAC, children=children, attributes=attributes, delimiter=delimiter),
            ]
            if sibling is None or sibling.token == terminator or sibling.token in stops:
                group.extend(() if sibling is None else (sibling,))
                break
            node = sibling  # a boundary of the table whose body this walk reads: its next cell follows
        elif token == commands.SQRT:
            root_nodes = None
            next_node = tuple(_walk(tokens, limit=1, macros=_macros))[0]
            if next_node.token == commands.OPENING_BRACKET:
                root_nodes = tuple(_walk(tokens, terminator=commands.CLOSING_BRACKET, macros=_macros))[:-1]
                next_node = tuple(_walk(tokens, limit=1, macros=_macros))[0]
                if len(root_nodes) > 1:
                    root_nodes = (Node(token=commands.BRACES, children=root_nodes),)

            if root_nodes:
                node = Node(token=commands.ROOT, children=(next_node, *root_nodes))
            else:
                node = Node(token=token, children=(next_node,))
        elif token == commands.ROOT:
            root_nodes = tuple(_walk(tokens, terminator=r"\of", macros=_macros))[:-1]
            next_node = tuple(_walk(tokens, limit=1, macros=_macros))[0]
            if len(root_nodes) > 1:
                root_nodes = (Node(token=commands.BRACES, children=root_nodes),)
            if root_nodes:
                node = Node(token=token, children=(next_node, *root_nodes))
            else:
                node = Node(token=token, children=(next_node, Node(token=commands.BRACES, children=())))
        elif token in commands.MATRICES:
            following = next(tokens, None)
            if following is None:
                raise NoAvailableTokensError
            if following == commands.OPENING_BRACE:
                # the braced argument is the table's body, as for \begin{matrix}; an empty one stays an empty group
                children = tuple(_walk(tokens, terminator=commands.CLOSING_BRACE, macros=_macros, cells=True))
                if len(children) and children[-1].token == commands.CLOSING_BRACE:
                    children = children[:-1]
                node = Node(token=token, children=children or (Node(token=commands.BRACES, children=()),), alignment="")
            else:
                tokens.put_back([(following, tokens.depth)])
                children = tuple(_walk(tokens, terminator=terminator, macros=_macros, cells=True))
                sibling = None
                if len(children) and children[-1].token == terminator:
                    children, sibling = children[:-1], children[-1]
                if len(children) == 1 and children[0].token == commands.BRACES and children[0].children:
                    children = children[0].children
                if sibling is not None:
                    group.extend([Node(token=token, children=children, alignment=""), sibling])
                    break
                node = Node(token=token, children=children, alignment="")
        elif token == commands.GENFRAC:
            delimiter = next(tokens).lstrip("\\") + next(tokens).lstrip("\\")
            dimension_node, style_node = tuple(_walk(tokens, terminator=terminator, limit=2, macros=_macros))
            dimension = _unwrap_token(dimension_node)
            style = _get_style(style_node)
            attributes = {"linethickness": dimension}
            children = tuple(_walk(tokens, terminator=terminator, limit=2, macros=_macros))
            group.extend(
                [Node(token=style), Node(token=token, children=children, delimiter=delimiter, attributes=attributes)]
            )
            break
        elif token == commands.SIDESET:
            left, right, operator = tuple(_walk(tokens, terminator=terminator, limit=3, macros=_macros))
            left_token, left_children = _make_subsup(left)
            right_token, right_children = _make_subsup(right)
            attributes = {"movablelimits": "false"}
            node = Node(
                token=token,
                children=(
                    Node(
                        token=left_token,
                        children=(
                            Node(
                                token=commands.VPHANTOM,
                                children=(
                                    Node(token=operator.token, children=operator.children, attributes=attributes),
                                ),
                            ),
                            *left_children,
                        ),
                    ),
                    Node(
                        token=right_token,
                        children=(
                            Node(token=operator.token, children=operator.children, attributes=attributes),
                            *right_children,
                        ),
                    ),
                ),
            )
        elif token == commands.SKEW:
            width_node, child = tuple(_walk(tokens, terminator=terminator, limit=2, macros=_macros))
            width = width_node.token
            if width == commands.BRACES:
                if width_node.children is None or len(width_node.children) == 0:
                    raise InvalidWidthError
                width = width_node.children[0].token
            if not width.isdigit():
                raise InvalidWidthError
            node = Node(token=token, children=(child,), attributes={"width": f"{0.0555 * int(width):.3f}em"})
        elif token.startswith(commands.BEGIN):
            node = _get_environment_node(token, tokens, macros=_macros, block=block)
        elif token == commands.NEWCOMMAND:
            _parse_newcommand(tokens, _macros)
            continue
        elif token == commands.DEF:
            _parse_def(tokens, _macros)
            continue
        elif token == commands.DECLAREMATHOPERATOR:
            _parse_declare_math_operator(tokens, _macros)
            continue
        elif token == commands.NEWENVIRONMENT:
            _parse_newenvironment(tokens, _macros)
            continue
        elif token in _macros:
            expansion_depth = max(depth, tokens.depth) + 1  # a token put back keeps its expansion's depth
            if expansion_depth > MAX_MACRO_DEPTH:
                raise RecursionError(f"Maximum macro expansion depth ({MAX_MACRO_DEPTH}) exceeded")
            expanded_tokens = _expand_macro(token, tokens, _macros)
            if not expanded_tokens:
                continue
            expansion = iter(expanded_tokens)
            chained = _Tokens(chain(expansion, tokens))
            remaining_limit = max(0, limit - len(group)) if limit else 0
            nodes = _walk(
                chained,
                terminator=terminator,
                block=block,
                macros=_macros,
                depth=expansion_depth,
                limit=remaining_limit,
                cells=cells,
                stops=stops,
            )
            group.extend(nodes)
            if nodes and nodes[-1].token in stops:
                # A cell boundary in the expansion ended the walk: the rest of the expansion is read after it.
                tokens.put_back([*chained.pending(), *((rest, expansion_depth) for rest in expansion)])
            break
        else:
            node = Node(token=token)

        group.append(node)

        if limit and len(group) >= limit:
            break
    if not has_available_tokens:
        raise NoAvailableTokensError
    return group


def _at_cell_start(group: list[Node]) -> bool:
    """Whether the group is empty or ends in a cell boundary, so that its current cell or row has nothing yet.

    Outside a table this holds too: pdflatex sets a script after a line break on an empty base.
    """
    return not group or group[-1].token in CELL_BOUNDARIES


def _cell_start(group: list[Node]) -> int:
    """The index in the group where its current cell or row begins: after the last cell boundary."""
    for index in range(len(group) - 1, -1, -1):
        if group[index].token in CELL_BOUNDARIES:
            return index + 1
    return 0


def _make_subsup(node: Node) -> tuple[str, tuple[Node, ...]]:
    if node.token != commands.BRACES:
        raise MissingSuperScriptOrSubscriptError
    if (
        node.children is not None
        and len(node.children) > 0
        and node.children[0].children is not None
        and 2 <= len(node.children[0].children) <= 3
        and node.children[0].token
        in (
            commands.SUBSUP,
            commands.SUBSCRIPT,
            commands.SUPERSCRIPT,
        )
    ):
        token = node.children[0].token
        children = node.children[0].children[1:]
        return token, children
    return "", ()


def _unwrap_token(node: Node) -> str:
    dimension = node.token
    if node.token == commands.BRACES and node.children is not None:
        dimension = node.children[0].token
    return dimension


def _get_style(node: Node) -> str:
    style = _unwrap_token(node)
    if style == "0":
        return commands.DISPLAYSTYLE
    if style == "1":
        return commands.TEXTSTYLE
    if style == "2":
        return commands.SCRIPTSTYLE
    if style == "3":
        return commands.SCRIPTSCRIPTSTYLE
    raise InvalidStyleForGenfracError


def _get_environment_node(
    token: str,
    tokens: _Tokens,
    macros: Optional[dict[str, tuple[list[str], int]]] = None,
    block: bool = False,
) -> Node:
    _macros = {} if macros is None else macros
    start_index = token.index("{") + 1
    environment = token[start_index:-1]
    env_key = f"\\begin{{{environment}}}"
    if env_key in _macros:
        begin_body, nargs = _macros[env_key]
        end_body, _ = _macros.get(f"\\end{{{environment}}}", ([], 0))
        args: list[list[str]] = []
        for _ in range(nargs):
            args.append(_consume_brace_arg(tokens))
        terminator = rf"{commands.END}{{{environment}}}"
        raw_tokens: list[str] = []
        found_end = False
        for t in tokens:
            if t == terminator:
                found_end = True
                break
            raw_tokens.append(t)
        if not found_end:
            raise MissingEndError
        begin_expanded = _substitute_params(begin_body, args)
        end_expanded = _substitute_params(end_body, args)
        expanded = [*begin_expanded, *raw_tokens, *end_expanded]
        result = _walk(_Tokens(expanded), macros=_macros, block=block)
        if len(result) == 1:
            return result[0]
        return Node(token=commands.BRACES, children=tuple(result))
    terminator = rf"{commands.END}{{{environment}}}"
    table = rf"\{environment}" in commands.MATRICES  # the environments written as a table, with a cell per &
    children = tuple(_walk(tokens, terminator=terminator, macros=macros, block=block, cells=table))
    if len(children) and children[-1].token != terminator:
        raise MissingEndError
    children = children[:-1]
    alignment = ""

    if len(children) and children[0].token == commands.OPENING_BRACKET:
        children_iter = iter(children)
        next(children_iter)  # remove BRACKET
        for c in children_iter:
            if c.token == commands.CLOSING_BRACKET:
                break
            elif c.token not in "lcr|":
                raise InvalidAlignmentError
            alignment += c.token
        children = tuple(children_iter)
    elif (
        len(children)
        and children[0].children is not None
        and children[0].token == commands.BRACES
        and all(c.token in "lcr|" for c in children[0].children)
    ):
        alignment = "".join(c.token for c in children[0].children)
        children = children[1:]

    return Node(token=rf"\{environment}", children=children, alignment=alignment)


def _consume_brace_arg(tokens: Iterator[str]) -> list[str]:
    token = next(tokens)
    if token == "{":
        return _read_until_close_brace(tokens)
    return [token]


def _parse_optional_int(tokens: Iterator[str]) -> tuple[int, str]:
    peek = next(tokens)
    if peek != "[":
        return 0, peek
    nargs_str = ""
    for t in tokens:
        if t == "]":
            break
        nargs_str += t
    return int(nargs_str), next(tokens)


def _parse_newcommand(tokens: Iterator[str], macros: dict[str, tuple[list[str], int]]) -> None:
    name_tokens = _consume_brace_arg(tokens)
    name = "".join(name_tokens)
    nargs, peek = _parse_optional_int(tokens)
    if peek == "[":
        for t in tokens:
            if t == "]":
                break
        peek = next(tokens)
    if peek == "{":
        body = _read_until_close_brace(tokens)
    else:
        body = [peek]
    macros[name] = (body, nargs)


def _read_until_close_brace(tokens: Iterator[str]) -> list[str]:
    depth = 1
    content: list[str] = []
    for t in tokens:
        if t == "{":
            depth += 1
            content.append(t)
        elif t == "}":
            depth -= 1
            if depth == 0:
                return content
            content.append(t)
        else:
            content.append(t)
    return content


def _parse_newenvironment(tokens: Iterator[str], macros: dict[str, tuple[list[str], int]]) -> None:
    name_tokens = _consume_brace_arg(tokens)
    name = "".join(name_tokens)
    nargs, peek = _parse_optional_int(tokens)
    if peek == "{":
        begin_body = _read_until_close_brace(tokens)
    else:
        begin_body = [peek]
    end_body = _consume_brace_arg(tokens)
    macros[f"\\begin{{{name}}}"] = (begin_body, nargs)
    macros[f"\\end{{{name}}}"] = (end_body, 0)


def _parse_def(tokens: Iterator[str], macros: dict[str, tuple[list[str], int]]) -> None:
    name = next(tokens)
    nargs = 0
    for t in tokens:
        if t == "#":
            param = next(tokens, "")
            if param.isdigit():
                nargs = max(nargs, int(param))
        elif t == "{":
            break
    body = _read_until_close_brace(tokens)
    macros[name] = (body, nargs)


def _parse_declare_math_operator(tokens: Iterator[str], macros: dict[str, tuple[list[str], int]]) -> None:
    name_tokens = _consume_brace_arg(tokens)
    name = "".join(name_tokens)
    text_tokens = _consume_brace_arg(tokens)
    text = "".join(text_tokens)
    macros[name] = ([rf"\operatorname{{{text}}}"], 0)


def _substitute_params(body: list[str], args: list[list[str]]) -> list[str]:
    if not args:
        return list(body)
    expanded: list[str] = []
    body_iter = iter(body)
    for tok in body_iter:
        if tok == "#":
            param_num = next(body_iter, "")
            if param_num.isdigit() and 1 <= int(param_num) <= len(args):
                expanded.extend(args[int(param_num) - 1])
            else:
                expanded.append(tok)
                if param_num:
                    expanded.append(param_num)
        else:
            expanded.append(tok)
    return expanded


def _expand_macro(token: str, tokens: Iterator[str], macros: dict[str, tuple[list[str], int]]) -> list[str]:
    body, nargs = macros[token]
    if nargs == 0:
        return list(body)
    args: list[list[str]] = []
    for _ in range(nargs):
        args.append(_consume_brace_arg(tokens))
    return _substitute_params(body, args)
