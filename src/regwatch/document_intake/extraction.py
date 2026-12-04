import logging
import fitz
import base64
from langchain_anthropic import ChatAnthropic
from regwatch.platform.config import MODEL_VISION
from langchain_core.messages import HumanMessage
from langfuse import observe
from regwatch.platform.config import get_langfuse, langfuse_configured
from regwatch.shared.errors import PipelineError
from regwatch.shared.llm_text import message_text
from regwatch.shared.state import RegWatchState
from regwatch.document_intake import store as document_store
logger = logging.getLogger(__name__)

_llm_vision = None


def _get_llm_vision():
    global _llm_vision
    if _llm_vision is None:
        _llm_vision = ChatAnthropic(model=MODEL_VISION, max_tokens=4096)
    return _llm_vision


def _ocr_page(img_b64: str, page_number: int):
    try:
        return _get_llm_vision().invoke([
            HumanMessage(content=[
                {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": img_b64}},
                {
                    "type": "text",
                    "text": (
                        "Extrae todo el texto de esta página de política interna. "
                        "Preserva la estructura de tablas usando formato markdown. "
                        "No omitas ningún contenido."
                    ),
                },
            ])
        ])
    except Exception as e:
        raise PipelineError(
            f"No se pudo extraer el texto de la página escaneada {page_number} ({type(e).__name__})."
        ) from e


def _trace_url() -> str:
    if not langfuse_configured():
        return ""
    try:
        return get_langfuse().get_trace_url() or ""
    except Exception as e:
        logger.warning("Langfuse trace URL unavailable (%s); continuing without it", type(e).__name__)
        return ""


@observe(name="multimodal_extract")
def multimodal_extract(state: RegWatchState) -> dict:
    trace_url = _trace_url()
    try:
        doc = fitz.open(stream=document_store.get(state["doc_hash"]), filetype="pdf")
    except LookupError:
        raise PipelineError("El documento ya no está disponible (la API se reinició o caducó); súbelo de nuevo.") from None
    except Exception as e:
        raise PipelineError(f"No se pudo leer el PDF ({type(e).__name__}); comprueba que no esté dañado.") from e
    logger.info("multimodal_extract: %s — %d pages", state["document_name"], len(doc))

    full_text_parts = []
    vision_pages = 0

    for page_num, page in enumerate(doc):
        text = page.get_text()
        if text.strip():
            full_text_parts.append(f"[Página {page_num + 1}]\n{text}")
            continue

        pix = page.get_pixmap(dpi=200)
        img_bytes = pix.tobytes("png")
        img_b64 = base64.b64encode(img_bytes).decode()

        response = _ocr_page(img_b64, page_num + 1)

        page_text = f"[Página {page_num + 1} — escaneada]\n{message_text(response)}"
        full_text_parts.append(page_text)
        vision_pages += 1

    logger.info(
        "multimodal_extract complete: %d text pages, %d vision pages",
        len(full_text_parts) - vision_pages, vision_pages,
    )
    return {
        "extracted_text": "\n\n".join(full_text_parts),
        "trace_url": trace_url,
    }
