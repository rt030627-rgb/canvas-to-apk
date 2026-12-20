from __future__ import annotations

import base64
import hashlib
import hmac
import http.client
import posixpath
import re
import ssl
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote, unquote, urljoin, urlsplit, urlunsplit

from .errors import C2AError  # noqa: F401
from .esm_graph import (
    ESMGraphError,
    ParsedImportMap,
    find_import_edges,
    resolve_specifier,
    rewrite_import_specifiers,
    rewrite_module_scripts,
)
from .offline_css import rewrite_css
from .offline_fetch import FetchContext, PinnedHTTPSClient, request_with_redirects
from .offline_fonts import (
    font_fallback,
)
from .offline_fonts import (
    is_google_font_file_url as _is_google_font_file_url,
)
from .offline_fonts import (
    is_google_fonts_api_url as _is_google_fonts_api_url,
)
from .offline_fonts import (
    is_google_fonts_hint_url as _is_google_fonts_hint_url,
)
from .offline_fonts import (
    looks_like_google_fonts as _looks_like_google_fonts,
)
from .offline_policy import (
    ALLOWED_HOSTS,
    MODULE_HOSTS,
    NetworkPolicyError,
    SecurityPolicyError,
    _header,
    _public_ip,  # noqa: F401
    resolve_public_ips,  # noqa: F401
    validate_url,
)
from .offline_report import (
    CHROME_USER_AGENT,
    MIB,  # noqa: F401
    BundleFailure,
    BundleResult,
    disabled_report,  # noqa: F401
    finish_report,
    new_report,
    require_complete,  # noqa: F401
    write_result,  # noqa: F401
)
from .offline_resources import _Resource, fetch_resource
from .offline_rewrite import _edit_tag_attributes, _HTMLRewriter
from .offline_types import (
    ClientResponse,
    FontBudgetExceeded,
    Limits,
    RequestClient,
    ResourceLimitError,
)


@dataclass
class _ModuleResource:
    requested_url: str
    response_url: str
    path: str
    original_bytes: bytes
    output_bytes: bytes
    content_sha256: str
    headers: dict[str, str]


@dataclass
class _Budget:
    limits: Limits
    clock: Callable[[], float]
    font_budget: bool = False
    started: float = field(init=False)
    deadline: float = field(init=False)
    request_count: int = 0
    downloaded_bytes: int = 0

    def __post_init__(self) -> None:
        self.started = self.clock()
        self.deadline = self.started + self.limits.max_seconds

    def check_time(self) -> None:
        if self.clock() >= self.deadline:
            raise ResourceLimitError("overall download time limit exceeded (60-second budget)")

    def _limit_error(self, message: str) -> ResourceLimitError:
        return FontBudgetExceeded(message) if self.font_budget else ResourceLimitError(message)

    def request_slot(self) -> None:
        self.check_time()
        if self.request_count >= self.limits.max_requests:
            label = "Google Fonts " if self.font_budget else ""
            raise self._limit_error(f"{label}request limit exceeded ({self.limits.max_requests}-request budget)")
        self.request_count += 1

    def remaining_bytes(self, resource_bytes: int) -> int:
        self.check_time()
        resource_remaining = self.limits.max_resource_bytes - resource_bytes
        total_remaining = self.limits.max_total_bytes - self.downloaded_bytes
        if resource_remaining < 0:
            label = "Google Fonts " if self.font_budget else ""
            raise self._limit_error(f"{label}single-resource byte limit exceeded ({self.limits.max_resource_bytes} bytes)")
        if total_remaining < 0:
            label = "Google Fonts " if self.font_budget else ""
            raise self._limit_error(f"{label}total download byte limit exceeded ({self.limits.max_total_bytes} bytes)")
        return min(resource_remaining, total_remaining)


class Bundler:
    def __init__(
        self,
        client: RequestClient | None = None,
        *,
        limits: Limits | None = None,
        clock: Callable[[], float] = time.monotonic,
        font_failure_policy: str = "strict",
    ) -> None:
        self.client = client or PinnedHTTPSClient()
        self.limits = limits or Limits()
        if font_failure_policy not in {"strict", "warn-fallback"}:
            raise ValueError("font_failure_policy must be strict or warn-fallback")
        self.font_failure_policy = font_failure_policy
        self.clock = clock
        self.budget = _Budget(self.limits, clock)
        font_limits = Limits(
            max_resource_bytes=self.limits.max_font_resource_bytes,
            max_total_bytes=self.limits.max_font_total_bytes,
            max_requests=self.limits.max_font_requests,
            max_seconds=self.limits.max_seconds,
            max_redirects=self.limits.max_redirects,
            max_html_bytes=self.limits.max_html_bytes,
        )
        self.font_budget = _Budget(font_limits, clock, font_budget=True)
        self.assets: dict[str, bytes] = {}
        self.resources: dict[str, _Resource] = {}
        self.module_resources: dict[str, _ModuleResource] = {}
        self.module_graph: dict[str, list[str]] = {}
        self.module_request_count = 0
        self.module_downloaded_bytes = 0
        self.react_module_instances: set[str] = set()
        self.local_files: dict[str, bytes] = {}
        self._module_document_url = ""
        self._inline_css_base_url = ""
        self._module_import_map = ParsedImportMap("", {}, {})
        self.download_records: list[dict[str, object]] = []
        self.unresolved: list[dict[str, str]] = []
        self.warnings: list[dict[str, str]] = []
        self._html_base_url = ""

    def bundle(
        self,
        html: str,
        *,
        base_url: str = "https://cdnjs.cloudflare.com/",
        local_files: Mapping[str, bytes] | None = None,
        entry_path: str | None = None,
    ) -> BundleResult:
        encoded = html.encode("utf-8")
        report = self._new_report()
        if len(encoded) > self.limits.max_html_bytes:
            self._unresolved(base_url, "input HTML exceeds parser size limit")
            return self._finish("", report)
        self._html_base_url = base_url
        try:
            self._configure_module_context(local_files, entry_path)
            rewritten = rewrite_module_scripts(html, self)
            parser = _HTMLRewriter(
                self,
                edit_tag_attributes=_edit_tag_attributes,
                google_fonts_hint_url=_is_google_fonts_hint_url,
                google_fonts_api_url=_is_google_fonts_api_url,
            )
            parser.feed(rewritten)
            parser.close()
            self.budget.check_time()
            return self._finish(parser.output(), report)
        except ESMGraphError as exc:
            self._unresolved(exc.url or base_url, str(exc))
            if "depth limit exceeded" in str(exc):
                offline = report["offline"]
                assert isinstance(offline, dict)
                offline["limit_exceeded"] = str(exc)
            self.assets.clear()
            return self._finish("", report)
        except BundleFailure as exc:
            if not self.unresolved:
                self._unresolved(base_url, str(exc))
            offline = report["offline"]
            assert isinstance(offline, dict)
            offline["limit_exceeded"] = str(exc)
            self.assets.clear()
            return self._finish("", report)

    def _new_report(self) -> dict[str, object]:
        return new_report(
            self.limits,
            self.font_failure_policy,
            self.unresolved,
            self.warnings,
            self.download_records,
        )

    def _finish(self, rewritten_html: str, report: dict[str, object]) -> BundleResult:
        return finish_report(self, rewritten_html, report)

    def _unresolved(self, url: str, reason: str) -> None:
        self.unresolved.append({"url": url, "reason": reason})

    def _warn(self, code: str, detail: str, url: str = "") -> None:
        warning = {"code": code, "detail": detail}
        if url:
            warning["url"] = url
        if warning not in self.warnings:
            self.warnings.append(warning)

    def _record_removed_attribute(self, url: str, attribute: str) -> None:
        for record in self.download_records:
            if record.get("url") == url:
                removed = record.setdefault("removed_attributes", [])
                assert isinstance(removed, list)
                if attribute not in removed:
                    removed.append(attribute)

    def _absolute_reference(self, reference: str, base_url: str) -> str | None:
        value = reference.strip().strip("\"'")
        if not value or value.startswith(("#", "data:", "blob:", "javascript:")):
            return None
        if value.startswith("//"):
            return "https:" + value
        parts = urlsplit(value)
        if not parts.scheme and not parts.netloc:
            base_parts = urlsplit(base_url)
            base_host = (base_parts.hostname or "").lower()
            if base_parts.scheme.lower() != "https" or base_host not in ALLOWED_HOSTS:
                return None
        if parts.scheme and parts.scheme.lower() not in {"http", "https"}:
            return None
        absolute = urljoin(base_url, value)
        absolute_parts = urlsplit(absolute)
        # Fragments are not sent in HTTP requests, but remain part of the source URL
        # only when the HTML itself is not rewritten (the fragment has no asset bytes).
        return urlunsplit(
            (absolute_parts.scheme, absolute_parts.netloc, absolute_parts.path, absolute_parts.query, "")
        )

    def _is_module_url(self, url: str) -> bool:
        parts = urlsplit(url)
        path = parts.path.lower()
        query = parts.query.lower()
        host = (parts.hostname or "").lower()
        return host == "esm.sh" or "+esm" in path or path.endswith(".mjs") or bool(
            re.search(r"(?:^|&)module(?:=|&|$)", query)
        )

    def _request(self, url: str, *, resource_bytes: int, module: bool = False) -> ClientResponse:
        context = FetchContext(
            client=self.client,
            limits=self.limits,
            clock=self.clock,
            budget=self.budget,
            font_budget=self.font_budget,
            module_request_count=self.module_request_count,
            module_downloaded_bytes=self.module_downloaded_bytes,
            is_module_url=self._is_module_url,
            validate_url_fn=validate_url,
            header_fn=_header,
            looks_like_google_fonts_fn=_looks_like_google_fonts,
            module_hosts=MODULE_HOSTS,
            user_agent=CHROME_USER_AGENT,
        )
        try:
            return request_with_redirects(
                context, url, resource_bytes=resource_bytes, module=module
            )
        finally:
            self.module_request_count = context.module_request_count
            self.module_downloaded_bytes = context.module_downloaded_bytes

    def _local_path(self, url: str) -> str:
        name = Path(urlsplit(url).path).name
        safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._-") or "resource.bin"
        if safe_name in {".", ".."}:
            safe_name = "resource.bin"
        token = hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]
        return f"c2a-offline-assets/{token}-{safe_name}"

    def _normalize_module_url(self, url: str) -> str:
        parts = urlsplit(url)
        scheme = parts.scheme.lower()
        if scheme == "file":
            if parts.netloc:
                raise ESMGraphError("local module URL must not contain a host", url=url)
            netloc = ""
        elif scheme in {"http", "https"}:
            if parts.username is not None or parts.password is not None:
                raise ESMGraphError("module URL user-info is not allowed", url=url)
            host = (parts.hostname or "").lower()
            netloc = host
            try:
                port = parts.port
            except ValueError as exc:
                raise ESMGraphError("malformed module URL port", url=url) from exc
            if port and port != 443:
                netloc = f"{host}:{port}"
        else:
            raise ESMGraphError(f"unsupported module URL scheme: {scheme or '(empty)'}", url=url)
        # Keep the query as part of module identity and cache/local-asset keys.
        return urlunsplit((scheme, netloc, parts.path, parts.query, ""))

    def _configure_module_context(
        self,
        local_files: Mapping[str, bytes] | None,
        entry_path: str | None,
    ) -> None:
        self.local_files = {}
        if local_files:
            for raw_path, payload in local_files.items():
                if not isinstance(raw_path, str) or "\\" in raw_path or raw_path.startswith("/"):
                    raise ESMGraphError("project module paths must be relative POSIX paths")
                normalized = posixpath.normpath(raw_path)
                if normalized != raw_path or normalized in {"", ".", ".."} or normalized.startswith("../"):
                    raise ESMGraphError(f"unsafe project module path: {raw_path}")
                if not isinstance(payload, (bytes, bytearray)):
                    raise ESMGraphError(f"project module is not bytes: {raw_path}")
                self.local_files[normalized] = bytes(payload)
        if self.local_files:
            selected = entry_path or "index.html"
            if "\\" in selected or selected.startswith("/"):
                raise ESMGraphError("entry path must be a relative POSIX path")
            normalized_entry = posixpath.normpath(selected)
            if normalized_entry != selected or selected not in self.local_files:
                raise ESMGraphError(f"project entry is missing or unsafe: {selected}")
            self._module_document_url = "file:///" + quote(selected, safe="/")
        else:
            self._module_document_url = self._html_base_url
        self._inline_css_base_url = self._module_document_url
        self._module_import_map = ParsedImportMap(self._module_document_url, {}, {})

    def _local_file_path(self, url: str) -> str:
        parts = urlsplit(url)
        if parts.scheme != "file" or parts.netloc:
            raise ESMGraphError("module does not refer to a project-local file", url=url)
        path = unquote(parts.path).lstrip("/")
        normalized = posixpath.normpath(path)
        if (
            not path
            or path.startswith("/")
            or normalized in {"", ".", ".."}
            or normalized.startswith("../")
            or normalized not in self.local_files
        ):
            raise ESMGraphError(f"local module is not present in the project: {path}", url=url)
        return normalized

    def _resolve_html_module_reference(self, reference: str, document_url: str) -> str:
        value = reference.strip()
        if not value or value.startswith(("#", "data:", "blob:", "javascript:")):
            raise ESMGraphError("empty or non-fetchable module script src", url=document_url)
        if value.startswith("//"):
            value = "https:" + value
        parts = urlsplit(value)
        if parts.scheme.lower() in {"http", "https", "file"}:
            return self._normalize_module_url(value)
        if parts.scheme:
            raise ESMGraphError(f"unsupported module script URL scheme: {parts.scheme}", url=value)
        if not self.local_files:
            raise ESMGraphError(
                "relative module script src requires a validated project file mapping",
                url=document_url,
            )
        return self._normalize_module_url(urljoin(document_url, value))

    def _module_local_path(self, identity_url: str, response_url: str) -> str:
        name = posixpath.basename(urlsplit(response_url).path) or "module"
        stem = Path(name).stem or name
        safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._-") or "module"
        token = hashlib.sha256(identity_url.encode("utf-8")).hexdigest()[:16]
        return f"c2a-offline-assets/{token}-{safe_stem}.mjs"

    @staticmethod
    def _module_local_reference(parent: str, target_path: str) -> str:
        relative = posixpath.relpath(target_path, start=parent or ".")
        if not relative.startswith((".", "/")):
            relative = "./" + relative
        return relative

    def _account_local_module_bytes(self, body: bytes, url: str) -> None:
        if len(body) > self.limits.max_module_resource_bytes:
            raise ResourceLimitError(
                f"ESM module single-resource byte limit exceeded ({self.limits.max_module_resource_bytes} bytes): {url}"
            )
        if self.module_downloaded_bytes + len(body) > self.limits.max_module_total_bytes:
            raise ResourceLimitError(
                f"ESM module total byte limit exceeded ({self.limits.max_module_total_bytes} bytes)"
            )
        self.module_downloaded_bytes += len(body)

    @staticmethod
    def _react_root_candidate(url: str) -> bool:
        parts = urlsplit(url)
        segments = [unquote(segment).lower() for segment in parts.path.split("/") if segment]
        for index, segment in enumerate(segments):
            package_segment = segment.lstrip("*")
            is_react_package = package_segment == "react" or package_segment.startswith(
                "react@"
            )
            if is_react_package:
                rest = segments[index + 1 :]
                if rest in (
                    [],
                    ["+esm"],
                    ["index.js"],
                    ["react.mjs"],
                    ["react.development.mjs"],
                    ["react.production.min.mjs"],
                    ["es2022", "react.mjs"],
                    ["es2022", "react.development.mjs"],
                    ["es2022", "react.production.min.mjs"],
                ):
                    return True
                return (
                    len(rest) == 2
                    and rest[0].startswith("es")
                    and (rest[0] == "esnext" or (len(rest[0]) == 6 and rest[0][2:].isdigit()))
                    and rest[1] in {"react.mjs", "react.development.mjs", "react.production.min.mjs"}
                )
            if (
                segment == "node_modules"
                and index + 1 < len(segments)
                and segments[index + 1].lstrip("*") == "react"
            ):
                rest = segments[index + 2 :]
                return rest in (["index.js"], ["cjs", "react.production.min.js"])
        return False

    def _register_react_instance(
        self,
        resource: _ModuleResource,
        dependencies: list[_ModuleResource],
    ) -> None:
        if not self._react_root_candidate(resource.response_url) and not self._react_root_candidate(
            resource.requested_url
        ):
            return
        if any(
            self._react_root_candidate(dependency.response_url)
            or self._react_root_candidate(dependency.requested_url)
            for dependency in dependencies
        ):
            return
        self.react_module_instances.add(resource.requested_url)
        if len(self.react_module_instances) > 1:
            instances = ", ".join(sorted(self.react_module_instances))
            raise ESMGraphError(
                f"duplicate React module instances detected; all imports must resolve to one URL: {instances}",
                url=resource.requested_url,
            )

    def _bundle_inline_module(
        self,
        source: str,
        *,
        source_url: str,
        depth: int,
        import_map: ParsedImportMap,
        module_id: str,
        output_parent: str,
        source_location: str,
    ) -> str:
        if depth > self.limits.max_module_depth:
            raise ESMGraphError(
                f"ESM module depth limit exceeded ({self.limits.max_module_depth}) at {source_location}",
                url=source_url,
            )
        body = source.encode("utf-8")
        self._account_local_module_bytes(body, source_url)
        identity = f"{module_id}@{source_url}"
        self.module_graph.setdefault(identity, [])
        edges = find_import_edges(source)
        replacements = []
        for edge in edges:
            try:
                resolved = resolve_specifier(edge.specifier, source_url, import_map)
            except ESMGraphError as exc:
                raise ESMGraphError(
                    f"{source_location}:{edge.line}:{edge.column}: {exc}", url=source_url
                ) from exc
            dependency = self._bundle_module_entry(
                resolved,
                depth=depth + 1,
                import_map=import_map,
                integrity=None,
                source_location=f"{source_location}:{edge.line}:{edge.column}",
            )
            self.module_graph[identity].append(dependency.requested_url)
            replacements.append(
                (
                    edge,
                    self._module_local_reference(output_parent, dependency.path),
                )
            )
        return rewrite_import_specifiers(source, replacements)

    def _bundle_module_entry(
        self,
        url: str,
        *,
        depth: int,
        import_map: ParsedImportMap,
        integrity: str | None,
        source_location: str,
    ) -> _ModuleResource:
        identity_url = self._normalize_module_url(url)
        existing = self.module_resources.get(identity_url)
        if existing is not None:
            if integrity:
                self._verify_sri(identity_url, existing.original_bytes, integrity)
                for record in self.download_records:
                    if record.get("url") == identity_url and integrity not in record.get("removed_sri", []):
                        values = record.get("removed_sri")
                        assert isinstance(values, list)
                        values.append(integrity)
                        record["sri_verified"] = True
            return existing
        if depth > self.limits.max_module_depth:
            raise ESMGraphError(
                f"ESM module depth limit exceeded ({self.limits.max_module_depth}) at {source_location}",
                url=identity_url,
            )

        parts = urlsplit(identity_url)
        is_local = parts.scheme == "file"
        if is_local:
            local_path = self._local_file_path(identity_url)
            if local_path.lower().endswith((".css", ".json", ".wasm")):
                raise ESMGraphError(
                    f"non-JavaScript module dependency is unsupported: {local_path}", url=identity_url
                )
            body = self.local_files[local_path]
            final_url = identity_url
            headers = {"Content-Type": "application/javascript"}
            self._account_local_module_bytes(body, identity_url)
        else:
            try:
                host, _, _ = validate_url(identity_url)
                if host in {"fonts.googleapis.com", "fonts.gstatic.com"}:
                    raise SecurityPolicyError("Google Fonts URLs cannot be used as ESM modules")
                response = self._request(identity_url, resource_bytes=0, module=True)
            except BundleFailure as exc:
                self._unresolved(identity_url, str(exc))
                raise
            except NetworkPolicyError as exc:
                self._unresolved(identity_url, str(exc))
                raise ESMGraphError(str(exc), url=identity_url) from exc
            except (OSError, ssl.SSLError, http.client.HTTPException) as exc:
                self._unresolved(identity_url, str(exc))
                raise ESMGraphError(f"module request failed: {exc}", url=identity_url) from exc
            body = response.body
            final_url = self._normalize_module_url(response.final_url or identity_url)
            headers = response.headers
            content_type = (_header(headers, "Content-Type") or "").split(";", 1)[0].strip().lower()
            if content_type and content_type not in {
                "application/javascript",
                "text/javascript",
                "application/ecmascript",
                "text/ecmascript",
                "application/x-javascript",
            }:
                raise ESMGraphError(
                    f"module response has unsupported Content-Type {content_type!r}", url=identity_url
                )

        if urlsplit(final_url).scheme != "file":
            try:
                validate_url(final_url)
            except NetworkPolicyError as exc:
                self._unresolved(final_url, str(exc))
                raise ESMGraphError(str(exc), url=final_url) from exc
        path = self._module_local_path(identity_url, final_url)
        resource = _ModuleResource(
            requested_url=identity_url,
            response_url=final_url,
            path=path,
            original_bytes=body,
            output_bytes=body,
            content_sha256=hashlib.sha256(body).hexdigest(),
            headers=dict(headers),
        )
        # Register the node before walking dependencies so cycles terminate by identity URL.
        self.module_resources[identity_url] = resource
        self.module_graph.setdefault(identity_url, [])
        self.assets[path] = body
        record: dict[str, object] | None = None
        if not is_local:
            record = {
                "url": identity_url,
                "original_url": identity_url,
                "final_url": final_url,
                "host": (urlsplit(identity_url).hostname or "").lower(),
                "status": 200,
                "bytes": len(body),
                "content_sha256": resource.content_sha256,
                "local_path": path,
                "removed_sri": [],
                "removed_attributes": [],
                "user_agent": CHROME_USER_AGENT,
                "kind": "module",
            }
            self.download_records.append(record)
        try:
            removed_sri = self._verify_sri(identity_url, body, integrity)
            if removed_sri and record is not None:
                record["removed_sri"].append(removed_sri)
                record["sri_verified"] = True
            source = body.decode("utf-8")
            edges = find_import_edges(source)
            replacements = []
            dependencies: list[_ModuleResource] = []
            for edge in edges:
                try:
                    resolved = resolve_specifier(edge.specifier, final_url, import_map)
                except ESMGraphError as exc:
                    raise ESMGraphError(
                        f"{source_location}:{edge.line}:{edge.column}: {exc}", url=identity_url
                    ) from exc
                dependency = self._bundle_module_entry(
                    resolved,
                    depth=depth + 1,
                    import_map=import_map,
                    integrity=None,
                    source_location=f"{source_location}:{edge.line}:{edge.column}",
                )
                dependencies.append(dependency)
                self.module_graph[identity_url].append(dependency.requested_url)
                replacements.append(
                    (
                        edge,
                        self._module_local_reference(posixpath.dirname(path), dependency.path),
                    )
                )
            self._register_react_instance(resource, dependencies)
            resource.output_bytes = rewrite_import_specifiers(source, replacements).encode("utf-8")
            self.assets[path] = resource.output_bytes
            return resource
        except UnicodeDecodeError as exc:
            raise ESMGraphError("JavaScript module is not valid UTF-8", url=identity_url) from exc
        except SecurityPolicyError as exc:
            self._unresolved(identity_url, str(exc))
            raise ESMGraphError(str(exc), url=identity_url) from exc
        except BundleFailure as exc:
            self._unresolved(identity_url, str(exc))
            raise

    def _verify_sri(self, url: str, body: bytes, integrity: str | None) -> str | None:
        if not integrity:
            return None
        candidates: list[tuple[str, bytes]] = []
        supported = {"sha256": hashlib.sha256, "sha384": hashlib.sha384, "sha512": hashlib.sha512}
        for token in integrity.split():
            digest_token = token.split("?", 1)[0]
            algorithm, separator, encoded_digest = digest_token.partition("-")
            if not separator or algorithm not in supported:
                continue
            try:
                digest = base64.b64decode(encoded_digest, validate=True)
            except (ValueError, base64.binascii.Error):
                continue
            candidates.append((algorithm, digest))
        if not candidates:
            raise SecurityPolicyError("SRI has no supported sha256/sha384/sha512 digest")
        matched = any(
            hmac.compare_digest(supported[algorithm](body).digest(), expected)
            for algorithm, expected in candidates
        )
        if not matched:
            raise SecurityPolicyError("SRI mismatch: downloaded bytes match no declared supported digest")
        return integrity

    def _font_fallback(self, url: str, reason: str) -> None:
        font_fallback(self._warn, self.warnings, url, reason)

    def _resource(
        self,
        url: str,
        *,
        kind: str,
        integrity: str | None = None,
        css_level: int = 0,
    ) -> str | None:
        return fetch_resource(
            self,
            url,
            kind=kind,
            integrity=integrity,
            css_level=css_level,
            validate_url_fn=validate_url,
            module_hosts=MODULE_HOSTS,
            looks_like_google_fonts_fn=_looks_like_google_fonts,
            looks_like_esm_fn=_looks_like_esm,
            user_agent=CHROME_USER_AGENT,
        )

    def _rewrite_css(
        self,
        css_text: str,
        *,
        base_url: str,
        css_level: int,
        css_path: str | None = None,
    ) -> str:
        return rewrite_css(
            self,
            css_text,
            base_url=base_url,
            css_level=css_level,
            css_path=css_path,
            validate_url_fn=validate_url,
            module_hosts=MODULE_HOSTS,
            google_fonts_api_url=_is_google_fonts_api_url,
            google_font_file_url=_is_google_font_file_url,
        )


def _looks_like_esm(body: bytes) -> bool:
    sample = body[:512 * 1024].decode("utf-8", errors="ignore")
    tokens = _javascript_tokens(sample)
    for index, (kind, value) in enumerate(tokens):
        if kind != "identifier" or value not in {"import", "export"}:
            continue
        previous = tokens[index - 1] if index else None
        following = tokens[index + 1] if index + 1 < len(tokens) else None
        if previous in {("punctuation", "."), ("punctuation", "?.")} or following is None:
            continue
        if value == "import":
            if following[0] == "string" or following[1] in {"(", "*", "{", "."}:
                return True
            if following[0] == "identifier":
                return True
        elif following[1] in {"default", "*", "{", "const", "let", "var", "function", "class"} or (
            following[1] == "async"
            and index + 2 < len(tokens)
            and tokens[index + 2][1] == "function"
        ):
            return True
    return False


def _javascript_tokens(source: str) -> list[tuple[str, str]]:
    """Tokenize enough JavaScript syntax to ignore comments and string contents."""
    tokens: list[tuple[str, str]] = []
    index = 0
    while index < len(source):
        char = source[index]
        if char.isspace():
            index += 1
            continue
        if source.startswith("//", index):
            newline = source.find("\n", index + 2)
            index = len(source) if newline < 0 else newline + 1
            continue
        if source.startswith("/*", index):
            end = source.find("*/", index + 2)
            index = len(source) if end < 0 else end + 2
            continue
        if char in "'\"`":
            quote = char
            index += 1
            while index < len(source):
                if source[index] == "\\":
                    index += 2
                elif source[index] == quote:
                    index += 1
                    break
                else:
                    index += 1
            tokens.append(("string", ""))
            continue
        if char.isalpha() or char in "_$":
            end = index + 1
            while end < len(source) and (source[end].isalnum() or source[end] in "_$"):
                end += 1
            tokens.append(("identifier", source[index:end]))
            index = end
            continue
        if source.startswith("?.", index):
            tokens.append(("punctuation", "?."))
            index += 2
            continue
        tokens.append(("punctuation", char))
        index += 1
    return tokens


def bundle_html(
    html: str,
    *,
    base_url: str = "https://cdnjs.cloudflare.com/",
    client: RequestClient | None = None,
    limits: Limits | None = None,
    clock: Callable[[], float] = time.monotonic,
    font_failure_policy: str = "strict",
    local_files: Mapping[str, bytes] | None = None,
    entry_path: str | None = None,
) -> BundleResult:
    return Bundler(
        client=client, limits=limits, clock=clock, font_failure_policy=font_failure_policy
    ).bundle(html, base_url=base_url, local_files=local_files, entry_path=entry_path)


class MockResponseClient:
    """Deterministic in-process transport for tests; never opens a network socket."""

    def __init__(self, responses: dict[str, ClientResponse]) -> None:
        self.responses = responses
        self.requests: list[tuple[str, dict[str, str]]] = []

    def request_once(
        self,
        url: str,
        *,
        headers: dict[str, str],
        timeout: float,
        max_bytes: int,
        check_deadline: Callable[[], None],
    ) -> ClientResponse:
        check_deadline()
        self.requests.append((url, dict(headers)))
        if url not in self.responses:
            raise OSError(f"no local mock fixture for {url}")
        response = self.responses[url]
        if len(response.body) > max_bytes:
            raise ResourceLimitError("mock response exceeds byte budget")
        return response
