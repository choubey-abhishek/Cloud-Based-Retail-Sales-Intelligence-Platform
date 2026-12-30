"""Exceptions for failures that stop a pipeline run."""


class PipelineError(Exception):
    """Base class for expected pipeline failures."""


class ExtractionError(PipelineError):
    """The source file could not be read or has the wrong structure."""


class TransformError(PipelineError):
    """The source data could not be interpreted safely."""


class LoadError(PipelineError):
    """The transformed data could not be stored."""
