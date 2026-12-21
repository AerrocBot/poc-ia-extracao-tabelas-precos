class ExtractionError(Exception):
    """Falha esperada que impede a entrega dos dados."""
    code = 4


class InputError(ExtractionError):
    code = 2


class DependencyError(ExtractionError):
    code = 3


class LayoutError(ExtractionError):
    code = 4


class ValidationError(ExtractionError):
    code = 4


class OutputError(ExtractionError):
    code = 5


class ProviderError(ExtractionError):
    """Falha sanitizada do serviço externo opcional."""
    code = 6
