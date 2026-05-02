from typing import Any, AsyncGenerator, Awaitable, Callable, Dict, Union

from app.services.types import ServiceContext, ServiceResult

AVAILABLE_SERVICES = [
    "web_search",
    "document_analysis",
    "csv_analysis",
    "vector_search",
    "browser",
    "image_generation",
    "chart",
    "generate_pdf",
    "generate_docx",
]

STREAMING_SERVICES = {"browser"}

_RUNNERS: Dict[str, Callable[[ServiceContext, Dict[str, Any]], Awaitable[ServiceResult]]] = {}
_STREAMING_RUNNERS: Dict[
    str,
    Callable[
        [ServiceContext, Dict[str, Any]],
        AsyncGenerator[Union[Dict[str, Any], ServiceResult], None],
    ],
] = {}


def _lazy_load() -> None:
    if _RUNNERS and _STREAMING_RUNNERS:
        return
    from app.services.web_search import runner as web_search
    from app.services.document_analysis import runner as document_analysis
    from app.services.csv_analysis import runner as csv_analysis
    from app.services.vector_search import runner as vector_search
    from app.services.browser import runner as browser
    from app.services.image_generation import runner as image_generation
    from app.services.chart import runner as chart
    from app.services.generate_pdf import runner as generate_pdf
    from app.services.generate_docx import runner as generate_docx

    _RUNNERS["web_search"] = web_search.run
    _RUNNERS["document_analysis"] = document_analysis.run
    _RUNNERS["csv_analysis"] = csv_analysis.run
    _RUNNERS["vector_search"] = vector_search.run
    _RUNNERS["image_generation"] = image_generation.run
    _RUNNERS["chart"] = chart.run
    _RUNNERS["generate_pdf"] = generate_pdf.run
    _RUNNERS["generate_docx"] = generate_docx.run

    _STREAMING_RUNNERS["browser"] = browser.run_streaming


def is_streaming(service_id: str) -> bool:
    return service_id in STREAMING_SERVICES


async def run_service(service_id: str, ctx: ServiceContext, args: Dict[str, Any]) -> ServiceResult:
    if service_id not in AVAILABLE_SERVICES:
        return ServiceResult(success=False, error=f"Unknown service: {service_id}")
    _lazy_load()
    runner = _RUNNERS.get(service_id)
    if not runner:
        return ServiceResult(
            success=False,
            error=f"Service '{service_id}' is not a single-result runner",
        )
    try:
        return await runner(ctx, args or {})
    except Exception as e:
        return ServiceResult(success=False, error=f"{type(e).__name__}: {e}")


async def run_streaming_service(
    service_id: str, ctx: ServiceContext, args: Dict[str, Any]
) -> AsyncGenerator[Union[Dict[str, Any], ServiceResult], None]:
    if service_id not in AVAILABLE_SERVICES:
        yield ServiceResult(success=False, error=f"Unknown service: {service_id}")
        return
    _lazy_load()
    runner = _STREAMING_RUNNERS.get(service_id)
    if not runner:
        yield ServiceResult(
            success=False,
            error=f"Service '{service_id}' is not a streaming runner",
        )
        return
    try:
        async for item in runner(ctx, args or {}):
            yield item
    except Exception as e:
        yield ServiceResult(success=False, error=f"{type(e).__name__}: {e}")
