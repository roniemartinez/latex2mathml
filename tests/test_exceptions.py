import inspect

import pytest

from latex2mathml import exceptions
from latex2mathml.converter import convert
from latex2mathml.exceptions import (
    DenominatorNotFoundError,
    DoubleSubscriptsError,
    DoubleSuperscriptsError,
    ExtraLeftOrMissingRightError,
    InvalidAlignmentError,
    InvalidStyleForGenfracError,
    InvalidWidthError,
    LaTeX2MathMLError,
    LimitsMustFollowMathOperatorError,
    MissingEndError,
    MissingSuperScriptOrSubscriptError,
    NoAvailableTokensError,
    NumeratorNotFoundError,
)

ALL_SUBCLASSES = (
    NumeratorNotFoundError,
    DenominatorNotFoundError,
    ExtraLeftOrMissingRightError,
    MissingSuperScriptOrSubscriptError,
    DoubleSubscriptsError,
    DoubleSuperscriptsError,
    NoAvailableTokensError,
    InvalidStyleForGenfracError,
    MissingEndError,
    InvalidAlignmentError,
    InvalidWidthError,
    LimitsMustFollowMathOperatorError,
)


def test_base_class_is_exception() -> None:
    assert issubclass(LaTeX2MathMLError, Exception)


@pytest.mark.parametrize("exc_cls", ALL_SUBCLASSES)
def test_explicit_exceptions_subclass_base(exc_cls: type[Exception]) -> None:
    assert issubclass(exc_cls, LaTeX2MathMLError)


def test_all_module_exceptions_subclass_base() -> None:
    defined = [
        obj
        for _, obj in inspect.getmembers(exceptions, inspect.isclass)
        if issubclass(obj, BaseException) and obj is not LaTeX2MathMLError
    ]
    assert set(ALL_SUBCLASSES) == set(defined)
    for exc_cls in defined:
        assert issubclass(exc_cls, LaTeX2MathMLError)


@pytest.mark.parametrize(
    ("latex", "specific_exc"),
    [
        (r"a_1_2", DoubleSubscriptsError),
        (r"a^1^2", DoubleSuperscriptsError),
        (r"\left(a", ExtraLeftOrMissingRightError),
        (r"\begin{matrix}a", MissingEndError),
    ],
)
def test_convert_errors_caught_by_base_and_specific_class(latex: str, specific_exc: type[LaTeX2MathMLError]) -> None:
    with pytest.raises(LaTeX2MathMLError) as exc_info:
        convert(latex)
    assert isinstance(exc_info.value, specific_exc)
