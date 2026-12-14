from .auth import GmailAuthService
from .fetcher import GmailFetcherService
from .labels import GmailLabelService

# Alias kompatibilitas jika ada kode lama yang memanggil GmailOAuthClient
GmailOAuthClient = GmailAuthService

__all__ = [
    "GmailAuthService",
    "GmailLabelService",
    "GmailFetcherService",
    "GmailOAuthClient",
]