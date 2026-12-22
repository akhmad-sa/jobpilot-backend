from .base import BaseUrlHandler
from .generic import GenericHtmlUrlHandler
from .tyomarkkinatori import TyomarkkinatoriUrlHandler

URL_PARSER_POOL: list[type[BaseUrlHandler]] = [
    TyomarkkinatoriUrlHandler,
    # Tambah situs baru cukup di sini tanpa mengubah url_parser.py
    GenericHtmlUrlHandler,
]

__all__ = ["BaseUrlHandler", "URL_PARSER_POOL"]