class LaTeX2MathMLError(Exception):
    pass


class NumeratorNotFoundError(LaTeX2MathMLError):
    pass


class DenominatorNotFoundError(LaTeX2MathMLError):
    pass


class ExtraLeftOrMissingRightError(LaTeX2MathMLError):
    pass


class MissingSuperScriptOrSubscriptError(LaTeX2MathMLError):
    pass


class DoubleSubscriptsError(LaTeX2MathMLError):
    pass


class DoubleSuperscriptsError(LaTeX2MathMLError):
    pass


class NoAvailableTokensError(LaTeX2MathMLError):
    pass


class InvalidStyleForGenfracError(LaTeX2MathMLError):
    pass


class MissingEndError(LaTeX2MathMLError):
    pass


class InvalidAlignmentError(LaTeX2MathMLError):
    pass


class InvalidWidthError(LaTeX2MathMLError):
    pass


class LimitsMustFollowMathOperatorError(LaTeX2MathMLError):
    pass
