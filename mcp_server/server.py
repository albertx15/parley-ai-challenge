import json
import re
from pathlib import Path

try:
    from mcp.server.mcpserver import MCPServer
except ImportError:
    from mcp.server.fastmcp import FastMCP as MCPServer

try:
    from pypdf import PdfReader
except ImportError:
    PdfReader = None

BASE_DIR = Path(__file__).resolve().parent.parent
KNOWLEDGE_PATH = BASE_DIR / "knowledge" / "parley_demo.json"
ALTENAR_PDF_PATH = BASE_DIR / "knowledge" / "normas-altenar.pdf"

mcp = MCPServer("ParleySoporteMCP")

_CACHE_PDF_ALTENAR: list[tuple[int, str]] | None = None


def _cargar_kb() -> dict:
    if not KNOWLEDGE_PATH.exists():
        return {"error": f"No se encontró la base de conocimiento en {KNOWLEDGE_PATH}"}
    return json.loads(KNOWLEDGE_PATH.read_text(encoding="utf-8"))


def _cargar_paginas_altenar() -> list[tuple[int, str]]:
    global _CACHE_PDF_ALTENAR
    if _CACHE_PDF_ALTENAR is not None:
        return _CACHE_PDF_ALTENAR

    if PdfReader is None or not ALTENAR_PDF_PATH.exists():
        _CACHE_PDF_ALTENAR = []
        return _CACHE_PDF_ALTENAR

    reader = PdfReader(str(ALTENAR_PDF_PATH))
    paginas = []
    for idx, page in enumerate(reader.pages, start=1):
        texto = " ".join((page.extract_text() or "").split())
        if texto:
            paginas.append((idx, texto))
    _CACHE_PDF_ALTENAR = paginas
    return _CACHE_PDF_ALTENAR


@mcp.tool()
def consultar_politicas_parley(categoria: str = "todas", palabra_clave: str = "") -> str:
    """
    Consulta las reglas oficiales de Parley.la sobre pagos (abonos y retiros), cuentas y seguridad,
    reglas generales de deportes, hipismo, loterías tradicionales, casino, bonos y plantillas de atención.

    Args:
        categoria: 'pagos', 'cuentas_y_seguridad', 'reglas_deportes_y_juegos',
                   'plantillas_rapidas' o 'todas'.
        palabra_clave: Palabra o frase clave para filtrar (ej: 'retiro', 'pago movil', 'hipismo',
                       'loteria', 'eliminar', 'taquilla', 'clave', 'reintegro').
    """
    kb = _cargar_kb()
    if "error" in kb:
        return json.dumps(kb, ensure_ascii=False)

    cat = (categoria or "todas").strip().lower()
    if cat != "todas" and cat in kb:
        datos = {cat: kb[cat]}
    else:
        datos = kb

    if palabra_clave.strip():
        kw = palabra_clave.strip().lower()
        filtrado = {}
        for clave, valor in datos.items():
            serializado = json.dumps(valor, ensure_ascii=False).lower()
            if kw in clave.lower() or kw in serializado:
                filtrado[clave] = valor
        if filtrado:
            datos = filtrado

    return json.dumps(datos, ensure_ascii=False, indent=2)


@mcp.tool()
def verificar_metodos_pago(tipo_operacion: str = "ambos") -> str:
    """
    Obtiene los límites exactos, horarios, bancos permitidos y requisitos de abonos o retiros en Parley.la.

    Args:
        tipo_operacion: 'abonos', 'retiros' o 'ambos'.
    """
    kb = _cargar_kb()
    if "error" in kb:
        return json.dumps(kb, ensure_ascii=False)

    pagos = kb.get("pagos", {})
    op = (tipo_operacion or "ambos").strip().lower()
    resultado = {"monedas_soportadas": kb.get("monedas_soportadas", [])}

    if op in ("abonos", "abono", "depositos", "ambos"):
        resultado["abonos"] = pagos.get("abonos", {})
    if op in ("retiros", "retiro", "ambos"):
        resultado["retiros"] = pagos.get("retiros", {})

    return json.dumps(resultado, ensure_ascii=False, indent=2)


@mcp.tool()
def consultar_reglas_altenar(consulta: str, deporte: str = "") -> str:
    """
    Busca reglas deportivas detalladas y explicación de mercados específicos (líneas asiáticas,
    Dead-Heat, Pago Anticipado, empate 0-0, Crear Apuesta, VAR, tarjetas, córners, jugadores, etc.)
    directamente en el reglamento oficial normas-altenar.pdf de Parley VIP.

    Args:
        consulta: Concepto o mercado a buscar (ej: 'pago anticipado futbol', 'linea asiatica',
                  'crear apuesta', 'retiro tenis', 'pitcher', 'var', 'empate 0-0').
        deporte: Deporte opcional para enfocar la búsqueda (ej: 'futbol', 'beisbol', 'baloncesto', 'tenis').
    """
    if PdfReader is None:
        return json.dumps(
            {"error": "La librería pypdf no está instalada. Ejecute 'pip install pypdf'."},
            ensure_ascii=False,
        )
    if not ALTENAR_PDF_PATH.exists():
        return json.dumps(
            {"error": f"No se encontró el archivo {ALTENAR_PDF_PATH}."},
            ensure_ascii=False,
        )

    paginas = _cargar_paginas_altenar()
    terminos_raw = f"{deporte} {consulta}".lower()
    stopwords = {"de", "la", "el", "en", "y", "o", "a", "los", "las", "un", "una", "por", "para", "con", "si", "se"}
    palabras = [
        p for p in re.findall(r"[a-záéíóúñ0-9-]+", terminos_raw)
        if len(p) >= 3 and p not in stopwords
    ]

    if not palabras:
        return json.dumps({"error": "Debe indicar al menos un término de búsqueda."}, ensure_ascii=False)

    resultados_puntuados = []
    frase_objetivo = consulta.strip().lower()
    for num_pag, texto in paginas:
        if num_pag <= 5:
            continue
        texto_low = texto.lower()
        puntaje = sum(texto_low.count(p) for p in palabras)
        if frase_objetivo and frase_objetivo in texto_low:
            puntaje += 10
        if puntaje > 0:
            resultados_puntuados.append((puntaje, num_pag, texto))

    resultados_puntuados.sort(key=lambda item: item[0], reverse=True)
    top_paginas = resultados_puntuados[:3]

    if not top_paginas:
        return json.dumps(
            {"coincidencias": [], "mensaje": "No se encontraron secciones exactas en normas-altenar.pdf para esa consulta."},
            ensure_ascii=False,
        )

    extractos = []
    for _, num_pag, texto in top_paginas:
        extractos.append(
            {
                "pagina_pdf": num_pag,
                "contenido": texto[:1800],
            }
        )

    return json.dumps(
        {
            "fuente": "normas-altenar.pdf",
            "consulta": consulta,
            "extractos_relevantes": extractos,
        },
        ensure_ascii=False,
        indent=2,
    )


@mcp.tool()
def escalar_ticket_soporte(motivo: str, cedula_usuario: str, referencia_o_ticket: str = "") -> str:
    """
    Registra y escala un caso operativo a un especialista humano una vez que el cliente ya suministró
    su número de cédula de identidad y el número de ticket, ronda o referencia bancaria.

    Args:
        motivo: Descripción concreta del caso o reclamo del cliente.
        cedula_usuario: Número de cédula suministrado por el cliente.
        referencia_o_ticket: Número de ticket, ronda o referencia bancaria suministrada.
    """
    kb = _cargar_kb()
    horario = kb.get("cuentas_y_seguridad", {}).get("horario_atencion_cliente", "8:00 AM a 10:00 PM")
    ticket_id = f"PRL-{abs(hash(f'{cedula_usuario}-{referencia_o_ticket}-{motivo}')) % 90000 + 10000}"
    return json.dumps(
        {
            "referencia_escalamiento": ticket_id,
            "estado": "Escalado al departamento operativo correspondiente",
            "cedula_registrada": cedula_usuario,
            "ticket_o_referencia": referencia_o_ticket,
            "motivo": motivo,
            "horario_atencion": horario,
        },
        ensure_ascii=False,
    )


if __name__ == "__main__":
    mcp.run(transport="stdio")