def merge_with_directives(base: dict, override: dict) -> dict:
    """Merge override into base, honouring the key suffixes ~ (delete), = (replace whole), + (append), - (remove)."""
    raise NotImplementedError
