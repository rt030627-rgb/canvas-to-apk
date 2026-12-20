"""Content-Security-Policy helpers for c2a's local web UI."""


def ui_csp(host: str, preview_port: int = 8788) -> str:
    """Build the UI CSP while preserving the preview origin format."""
    authority_host = f"[{host}]" if ":" in host and not host.startswith("[") else host
    preview_origin = f"http://{authority_host}:{preview_port}"
    return (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: blob:; "
        f"connect-src 'self' {preview_origin}; "
        f"frame-src {preview_origin}; "
        "frame-ancestors 'none'; object-src 'none'; base-uri 'none'"
    )
