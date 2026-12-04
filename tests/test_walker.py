import itertools
import string
from typing import Any, Optional, Union

import pytest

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
from latex2mathml.walker import MAX_MACRO_DEPTH, Node, walk


def _skew_base(base: str) -> Node:
    r"""The base group of \skew1, {\mkern-h{base}\mkern h}."""
    return Node(
        token="{}",
        children=(
            Node(token=r"\mkern", attributes={"width": "-0.028em"}),
            Node(token="{}", children=(Node(token=base),)),
            Node(token=r"\mkern", attributes={"width": "0.028em"}),
        ),
    )


def _skew_definition(*accent: Node, base: Optional[str]) -> Node:
    r"""What \skew1 sets, {\mkern h accent{\mkern-h{base}\mkern h}\mkern-h}; base None if the accent took the group."""
    return Node(
        token="{}",
        children=(
            Node(token=r"\mkern", attributes={"width": "0.028em"}),
            *accent,
            *(() if base is None else (_skew_base(base),)),
            Node(token=r"\mkern", attributes={"width": "-0.028em"}),
        ),
    )


@pytest.mark.parametrize(
    "latex, expected",
    [
        pytest.param(string.ascii_letters, [Node(token=c) for c in string.ascii_letters], id="alphabets"),
        pytest.param("{{}}", [Node(token="{}", children=(Node(token="{}", children=()),))], id="empty-group"),
        pytest.param(string.digits, [Node(token=string.digits)], id="numbers"),
        pytest.param("12.56", [Node(token="12.56")], id="decimals"),
        pytest.param("5x", [Node(token="5"), Node(token="x")], id="numbers-and-alphabets"),
        pytest.param("5.8x", [Node(token="5.8"), Node(token="x")], id="decimals-and-alphabets"),
        pytest.param("3 x", [Node(token="3"), Node(token="x")], id="string-with-space"),
        pytest.param("+-*/=()[])]([", [Node(token=c) for c in "+-*/=()[])](["], id="operators"),
        pytest.param("3 + 5x - 5y = 7", [Node(token=c) for c in "3+5x-5y=7"], id="numbers-alphabets-and-operators"),
        pytest.param(r"\alpha\beta", [Node(token=r"\alpha"), Node(token=r"\beta")], id="symbols"),
        pytest.param(
            r"\frac2x",
            [Node(token=r"\frac", children=(Node(token="2"), Node(token="x")))],
            id="symbols-appended-with-number",
        ),
        pytest.param("{a}", [Node(token="{}", children=(Node(token="a"),))], id="single-group"),
        pytest.param(
            "{a}{b}",
            [Node(token="{}", children=(Node(token="a"),)), Node(token="{}", children=(Node(token="b"),))],
            id="multiple-groups",
        ),
        pytest.param(
            "{a+{b}}",
            [
                Node(
                    token="{}",
                    children=(Node(token="a"), Node(token="+"), Node(token="{}", children=(Node(token="b"),))),
                )
            ],
            id="inner-group",
        ),
        pytest.param("a_b", [Node(token="_", children=(Node(token="a"), Node(token="b")))], id="subscript-1"),
        pytest.param(
            "{a_b}",
            [Node(token="{}", children=(Node(token="_", children=(Node(token="a"), Node(token="b"))),))],
            id="subscript-2",
        ),
        pytest.param("1_2", [Node(token="_", children=(Node(token="1"), Node(token="2")))], id="subscript-3"),
        pytest.param("1.2_2", [Node(token="_", children=(Node(token="1.2"), Node(token="2")))], id="subscript-4"),
        pytest.param("a^b", [Node(token="^", children=(Node(token="a"), Node(token="b")))], id="superscript-1"),
        pytest.param(
            "{a^b}",
            [Node(token="{}", children=(Node(token="^", children=(Node(token="a"), Node(token="b"))),))],
            id="superscript-2",
        ),
        pytest.param(
            "a^{i+1}_3",
            [
                Node(
                    token="_^",
                    children=(
                        Node(token="a"),
                        Node(token="3"),
                        Node(token="{}", children=(Node(token="i"), Node(token="+"), Node(token="1"))),
                    ),
                )
            ],
            id="superscript-3",
        ),
        pytest.param(
            "a_b^c",
            [Node(token="_^", children=(Node(token="a"), Node(token="b"), Node(token="c")))],
            id="subscript-and-superscript-1",
        ),
        pytest.param(
            "a^b_c",
            [Node(token="_^", children=(Node(token="a"), Node(token="c"), Node(token="b")))],
            id="subscript-and-superscript-2",
        ),
        pytest.param(
            r"\sqrt[3]{2}",
            [Node(token=r"\root", children=(Node(token="{}", children=(Node(token="2"),)), Node(token="3")))],
            id="root",
        ),
        pytest.param(
            r"\frac{1}{2}",
            [
                Node(
                    token=r"\frac",
                    children=(
                        Node(token="{}", children=(Node(token="1"),)),
                        Node(token="{}", children=(Node(token="2"),)),
                    ),
                ),
            ],
            id="fraction-1",
        ),
        pytest.param(
            r"1 \over 2",
            [Node(token=r"\frac", children=(Node(token="1"), Node(token="2")))],
            id="fraction-2",
        ),
        pytest.param(
            r"{1 \over 2}",
            [Node(token="{}", children=(Node(token=r"\frac", children=(Node(token="1"), Node(token="2"))),))],
            id="fraction-3",
        ),
        pytest.param(
            r"\left\{\right.",
            [Node(token=r"\left", children=(Node(token=r"\right", delimiter="."),), delimiter=r"\{")],
            id="null-delimiter-1",
        ),
        pytest.param(
            r"\matrix{a & b \\ c & d}",
            [
                Node(
                    token=r"\matrix",
                    children=(
                        Node(token="a"),
                        Node(token="&"),
                        Node(token="b"),
                        Node(token=r"\\"),
                        Node(token="c"),
                        Node(token="&"),
                        Node(token="d"),
                    ),
                    alignment="",
                )
            ],
            id="matrix-1",
        ),
        pytest.param(
            r"\begin{matrix}a & b \\ c & d \end{matrix}",
            [
                Node(
                    token=r"\matrix",
                    children=(
                        Node(token="a"),
                        Node(token="&"),
                        Node(token="b"),
                        Node(token=r"\\"),
                        Node(token="c"),
                        Node(token="&"),
                        Node(token="d"),
                    ),
                    alignment="",
                )
            ],
            id="matrix-2",
        ),
        pytest.param(
            r"\left\{ \begin{array} { l } { 3x - 5y + 4z = 0} \\ { x - y + 8z = 0} \\ { 2x - 6y + z = 0} "
            r"\end{array}\right.",
            [
                Node(
                    token=r"\left",
                    children=(
                        Node(
                            token=r"\array",
                            alignment="l",
                            children=(
                                Node(
                                    token="{}",
                                    children=(
                                        Node(token="3"),
                                        Node(token="x"),
                                        Node(token="-"),
                                        Node(token="5"),
                                        Node(token="y"),
                                        Node(token="+"),
                                        Node(token="4"),
                                        Node(token="z"),
                                        Node(token="="),
                                        Node(token="0"),
                                    ),
                                ),
                                Node(token=r"\\"),
                                Node(
                                    token="{}",
                                    children=(
                                        Node(token="x"),
                                        Node(token="-"),
                                        Node(token="y"),
                                        Node(token="+"),
                                        Node(token="8"),
                                        Node(token="z"),
                                        Node(token="="),
                                        Node(token="0"),
                                    ),
                                ),
                                Node(token=r"\\"),
                                Node(
                                    token="{}",
                                    children=(
                                        Node(token="2"),
                                        Node(token="x"),
                                        Node(token="-"),
                                        Node(token="6"),
                                        Node(token="y"),
                                        Node(token="+"),
                                        Node(token="z"),
                                        Node(token="="),
                                        Node(token="0"),
                                    ),
                                ),
                            ),
                        ),
                        Node(token=r"\right", delimiter="."),
                    ),
                    delimiter=r"\{",
                )
            ],
            id="null-delimiter-2",
        ),
        pytest.param(
            r"\begin{matrix*}[r]a & b \\ c & d \end{matrix*}",
            [
                Node(
                    token=r"\matrix*",
                    children=(
                        Node(token="a"),
                        Node(token="&"),
                        Node(token="b"),
                        Node(token=r"\\"),
                        Node(token="c"),
                        Node(token="&"),
                        Node(token="d"),
                    ),
                    alignment="r",
                )
            ],
            id="matrix-with-alignment",
        ),
        pytest.param(
            r"\begin{matrix*}[]a & b \\ c & d \end{matrix*}",
            [
                Node(
                    token=r"\matrix*",
                    children=(
                        Node(token="a"),
                        Node(token="&"),
                        Node(token="b"),
                        Node(token=r"\\"),
                        Node(token="c"),
                        Node(token="&"),
                        Node(token="d"),
                    ),
                    alignment="",
                )
            ],
            id="matrix-with-empty-alignment",
        ),
        pytest.param(
            r"\begin{matrix}-a & b \\ c & d \end{matrix}",
            [
                Node(
                    token=r"\matrix",
                    children=(
                        Node(token="-"),
                        Node(token="a"),
                        Node(token="&"),
                        Node(token="b"),
                        Node(token=r"\\"),
                        Node(token="c"),
                        Node(token="&"),
                        Node(token="d"),
                    ),
                    alignment="",
                )
            ],
            id="matrix-with-negative-sign",
        ),
        pytest.param(
            r"\begin{matrix}-\end{matrix}",
            [Node(token=r"\matrix", children=(Node(token="-"),), alignment="")],
            id="matrix-with-just-negative-sign-1",
        ),
        pytest.param(
            r"\begin{matrix}a_{1} & b_{2} \\ c_{3} & d_{4} \end{matrix}",
            [
                Node(
                    token=r"\matrix",
                    children=(
                        Node(token="_", children=(Node(token="a"), Node(token="{}", children=(Node(token="1"),)))),
                        Node(token="&"),
                        Node(token="_", children=(Node(token="b"), Node(token="{}", children=(Node(token="2"),)))),
                        Node(token=r"\\"),
                        Node(token="_", children=(Node(token="c"), Node(token="{}", children=(Node(token="3"),)))),
                        Node(token="&"),
                        Node(token="_", children=(Node(token="d"), Node(token="{}", children=(Node(token="4"),)))),
                    ),
                    alignment="",
                ),
            ],
            id="complex-matrix",
        ),
        pytest.param(
            r"\begin{array}{cc} 1 & 2 \\ 3 & 4 \end{array}",
            [
                Node(
                    token=r"\array",
                    children=(
                        Node(token="1"),
                        Node(token="&"),
                        Node(token="2"),
                        Node(token=r"\\"),
                        Node(token="3"),
                        Node(token="&"),
                        Node(token="4"),
                    ),
                    alignment="cc",
                )
            ],
            id="simple-array",
        ),
        pytest.param(
            r"""\begin{bmatrix}
             a_{1,1} & a_{1,2} & \cdots & a_{1,n} \\
             a_{2,1} & a_{2,2} & \cdots & a_{2,n} \\
             \vdots  & \vdots  & \ddots & \vdots  \\
             a_{m,1} & a_{m,2} & \cdots & a_{m,n}
            \end{bmatrix}""",
            [
                Node(
                    token=r"\bmatrix",
                    children=(
                        Node(
                            token="_",
                            children=(
                                Node(token="a"),
                                Node(token="{}", children=(Node(token="1"), Node(token=","), Node(token="1"))),
                            ),
                        ),
                        Node(token="&"),
                        Node(
                            token="_",
                            children=(
                                Node(token="a"),
                                Node(token="{}", children=(Node(token="1"), Node(token=","), Node(token="2"))),
                            ),
                        ),
                        Node(token="&"),
                        Node(token=r"\cdots"),
                        Node(token="&"),
                        Node(
                            token="_",
                            children=(
                                Node(token="a"),
                                Node(token="{}", children=(Node(token="1"), Node(token=","), Node(token="n"))),
                            ),
                        ),
                        Node(token=r"\\"),
                        Node(
                            token="_",
                            children=(
                                Node(token="a"),
                                Node(token="{}", children=(Node(token="2"), Node(token=","), Node(token="1"))),
                            ),
                        ),
                        Node(token="&"),
                        Node(
                            token="_",
                            children=(
                                Node(token="a"),
                                Node(token="{}", children=(Node(token="2"), Node(token=","), Node(token="2"))),
                            ),
                        ),
                        Node(token="&"),
                        Node(token=r"\cdots"),
                        Node(token="&"),
                        Node(
                            token="_",
                            children=(
                                Node(token="a"),
                                Node(token="{}", children=(Node(token="2"), Node(token=","), Node(token="n"))),
                            ),
                        ),
                        Node(token=r"\\"),
                        Node(token=r"\vdots"),
                        Node(token="&"),
                        Node(token=r"\vdots"),
                        Node(token="&"),
                        Node(token=r"\ddots"),
                        Node(token="&"),
                        Node(token=r"\vdots"),
                        Node(token=r"\\"),
                        Node(
                            token="_",
                            children=(
                                Node(token="a"),
                                Node(token="{}", children=(Node(token="m"), Node(token=","), Node(token="1"))),
                            ),
                        ),
                        Node(token="&"),
                        Node(
                            token="_",
                            children=(
                                Node(token="a"),
                                Node(token="{}", children=(Node(token="m"), Node(token=","), Node(token="2"))),
                            ),
                        ),
                        Node(token="&"),
                        Node(token=r"\cdots"),
                        Node(token="&"),
                        Node(
                            token="_",
                            children=(
                                Node(token="a"),
                                Node(token="{}", children=(Node(token="m"), Node(token=","), Node(token="n"))),
                            ),
                        ),
                    ),
                    alignment="",
                )
            ],
            id="issue-33",
        ),
        pytest.param(
            r"\sqrt { ( - 25 ) ^ { 2 } } = \pm 25",
            [
                Node(
                    token=r"\sqrt",
                    children=(
                        Node(
                            token="{}",
                            children=(
                                Node(token="("),
                                Node(token="-"),
                                Node(token="25"),
                                Node(
                                    token="^", children=(Node(token=")"), Node(token="{}", children=(Node(token="2"),)))
                                ),
                            ),
                        ),
                    ),
                ),
                Node(token="="),
                Node(token=r"\pm"),
                Node(token="25"),
            ],
            id="issue-42",
        ),
        pytest.param(
            r"\left(- x^{3} + 5\right)^{5}",
            [
                Node(
                    token="^",
                    children=(
                        Node(
                            token=r"\left",
                            children=(
                                Node(token="-"),
                                Node(
                                    token="^", children=(Node(token="x"), Node(token="{}", children=(Node(token="3"),)))
                                ),
                                Node(token="+"),
                                Node(token="5"),
                                Node(token=r"\right", delimiter=")"),
                            ),
                            delimiter="(",
                        ),
                        Node(token="{}", children=(Node(token="5"),)),
                    ),
                )
            ],
            id="issue-44",
        ),
        pytest.param(
            r"\begin{array}{rcl}ABC&=&a\\A&=&abc\end{array}",
            [
                Node(
                    token=r"\array",
                    children=(
                        Node(token="A"),
                        Node(token="B"),
                        Node(token="C"),
                        Node(token="&"),
                        Node(token="="),
                        Node(token="&"),
                        Node(token="a"),
                        Node(token=r"\\"),
                        Node(token="A"),
                        Node(token="&"),
                        Node(token="="),
                        Node(token="&"),
                        Node(token="a"),
                        Node(token="b"),
                        Node(token="c"),
                    ),
                    alignment="rcl",
                )
            ],
            id="issue-55",
        ),
        pytest.param(
            r"\begin{array}{cr} 1 & 2 \\ 3 & 4 \\ \hline 5 & 6 \end{array}",
            [
                Node(
                    token=r"\array",
                    children=(
                        Node(token="1"),
                        Node(token="&"),
                        Node(token="2"),
                        Node(token=r"\\"),
                        Node(token="3"),
                        Node(token="&"),
                        Node(token="4"),
                        Node(token=r"\\"),
                        Node(token=r"\hline"),
                        Node(token="5"),
                        Node(token="&"),
                        Node(token="6"),
                    ),
                    alignment="cr",
                )
            ],
            id="array-with-horizontal-line",
        ),
        pytest.param(
            r"\begin{array}{cr} 1 & 2 \\ \hline 3 & 4 \\ \hline 5 & 6 \end{array}",
            [
                Node(
                    token=r"\array",
                    children=(
                        Node(token="1"),
                        Node(token="&"),
                        Node(token="2"),
                        Node(token=r"\\"),
                        Node(token=r"\hline"),
                        Node(token="3"),
                        Node(token="&"),
                        Node(token="4"),
                        Node(token=r"\\"),
                        Node(token=r"\hline"),
                        Node(token="5"),
                        Node(token="&"),
                        Node(token="6"),
                    ),
                    alignment="cr",
                )
            ],
            id="array-with-horizontal-lines",
        ),
        pytest.param(
            r"\mathrm{...}",
            [
                Node(
                    token=r"\mathrm",
                    children=(Node(token="{}", children=(Node(token="."), Node(token="."), Node(token="."))),),
                )
            ],
            id="issue-60",
        ),
        pytest.param(
            r"\frac{x + 4}{x + \frac{123 \left(\sqrt{x} + 5\right)}{x + 4} - 8}",
            [
                Node(
                    token=r"\frac",
                    children=(
                        Node(token="{}", children=(Node(token="x"), Node(token="+"), Node(token="4"))),
                        Node(
                            token="{}",
                            children=(
                                Node(token="x"),
                                Node(token="+"),
                                Node(
                                    token=r"\frac",
                                    children=(
                                        Node(
                                            token="{}",
                                            children=(
                                                Node(token="123"),
                                                Node(
                                                    token=r"\left",
                                                    children=(
                                                        Node(
                                                            token=r"\sqrt",
                                                            children=(Node(token="{}", children=(Node(token="x"),)),),
                                                        ),
                                                        Node(token="+"),
                                                        Node(token="5"),
                                                        Node(token=r"\right", delimiter=")"),
                                                    ),
                                                    delimiter="(",
                                                ),
                                            ),
                                        ),
                                        Node(token="{}", children=(Node(token="x"), Node(token="+"), Node(token="4"))),
                                    ),
                                ),
                                Node(token="-"),
                                Node(token="8"),
                            ),
                        ),
                    ),
                )
            ],
            id="issue-61",
        ),
        pytest.param(
            r"\sqrt {\sqrt {\left( x^{3}\right) + v}}",
            [
                Node(
                    token=r"\sqrt",
                    children=(
                        Node(
                            token="{}",
                            children=(
                                Node(
                                    token=r"\sqrt",
                                    children=(
                                        Node(
                                            token="{}",
                                            children=(
                                                Node(
                                                    token=r"\left",
                                                    children=(
                                                        Node(
                                                            token="^",
                                                            children=(
                                                                Node(token="x"),
                                                                Node(token="{}", children=(Node(token="3"),)),
                                                            ),
                                                        ),
                                                        Node(token=r"\right", delimiter=")"),
                                                    ),
                                                    delimiter="(",
                                                ),
                                                Node(token="+"),
                                                Node(token="v"),
                                            ),
                                        ),
                                    ),
                                ),
                            ),
                        ),
                    ),
                )
            ],
            id="issue-63",
        ),
        pytest.param(
            r"\left(\left(x\right)\right)",
            [
                Node(
                    token=r"\left",
                    children=(
                        Node(
                            token=r"\left",
                            children=(Node(token="x"), Node(token=r"\right", delimiter=")")),
                            delimiter="(",
                        ),
                        Node(token=r"\right", delimiter=")"),
                    ),
                    delimiter="(",
                )
            ],
            id=r"nested-left-right",
        ),
        pytest.param(
            r"\left(x\right){5}",
            [
                Node(
                    token=r"\left",
                    children=(Node(token="x"), Node(token=r"\right", delimiter=")")),
                    delimiter="(",
                ),
                Node(token="{}", children=(Node(token="5"),)),
            ],
            id=r"group-after-right",
        ),
        pytest.param(
            r"\sqrt[3]{}",
            [Node(token=r"\root", children=(Node(token="{}", children=()), Node(token="3")))],
            id="empty-nth-root",
        ),
        pytest.param(
            r"1_{}", [Node(token="_", children=(Node(token="1"), Node(token="{}", children=())))], id="empty-subscript"
        ),
        pytest.param(
            r"\array{}",
            [Node(token=r"\array", children=(Node(token="{}", children=()),), alignment="")],
            id="empty-array",
        ),
        pytest.param(
            r"\array{{}}",
            [Node(token=r"\array", children=(Node(token="{}", children=()),), alignment="")],
            id="empty-array-with-empty-group",
        ),
        pytest.param(
            r"\left[\begin{matrix}1 & 0 & 0 & 0\\0 & 1 & 0 & 0\\0 & 0 & 1 & 0\\0 & 0 & 0 & 1\end{matrix}\right]",
            [
                Node(
                    token=r"\left",
                    children=(
                        Node(
                            token=r"\matrix",
                            children=(
                                Node(token="1"),
                                Node(token="&"),
                                Node(token="0"),
                                Node(token="&"),
                                Node(token="0"),
                                Node(token="&"),
                                Node(token="0"),
                                Node(token=r"\\"),
                                Node(token="0"),
                                Node(token="&"),
                                Node(token="1"),
                                Node(token="&"),
                                Node(token="0"),
                                Node(token="&"),
                                Node(token="0"),
                                Node(token=r"\\"),
                                Node(token="0"),
                                Node(token="&"),
                                Node(token="0"),
                                Node(token="&"),
                                Node(token="1"),
                                Node(token="&"),
                                Node(token="0"),
                                Node(token=r"\\"),
                                Node(token="0"),
                                Node(token="&"),
                                Node(token="0"),
                                Node(token="&"),
                                Node(token="0"),
                                Node(token="&"),
                                Node(token="1"),
                            ),
                            alignment="",
                        ),
                        Node(token=r"\right", delimiter="]"),
                    ),
                    delimiter="[",
                )
            ],
            id="issue-77",
        ),
        pytest.param(
            r"\left({x}\right)",
            [
                Node(
                    token=r"\left",
                    children=(
                        Node(token="{}", children=(Node(token="x"),)),
                        Node(token=r"\right", delimiter=")"),
                    ),
                    delimiter="(",
                )
            ],
            id="issue-78-1",
        ),
        pytest.param(
            r"\left(\frac{x^{x^{x}}}{x}\right)",
            [
                Node(
                    token=r"\left",
                    children=(
                        Node(
                            token=r"\frac",
                            children=(
                                Node(
                                    token="{}",
                                    children=(
                                        Node(
                                            token="^",
                                            children=(
                                                Node(token="x"),
                                                Node(
                                                    token="{}",
                                                    children=(
                                                        Node(
                                                            token="^",
                                                            children=(
                                                                Node(token="x"),
                                                                Node(token="{}", children=(Node(token="x"),)),
                                                            ),
                                                        ),
                                                    ),
                                                ),
                                            ),
                                        ),
                                    ),
                                ),
                                Node(token="{}", children=(Node(token="x"),)),
                            ),
                        ),
                        Node(token=r"\right", delimiter=")"),
                    ),
                    delimiter="(",
                )
            ],
            id="issue-78-2",
        ),
        pytest.param(
            r"x^{x^{x^{x}}} \left(x^{x^{x}} \left(x^{x} \left(\log{\left(x \right)} + 1\right) \log{\left(x \right)} + "
            r"\frac{x^{x}}{x}\right) \log{\left(x \right)} + \frac{x^{x^{x}}}{x}\right)",
            [
                Node(
                    token="^",
                    children=(
                        Node(token="x"),
                        Node(
                            token="{}",
                            children=(
                                Node(
                                    token="^",
                                    children=(
                                        Node(token="x"),
                                        Node(
                                            token="{}",
                                            children=(
                                                Node(
                                                    token="^",
                                                    children=(
                                                        Node(token="x"),
                                                        Node(token="{}", children=(Node(token="x"),)),
                                                    ),
                                                ),
                                            ),
                                        ),
                                    ),
                                ),
                            ),
                        ),
                    ),
                ),
                Node(
                    token=r"\left",
                    children=(
                        Node(
                            token="^",
                            children=(
                                Node(token="x"),
                                Node(
                                    token="{}",
                                    children=(
                                        Node(
                                            token="^",
                                            children=(Node(token="x"), Node(token="{}", children=(Node(token="x"),))),
                                        ),
                                    ),
                                ),
                            ),
                        ),
                        Node(
                            token=r"\left",
                            children=(
                                Node(
                                    token="^", children=(Node(token="x"), Node(token="{}", children=(Node(token="x"),)))
                                ),
                                Node(
                                    token=r"\left",
                                    children=(
                                        Node(token=r"\log"),
                                        Node(
                                            token="{}",
                                            children=(
                                                Node(
                                                    token=r"\left",
                                                    children=(Node(token="x"), Node(token=r"\right", delimiter=")")),
                                                    delimiter="(",
                                                ),
                                            ),
                                        ),
                                        Node(token="+"),
                                        Node(token="1"),
                                        Node(token=r"\right", delimiter=")"),
                                    ),
                                    delimiter="(",
                                ),
                                Node(token=r"\log"),
                                Node(
                                    token="{}",
                                    children=(
                                        Node(
                                            token=r"\left",
                                            children=(Node(token="x"), Node(token=r"\right", delimiter=")")),
                                            delimiter="(",
                                        ),
                                    ),
                                ),
                                Node(token="+"),
                                Node(
                                    token=r"\frac",
                                    children=(
                                        Node(
                                            token="{}",
                                            children=(
                                                Node(
                                                    token="^",
                                                    children=(
                                                        Node(token="x"),
                                                        Node(token="{}", children=(Node(token="x"),)),
                                                    ),
                                                ),
                                            ),
                                        ),
                                        Node(token="{}", children=(Node(token="x"),)),
                                    ),
                                ),
                                Node(token=r"\right", delimiter=")"),
                            ),
                            delimiter="(",
                        ),
                        Node(token=r"\log"),
                        Node(
                            token="{}",
                            children=(
                                Node(
                                    token=r"\left",
                                    children=(Node(token="x"), Node(token=r"\right", delimiter=")")),
                                    delimiter="(",
                                ),
                            ),
                        ),
                        Node(token="+"),
                        Node(
                            token=r"\frac",
                            children=(
                                Node(
                                    token="{}",
                                    children=(
                                        Node(
                                            token="^",
                                            children=(
                                                Node(token="x"),
                                                Node(
                                                    token="{}",
                                                    children=(
                                                        Node(
                                                            token="^",
                                                            children=(
                                                                Node(token="x"),
                                                                Node(token="{}", children=(Node(token="x"),)),
                                                            ),
                                                        ),
                                                    ),
                                                ),
                                            ),
                                        ),
                                    ),
                                ),
                                Node(token="{}", children=(Node(token="x"),)),
                            ),
                        ),
                        Node(token=r"\right", delimiter=")"),
                    ),
                    delimiter="(",
                ),
            ],
            id="issue-78-3",
        ),
        pytest.param(
            r"\log_2{x}",
            [
                Node(token="_", children=(Node(token=r"\log"), Node(token="2"))),
                Node(token="{}", children=(Node(token="x"),)),
            ],
            id="logarithm-with-base",
        ),
        pytest.param(
            r"\sqrt[]{3}",
            [Node(token=r"\sqrt", children=(Node(token="{}", children=(Node(token="3"),)),))],
            id="issue-79-empty-root",
        ),
        pytest.param(
            r"\frac{3}{\frac{1}{2}{x}^{2}}",
            [
                Node(
                    token=r"\frac",
                    children=(
                        Node(token="{}", children=(Node(token="3"),)),
                        Node(
                            token="{}",
                            children=(
                                Node(
                                    token=r"\frac",
                                    children=(
                                        Node(token="{}", children=(Node(token="1"),)),
                                        Node(token="{}", children=(Node(token="2"),)),
                                    ),
                                ),
                                Node(
                                    token="^",
                                    children=(
                                        Node(token="{}", children=(Node(token="x"),)),
                                        Node(token="{}", children=(Node(token="2"),)),
                                    ),
                                ),
                            ),
                        ),
                    ),
                )
            ],
            id="issue-79-exponent-after-fraction",
        ),
        pytest.param(
            r"\frac{3}{\frac{1}{2}{x}^{2}-\frac{3\sqrt[]{3}}{2}x+3}",
            [
                Node(
                    token=r"\frac",
                    children=(
                        Node(token="{}", children=(Node(token="3"),)),
                        Node(
                            token="{}",
                            children=(
                                Node(
                                    token=r"\frac",
                                    children=(
                                        Node(token="{}", children=(Node(token="1"),)),
                                        Node(token="{}", children=(Node(token="2"),)),
                                    ),
                                ),
                                Node(
                                    token="^",
                                    children=(
                                        Node(token="{}", children=(Node(token="x"),)),
                                        Node(token="{}", children=(Node(token="2"),)),
                                    ),
                                ),
                                Node(token="-"),
                                Node(
                                    token=r"\frac",
                                    children=(
                                        Node(
                                            token="{}",
                                            children=(
                                                Node(token="3"),
                                                Node(
                                                    token=r"\sqrt",
                                                    children=(Node(token="{}", children=(Node(token="3"),)),),
                                                ),
                                            ),
                                        ),
                                        Node(token="{}", children=(Node(token="2"),)),
                                    ),
                                ),
                                Node(token="x"),
                                Node(token="+"),
                                Node(token="3"),
                            ),
                        ),
                    ),
                )
            ],
            id="issue-79",
        ),
        pytest.param(
            "^3", [Node(token="^", children=(Node(token=""), Node(token="3")))], id="superscript-without-base-works"
        ),
        pytest.param(
            "_3", [Node(token="_", children=(Node(token=""), Node(token="3")))], id="subscript-without-base-works"
        ),
        pytest.param(
            r"\lim_{x \to +\infty} f(x)",
            [
                Node(
                    token="_",
                    children=(
                        Node(token=r"\lim"),
                        Node(
                            token="{}",
                            children=(Node(token="x"), Node(token=r"\to"), Node(token="+"), Node(token=r"\infty")),
                        ),
                    ),
                ),
                Node(token="f"),
                Node(token="("),
                Node(token="x"),
                Node(token=")"),
            ],
            id="limit-at-plus-infinity",
        ),
        pytest.param(
            r"\inf_{x > s}f(x)",
            [
                Node(
                    token="_",
                    children=(
                        Node(token=r"\inf"),
                        Node(token="{}", children=(Node(token="x"), Node(token=">"), Node(token="s"))),
                    ),
                ),
                Node(token="f"),
                Node(token="("),
                Node(token="x"),
                Node(token=")"),
            ],
            id="inf",
        ),
        pytest.param(
            r"\sup_{x \in \mathbb{R}}f(x)",
            [
                Node(
                    token="_",
                    children=(
                        Node(token=r"\sup"),
                        Node(token="{}", children=(Node(token="x"), Node(token=r"\in"), Node(token="&#x0211D;"))),
                    ),
                ),
                Node(token="f"),
                Node(token="("),
                Node(token="x"),
                Node(token=")"),
            ],
            id="sup",
        ),
        pytest.param(
            r"\max_{x \in [a,b]}f(x)",
            [
                Node(
                    token="_",
                    children=(
                        Node(token=r"\max"),
                        Node(
                            token="{}",
                            children=(
                                Node(token="x"),
                                Node(token=r"\in"),
                                Node(token="["),
                                Node(token="a"),
                                Node(token=","),
                                Node(token="b"),
                                Node(token="]"),
                            ),
                        ),
                    ),
                ),
                Node(token="f"),
                Node(token="("),
                Node(token="x"),
                Node(token=")"),
            ],
            id="max",
        ),
        pytest.param(
            r"\min_{x \in [\alpha,\beta]}f(x)",
            [
                Node(
                    token="_",
                    children=(
                        Node(token=r"\min"),
                        Node(
                            token="{}",
                            children=(
                                Node(token="x"),
                                Node(token=r"\in"),
                                Node(token="["),
                                Node(token=r"\alpha"),
                                Node(token=","),
                                Node(token=r"\beta"),
                                Node(token="]"),
                            ),
                        ),
                    ),
                ),
                Node(token="f"),
                Node(token="("),
                Node(token="x"),
                Node(token=")"),
            ],
            id="min",
        ),
        pytest.param(
            r"\int\limits_{0}^{\pi}",
            [
                Node(
                    token="_^",
                    children=(
                        Node(token=r"\int"),
                        Node(token="{}", children=(Node(token="0"),)),
                        Node(token="{}", children=(Node(token=r"\pi"),)),
                    ),
                    modifier=r"\limits",
                ),
            ],
            id="issue-76",
        ),
        pytest.param(
            r"\sum_{\substack{1\le i\le n\\ i\ne j}}",
            [
                Node(
                    token="_",
                    children=(
                        Node(token=r"\sum"),
                        Node(
                            token="{}",
                            children=(
                                Node(
                                    token=r"\substack",
                                    children=(
                                        Node(token="1"),
                                        Node(token=r"\le"),
                                        Node(token="i"),
                                        Node(token=r"\le"),
                                        Node(token="n"),
                                        Node(token=r"\\"),
                                        Node(token="i"),
                                        Node(token=r"\ne"),
                                        Node(token="j"),
                                    ),
                                    alignment="",
                                ),
                            ),
                        ),
                    ),
                )
            ],
            id="issue-75",
        ),
        pytest.param(
            r"\mathrm{AA}",
            [Node(token=r"\mathrm", children=(Node(token="{}", children=(Node(token="A"), Node(token="A"))),))],
            id="issue-94",
        ),
        pytest.param(
            r"(1+(x-y)^{2})",
            [
                Node(token="("),
                Node(token="1"),
                Node(token="+"),
                Node(token="("),
                Node(token="x"),
                Node(token="-"),
                Node(token="y"),
                Node(token="^", children=(Node(token=")"), Node(token="{}", children=(Node(token="2"),)))),
                Node(token=")"),
            ],
            id="issue-96",
        ),
        pytest.param(
            r"p_{\max}",
            [Node(token="_", children=(Node(token="p"), Node(token="{}", children=(Node(token=r"\max"),))))],
            id="issue-98",
        ),
        pytest.param(
            r"\vec{AB}",
            [Node(token=r"\vec", children=(Node(token="{}", children=(Node(token="A"), Node(token="B"))),))],
            id="issue-103",
        ),
        pytest.param(r"\max f", [Node(token=r"\max"), Node(token="f")], id="issue-108-1"),
        pytest.param(
            r"\max \{a, b, c\}",
            [
                Node(token=r"\max"),
                Node(token=r"\{"),
                Node(token="a"),
                Node(token=","),
                Node(token="b"),
                Node(token=","),
                Node(token="c"),
                Node(token=r"\}"),
            ],
            id="issue-108-2",
        ),
        pytest.param(
            r"\min{(x, y)}",
            [
                Node(token=r"\min"),
                Node(
                    token="{}",
                    children=(Node(token="("), Node(token="x"), Node(token=","), Node(token="y"), Node(token=")")),
                ),
            ],
            id="issue-108-3",
        ),
        pytest.param(
            r"x = {-b \pm \sqrt{b^2-4ac} \over 2a}",
            [
                Node(token="x"),
                Node(token="="),
                Node(
                    token="{}",
                    children=(
                        Node(
                            token=r"\frac",
                            children=(
                                Node(
                                    token="{}",
                                    children=(
                                        Node(token="-"),
                                        Node(token="b"),
                                        Node(token=r"\pm"),
                                        Node(
                                            token=r"\sqrt",
                                            children=(
                                                Node(
                                                    token="{}",
                                                    children=(
                                                        Node(token="^", children=(Node(token="b"), Node(token="2"))),
                                                        Node(token="-"),
                                                        Node(token="4"),
                                                        Node(token="a"),
                                                        Node(token="c"),
                                                    ),
                                                ),
                                            ),
                                        ),
                                    ),
                                ),
                                Node(token="{}", children=(Node(token="2"), Node(token="a"))),
                            ),
                        ),
                    ),
                ),
            ],
            id="quadratic-equation",
        ),
        pytest.param(
            r"\binom{2}{3}",
            [
                Node(
                    token=r"\binom",
                    children=(
                        Node(token="{}", children=(Node(token="2"),)),
                        Node(token="{}", children=(Node(token="3"),)),
                    ),
                )
            ],
            id="binomial",
        ),
        pytest.param(
            r"\overline{a}",
            [Node(token=r"\overline", children=(Node(token="{}", children=(Node(token="a"),)),))],
            id="overline",
        ),
        pytest.param(
            r"\bar{a}",
            [Node(token=r"\bar", children=(Node(token="{}", children=(Node(token="a"),)),))],
            id="bar",
        ),
        pytest.param(
            r"\underline{a}",
            [Node(token=r"\underline", children=(Node(token="{}", children=(Node(token="a"),)),))],
            id="underline",
        ),
        pytest.param(
            r"\overrightarrow{a}",
            [Node(token=r"\overrightarrow", children=(Node(token="{}", children=(Node(token="a"),)),))],
            id="overrightarrow",
        ),
        pytest.param(r"\text{Let}", [Node(token=r"\text", text="Let")], id="text"),
        pytest.param(
            r"F(a,n)=\overset{a-a-a\cdots-a}{}ntext{个}a",
            [
                Node(token="F"),
                Node(token="("),
                Node(token="a"),
                Node(token=","),
                Node(token="n"),
                Node(token=")"),
                Node(token="="),
                Node(
                    token=r"\overset",
                    children=(
                        Node(token="{}", children=()),
                        Node(
                            token="{}",
                            children=(
                                Node(token="a"),
                                Node(token="-"),
                                Node(token="a"),
                                Node(token="-"),
                                Node(token="a"),
                                Node(token=r"\cdots"),
                                Node(token="-"),
                                Node(token="a"),
                            ),
                        ),
                    ),
                ),
                Node(token="n"),
                Node(token="t"),
                Node(token="e"),
                Node(token="x"),
                Node(token="t"),
                Node(token="{}", children=(Node(token="个"),)),
                Node(token="a"),
            ],
            id="issue-125-overset",
        ),
        pytest.param(
            r"|\hspace1em|\hspace{10ex}|",
            [
                Node(token="|"),
                Node(token=r"\hspace", attributes={"width": "1em"}),
                Node(token="|"),
                Node(token=r"\hspace", attributes={"width": "10ex"}),
                Node(token="|"),
            ],
            id="issue-129-hspace",
        ),
        pytest.param(
            "f'(x) = 2x, f''(x) = 2",
            [
                Node(token="^", children=(Node(token="f"), Node(token=r"\prime"))),
                Node(token="("),
                Node(token="x"),
                Node(token=")"),
                Node(token="="),
                Node(token="2"),
                Node(token="x"),
                Node(token=","),
                Node(token="^", children=(Node(token="f"), Node(token=r"\dprime"))),
                Node(token="("),
                Node(token="x"),
                Node(token=")"),
                Node(token="="),
                Node(token="2"),
            ],
            id="prime",
        ),
        pytest.param(
            r"{a \above 1pt b} + {c \above {1.5pt} d}",
            [
                Node(
                    token="{}",
                    children=(
                        Node(
                            token=r"\frac",
                            children=(Node(token="a"), Node(token="b")),
                            attributes={"linethickness": "1pt"},
                        ),
                    ),
                ),
                Node(token="+"),
                Node(
                    token="{}",
                    children=(
                        Node(
                            token=r"\frac",
                            children=(Node(token="c"), Node(token="d")),
                            attributes={"linethickness": "1.5pt"},
                        ),
                    ),
                ),
            ],
            id="above",
        ),
        pytest.param(
            r"a \atop {b \atopwithdelims \{ \} c}",
            [
                Node(
                    token=r"\frac",
                    children=(
                        Node(token="a"),
                        Node(
                            token="{}",
                            children=(
                                Node(
                                    token=r"\frac",
                                    children=(
                                        Node(token="b"),
                                        Node(token="c"),
                                    ),
                                    attributes={"linethickness": "0"},
                                    delimiter="{}",
                                ),
                            ),
                        ),
                    ),
                    attributes={"linethickness": "0"},
                ),
            ],
            id="atop-and-atopwithdelims",
        ),
        pytest.param(
            r"{a \abovewithdelims [ ] 1pt b} + {c \abovewithdelims . . {1.5pt} d}",
            [
                Node(
                    token="{}",
                    children=(
                        Node(
                            token=r"\frac",
                            children=(
                                Node(token="a"),
                                Node(token="b"),
                            ),
                            attributes={"linethickness": "1pt"},
                            delimiter="[]",
                        ),
                    ),
                ),
                Node(token="+"),
                Node(
                    token="{}",
                    children=(
                        Node(
                            token=r"\frac",
                            children=(
                                Node(token="c"),
                                Node(token="d"),
                            ),
                            attributes={"linethickness": "1.5pt"},
                            delimiter="..",
                        ),
                    ),
                ),
            ],
            id="abovewithdelims",
        ),
        # We don't want \Huge or \huge to make its siblings as children as it breaks groupings on deep-nesting
        pytest.param(
            r"[{[\Huge[\huge[[}[",
            [
                Node(token="["),
                Node(
                    token="{}",
                    children=(
                        Node(token="["),
                        Node(token=r"\Huge"),
                        Node(token="["),
                        Node(token=r"\huge"),
                        Node(token="["),
                        Node(token="["),
                    ),
                ),
                Node(token="["),
            ],
            id="huge",
        ),
        pytest.param(
            r"X_\mathrm{min}",
            [
                Node(
                    token="_",
                    children=(
                        Node(token="X"),
                        Node(
                            token=r"\mathrm",
                            children=(Node(token="{}", children=(Node(token="m"), Node(token="i"), Node(token="n"))),),
                        ),
                    ),
                )
            ],
            id="issue-203-1",
        ),
        pytest.param(
            r"a\mathop{t}b\mathop{t}c",
            [
                Node(token="a"),
                Node(token=r"\mathop", children=(Node(token="{}", children=(Node(token="t"),)),)),
                Node(token="b"),
                Node(token=r"\mathop", children=(Node(token="{}", children=(Node(token="t"),)),)),
                Node(token="c"),
            ],
            id="issue-203-2",
        ),
        pytest.param(r"\hbox{E=mc^2}", [Node(token=r"\hbox", text="E=mc^2")], id="hbox"),
        pytest.param(
            r"\style{color:red}{x+1}",
            [
                Node(
                    token="{}",
                    children=(Node(token="x"), Node(token="+"), Node(token="1")),
                    attributes={"style": "color:red"},
                )
            ],
            id="style",
        ),
        pytest.param(
            r"\sideset{_1^2}{_3^4}\sum",
            [
                Node(
                    token=r"\sideset",
                    children=(
                        Node(
                            token="_^",
                            children=(
                                Node(
                                    token=r"\vphantom",
                                    children=(Node(token=r"\sum", attributes={"movablelimits": "false"}),),
                                ),
                                Node(token="1"),
                                Node(token="2"),
                            ),
                        ),
                        Node(
                            token="_^",
                            children=(
                                Node(token=r"\sum", attributes={"movablelimits": "false"}),
                                Node(token="3"),
                                Node(token="4"),
                            ),
                        ),
                    ),
                )
            ],
            id="sideset",
        ),
        pytest.param(
            r"\sideset{^2}{_3}\sum",
            [
                Node(
                    token=r"\sideset",
                    children=(
                        Node(
                            token="^",
                            children=(
                                Node(
                                    token=r"\vphantom",
                                    children=(Node(token=r"\sum", attributes={"movablelimits": "false"}),),
                                ),
                                Node(token="2"),
                            ),
                        ),
                        Node(
                            token="_",
                            children=(
                                Node(token=r"\sum", attributes={"movablelimits": "false"}),
                                Node(token="3"),
                            ),
                        ),
                    ),
                )
            ],
            id="sideset-2",
        ),
        pytest.param(
            r"\root 3 \of x", [Node(token=r"\root", children=(Node(token="x"), Node(token="3")))], id="root-of"
        ),
        pytest.param(
            r"\root n+1 \of x + 2",
            [
                Node(
                    token=r"\root",
                    children=(
                        Node(token="x"),
                        Node(token="{}", children=(Node(token="n"), Node(token="+"), Node(token="1"))),
                    ),
                ),
                Node(token="+"),
                Node(token="2"),
            ],
            id="root-of-multiple",
        ),
        pytest.param(
            r"\root \of x",
            [Node(token=r"\root", children=(Node(token="x"), Node(token="{}", children=())))],
            id="root-of-without-root",
        ),
        pytest.param(
            r"\skew7\hat a\skew{8}\hat b",
            [
                Node(
                    token=r"\skew",
                    children=(Node(token=r"\hat", children=(Node(token="a"),)),),
                    attributes={"width": "0.389em"},
                ),
                Node(
                    token=r"\skew",
                    children=(Node(token=r"\hat", children=(Node(token="b"),)),),
                    attributes={"width": "0.444em"},
                ),
            ],
            id="skew-hat",
        ),
        pytest.param(r"\xleftarrow x", [Node(token=r"\xleftarrow", children=(Node(token="x"),))], id="xleftarrow"),
        pytest.param(
            r"\xleftarrow[y] x",
            [Node(token=r"\xleftarrow", children=(Node(token="{}", children=(Node(token="y"),)), Node(token="x")))],
            id="xleftarrow-with-argument",
        ),
        pytest.param(r"\xrightarrow x", [Node(token=r"\xrightarrow", children=(Node(token="x"),))], id="xrightarrow"),
        pytest.param(
            r"\xrightarrow[y] x",
            [Node(token=r"\xrightarrow", children=(Node(token="{}", children=(Node(token="y"),)), Node(token="x")))],
            id="xrightarrow-with-argument",
        ),
        pytest.param(
            r"\not \in \not\ni \not a \not\equiv \not\operatorname{R}\not",
            [
                Node(token=r"\nin"),
                Node(token=r"\nni"),
                Node(token=r"\not"),
                Node(token="a"),
                Node(token=r"\nequiv"),
                Node(token=r"\not"),
                Node(token=r"\operatorname{R}"),
                Node(token=r"\not"),
            ],
            id="not",
        ),
        pytest.param(
            "x_1'",
            [
                Node(
                    token="_^",
                    children=(Node(token="x"), Node(token="1"), Node(token="\\prime")),
                ),
            ],
            id="issue-392-subscript",
        ),
        pytest.param(
            "x'^2",
            [
                Node(
                    token="^",
                    children=(
                        Node(token="x"),
                        Node(
                            token="{}",
                            children=(Node(token="\\prime"), Node(token="2")),
                        ),
                    ),
                )
            ],
            id="issue-392-superscript",
        ),
        pytest.param(
            r"\skew{2}{\tilde}{b}c",
            [
                Node(
                    token=r"\skew",
                    children=(Node(token=r"\tilde", children=(Node(token="b"),)),),
                    attributes={"width": "0.111em"},
                ),
                Node(token="c"),
            ],
            id="issue-684-skew-three-arguments",
        ),
        pytest.param(r"\skew1ab", [_skew_definition(Node(token="a"), base="b")], id="issue-684-skew-not-an-accent"),
        pytest.param(
            r"\skew1{\hat x}y",
            [_skew_definition(Node(token=r"\hat", children=(Node(token="x"),)), base="y")],
            id="issue-684-skew-accent-with-its-own-base",
        ),
        pytest.param(
            r"\skew1\rm ab",
            [_skew_definition(Node(token=r"\rm"), base="a"), Node(token="b")],
            id="issue-684-skew-switch-stays-inside",
        ),
        pytest.param(
            r"\skew1{x^}a",
            [
                _skew_definition(
                    Node(token="^", children=(Node(token="x"), _skew_base("a"))),
                    base=None,
                )
            ],
            id="issue-684-skew-accent-takes-the-base",
        ),
        pytest.param(
            r"\skew1{\color{red}\hat}a",
            [
                _skew_definition(
                    Node(
                        token=r"\color",
                        children=(Node(token=r"\hat", children=(_skew_base("a"),)),),
                        attributes={"mathcolor": "red"},
                    ),
                    base=None,
                )
            ],
            id="issue-684-skew-color-then-accent",
        ),
        pytest.param(
            r"\skew1\substack{a}b",
            [
                _skew_definition(Node(token=r"\substack", children=_skew_base("a").children, alignment=""), base=None),
                Node(token="b"),
            ],
            id="issue-684-skew-substack",
        ),
        pytest.param(
            r"\skew1\sqrt{ab}",
            [
                Node(
                    token=r"\skew",
                    children=(Node(token=r"\sqrt", children=(Node(token="a"), Node(token="b"))),),
                    attributes={"width": "0.056em"},
                ),
            ],
            id="issue-684-skew-sqrt",
        ),
        pytest.param(
            r"\skew1\smash a",
            [
                Node(
                    token=r"\skew",
                    children=(Node(token=r"\smash", children=(Node(token="a"),)),),
                    attributes={"width": "0.056em"},
                ),
            ],
            id="issue-684-skew-smash",
        ),
    ],
)
def test_walk(latex: str, expected: list) -> None:
    assert walk(latex) == expected


@pytest.mark.parametrize(
    "latex, exception",
    [
        pytest.param(r"\right)", ExtraLeftOrMissingRightError, id=r"missing-\left"),
        pytest.param(r"\left(x", ExtraLeftOrMissingRightError, id=r"missing-\right"),
        pytest.param(r"\middle|", ExtraLeftOrMissingRightError, id=r"missing-\left"),
        pytest.param(r"{ \over 2}", NumeratorNotFoundError, id="fraction-without-numerator"),
        pytest.param(r"{1 \over }", DenominatorNotFoundError, id="fraction-without-denominator"),
        pytest.param(r"1_", MissingSuperScriptOrSubscriptError, id="missing-subscript"),
        pytest.param(r"1^", MissingSuperScriptOrSubscriptError, id="missing-superscript"),
        pytest.param(r"1_2_3", DoubleSubscriptsError, id="double-subscript"),
        pytest.param(r"1^2^3", DoubleSuperscriptsError, id="double-superscript"),
        pytest.param(r"\genfrac(){1pt}4ab", InvalidStyleForGenfracError, id="invalid-style-for-genfrac"),
        pytest.param(r"\begin{array}\end{array1}", MissingEndError, id="missing-end"),
        pytest.param(r"\begin{matrix*}[xxx]\end{matrix*}", InvalidAlignmentError, id="invalid-alignment"),
        pytest.param(r"\skew{}\hat b", InvalidWidthError, id="invalid-width"),
        pytest.param(r"\skew{X}\hat b", InvalidWidthError, id="invalid-width-not-number"),
        pytest.param(r"\skew1", NoAvailableTokensError, id="issue-684-skew-without-accent"),
        pytest.param(r"\skew1\hat", NoAvailableTokensError, id="issue-684-skew-without-base"),
        pytest.param(r"\skew1\color{red} a", NoAvailableTokensError, id="issue-684-skew-color"),
        pytest.param(r"\skew1\textcolor{red}{x}", NoAvailableTokensError, id="issue-684-skew-textcolor"),
        pytest.param(r"\skew1\textbf a", NoAvailableTokensError, id="issue-684-skew-textbf"),
        pytest.param(r"\skew1\text{ab}c", NoAvailableTokensError, id="issue-684-skew-text"),
        pytest.param(r"\skew1\left( a", ExtraLeftOrMissingRightError, id="issue-684-skew-left"),
        pytest.param(r"\skew1\big a", NoAvailableTokensError, id="issue-684-skew-big"),
        pytest.param(
            r"\newcommand{\h}[1]{\hat{#1}}\skew1\h", NoAvailableTokensError, id="issue-684-skew-macro-without-base"
        ),
        pytest.param(r"{\skew1\hat}x", NoAvailableTokensError, id="issue-684-skew-base-at-closing-brace"),
        pytest.param(r"{\skew1}a", NoAvailableTokensError, id="issue-684-skew-accent-at-closing-brace"),
        pytest.param(r"\frac{\skew1}{y}", NoAvailableTokensError, id="issue-684-skew-in-a-numerator"),
        pytest.param(r"x^{\skew1}y", MissingSuperScriptOrSubscriptError, id="issue-684-skew-in-a-superscript"),
        pytest.param(r"\skew1}a", NoAvailableTokensError, id="issue-684-skew-extra-closing-brace"),
        pytest.param(r"{\skew1", NoAvailableTokensError, id="issue-684-skew-in-an-unclosed-group"),
        pytest.param(r"\left(\skew1\hat\right)", NoAvailableTokensError, id="issue-684-skew-base-at-right"),
        pytest.param(r"\sqrt[\skew1\hat]{x}", NoAvailableTokensError, id="issue-684-skew-base-at-closing-bracket"),
        pytest.param(r"\skew1\hat&b", NoAvailableTokensError, id="issue-684-skew-base-at-ampersand"),
        pytest.param(r"\begin{matrix}\skew1&b\end{matrix}", NoAvailableTokensError, id="issue-684-skew-in-a-cell"),
        pytest.param(r"\skew1\hskip a", NoAvailableTokensError, id="issue-684-skew-dimension-accent"),
        pytest.param(r"\skew1{\colorbox{red}}a", NoAvailableTokensError, id="issue-684-skew-text-accent"),
        pytest.param(r"\skew1\leftroot a", NoAvailableTokensError, id="issue-684-skew-discarded-base"),
        pytest.param(r"\skew1\def a", NoAvailableTokensError, id="issue-684-skew-definition-accent"),
        pytest.param(r"\skew1\newcommand a", NoAvailableTokensError, id="issue-684-skew-newcommand-accent"),
        pytest.param(r"\skew1\newenvironment a", NoAvailableTokensError, id="issue-684-skew-newenvironment-accent"),
        pytest.param(r"\skew1\color a", NoAvailableTokensError, id="issue-684-skew-color-accent"),
        pytest.param(r"\sideset a", NoAvailableTokensError, id="sideset-without-its-arguments"),
        pytest.param(r"{\mathchoice}", NoAvailableTokensError, id="mathchoice-without-arguments"),
        pytest.param(r"{\mathchoice{a}}", NoAvailableTokensError, id="mathchoice-with-one-argument"),
        pytest.param(r"\mathchoice{a}{b}{c}", NoAvailableTokensError, id="mathchoice-with-three-arguments"),
        pytest.param(r"\skew1\sum\mathchoice", NoAvailableTokensError, id="issue-684-skew-mathchoice-base"),
        pytest.param(r"\skew1\genfrac}a", NoAvailableTokensError, id="issue-684-skew-base-is-a-closing-brace"),
        pytest.param(r"\skew1\sideset a", NoAvailableTokensError, id="issue-684-skew-sideset-accent"),
        pytest.param(r"\skew1\frac ab", NoAvailableTokensError, id="issue-684-skew-two-argument-accent"),
        pytest.param(r"\limits^{\pi}", LimitsMustFollowMathOperatorError, id="limits-must-follow-math-operator-blank"),
        pytest.param(r"5\limits^{\pi}", LimitsMustFollowMathOperatorError, id="limits-must-follow-math-operator"),
        pytest.param(r"x^2'", DoubleSuperscriptsError, id="issue-392"),
    ],
)
def test_error(latex: str, exception: Union[tuple[Any, ...], Any]) -> None:
    with pytest.raises(exception):
        walk(latex)


def _skew_through_macros(count: int) -> str:
    r"""\skew1 with its accent given through a chain of count macros, the last of which expands to \hat."""
    names = [rf"\macro{first}{second}" for first, second in itertools.product(string.ascii_lowercase, repeat=2)][:count]
    definitions = "".join(rf"\def{name}{{{body}}}" for name, body in zip(names, [*names[1:], r"\hat"]))
    return rf"{definitions}\skew1{names[0]} a"


def test_skew_accent_through_macros_to_the_depth_limit() -> None:
    assert walk(_skew_through_macros(MAX_MACRO_DEPTH)) == walk(r"\skew1\hat a")


def test_skew_accent_through_macros_past_the_depth_limit() -> None:
    with pytest.raises(RecursionError, match=rf"^Maximum macro expansion depth \({MAX_MACRO_DEPTH}\) exceeded$"):
        walk(_skew_through_macros(MAX_MACRO_DEPTH + 1))


def test_skew_accent_in_display() -> None:
    summation = Node(token="_", children=(Node(token=r"\sum"), Node(token="i")), modifier=r"\limits")
    assert walk(r"\skew1{\sum_i}a", display="block") == [_skew_definition(summation, base="a")]


def test_skew_in_a_macro_that_expands_to_itself() -> None:
    with pytest.raises(RecursionError, match=rf"^Maximum macro expansion depth \({MAX_MACRO_DEPTH}\) exceeded$"):
        walk(r"\def\h{\skew1{\h x}}\h a")


def test_skew_accent_macro_expanding_to_itself() -> None:
    with pytest.raises(RecursionError, match=rf"^Maximum macro expansion depth \({MAX_MACRO_DEPTH}\) exceeded$"):
        walk(r"\def\h{\h}\skew1\h a")
