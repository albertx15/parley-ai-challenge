from datetime import datetime, timezone
import json
import re
import sqlite3
import unicodedata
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
ALTENAR_CACHE_PATH = BASE_DIR / "knowledge" / ".altenar_cache.json"
DB_PATH = BASE_DIR / "data" / "tickets.db"

mcp = MCPServer("ParleySoporteMCP")

_CACHE_PDF_ALTENAR: list[tuple[int, str]] | None = None
_CACHE_PDF_META: tuple[int, float] | None = None


def _normalizar_texto(texto: str) -> str:
    """Elimina tildes/diacríticos mediante NFD y convierte a minúsculas."""
    if not texto:
        return ""
    sin_diacriticos = "".join(
        c for c in unicodedata.normalize("NFD", str(texto)) if unicodedata.category(c) != "Mn"
    )
    return sin_diacriticos.lower()


def _normalizar_por_caracter(texto: str) -> tuple[str, list[int]]:
    """Normaliza preservando un mapa de índices hacia el texto original."""
    chars: list[str] = []
    mapa: list[int] = []
    for idx, ch in enumerate(texto):
        norm = "".join(
            c for c in unicodedata.normalize("NFD", ch) if unicodedata.category(c) != "Mn"
        ).lower()
        for nc in norm:
            chars.append(nc)
            mapa.append(idx)
    return "".join(chars), mapa


def _extraer_ventanas_contexto(
    texto: str,
    texto_norm: str,
    mapa_idx: list[int],
    frase_norm: str,
    palabras: list[str],
    tam_ventana: int = 450,
    max_ventanas: int = 2,
) -> list[str]:
    """Extrae ventanas de ~450 caracteres alrededor de las coincidencias exactas."""
    if not texto or not mapa_idx:
        return []

    spans_norm: list[tuple[int, int]] = []
    if frase_norm and len(frase_norm) >= 3:
        for match in re.finditer(re.escape(frase_norm), texto_norm):
            spans_norm.append((match.start(), match.end()))

    if len(spans_norm) < max_ventanas:
        palabras_ordenadas = sorted(set(palabras), key=len, reverse=True)
        for palabra in palabras_ordenadas:
            for match in re.finditer(re.escape(palabra), texto_norm):
                spans_norm.append((match.start(), match.end()))
                if len(spans_norm) >= max_ventanas * 4:
                    break
            if len(spans_norm) >= max_ventanas * 4:
                break

    if not spans_norm:
        return [texto[:tam_ventana]]

    mitad = tam_ventana // 2
    ventanas_rangos: list[tuple[int, int]] = []
    ventanas_texto: list[str] = []
    largo = len(texto)

    for s_n, e_n in spans_norm:
        if len(ventanas_texto) >= max_ventanas:
            break
        orig_s = mapa_idx[s_n]
        orig_e = mapa_idx[min(e_n - 1, len(mapa_idx) - 1)] + 1
        centro = (orig_s + orig_e) // 2

        win_s = max(0, centro - mitad)
        win_e = min(largo, centro + mitad)

        if win_s > 0:
            espacio = texto.find(" ", win_s, min(largo, win_s + 25))
            if espacio != -1:
                win_s = espacio + 1
        if win_e < largo:
            espacio = texto.rfind(" ", max(0, win_e - 25), win_e)
            if espacio != -1 and espacio > win_s:
                win_e = espacio

        solapada = any(
            min(win_e, prev_e) - max(win_s, prev_s) > (tam_ventana * 0.45)
            for prev_s, prev_e in ventanas_rangos
        )
        if solapada:
            continue

        ventanas_rangos.append((win_s, win_e))
        fragmento = texto[win_s:win_e].strip()
        prefijo = "..." if win_s > 0 else ""
        sufijo = "..." if win_e < largo else ""
        ventanas_texto.append(f"{prefijo}{fragmento}{sufijo}")

    return ventanas_texto


def _cargar_kb() -> dict:
    if not KNOWLEDGE_PATH.exists():
        return {"error": f"No se encontró la base de conocimiento en {KNOWLEDGE_PATH}"}
    return json.loads(KNOWLEDGE_PATH.read_text(encoding="utf-8"))


def _cargar_paginas_altenar() -> list[tuple[int, str]]:
    global _CACHE_PDF_ALTENAR, _CACHE_PDF_META

    if not ALTENAR_PDF_PATH.exists():
        _CACHE_PDF_ALTENAR = []
        _CACHE_PDF_META = None
        return []

    stat = ALTENAR_PDF_PATH.stat()
    meta_actual = (stat.st_size, stat.st_mtime)

    if _CACHE_PDF_ALTENAR is not None and _CACHE_PDF_META == meta_actual:
        return _CACHE_PDF_ALTENAR

    # Intentar cargar desde caché en disco si el PDF no cambió de tamaño ni mtime
    if ALTENAR_CACHE_PATH.exists():
        try:
            cache_data = json.loads(ALTENAR_CACHE_PATH.read_text(encoding="utf-8"))
            if (
                cache_data.get("pdf_size") == stat.st_size
                and cache_data.get("pdf_mtime") == stat.st_mtime
                and isinstance(cache_data.get("paginas"), list)
            ):
                paginas_cache = [
                    (int(item["pagina"]), str(item["texto"]))
                    for item in cache_data["paginas"]
                    if "pagina" in item and "texto" in item
                ]
                _CACHE_PDF_ALTENAR = paginas_cache
                _CACHE_PDF_META = meta_actual
                return _CACHE_PDF_ALTENAR
        except Exception:
            pass

    if PdfReader is None:
        return []

    reader = PdfReader(str(ALTENAR_PDF_PATH))
    paginas: list[tuple[int, str]] = []
    for idx, page in enumerate(reader.pages, start=1):
        texto = " ".join((page.extract_text() or "").split())
        if texto:
            paginas.append((idx, texto))

    try:
        ALTENAR_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        payload_cache = {
            "pdf_size": stat.st_size,
            "pdf_mtime": stat.st_mtime,
            "paginas": [{"pagina": num, "texto": txt} for num, txt in paginas],
        }
        tmp_cache = ALTENAR_CACHE_PATH.with_suffix(".tmp")
        tmp_cache.write_text(json.dumps(payload_cache, ensure_ascii=False), encoding="utf-8")
        tmp_cache.replace(ALTENAR_CACHE_PATH)
    except Exception:
        pass

    _CACHE_PDF_ALTENAR = paginas
    _CACHE_PDF_META = meta_actual
    return _CACHE_PDF_ALTENAR


def _guardar_ticket_sqlite(motivo: str, cedula: str, referencia: str) -> tuple[str, str]:
    """Inserta el ticket en SQLite y retorna (codigo_ticket, creado_en) solo tras commit exitoso."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    creado_en = datetime.now(timezone.utc).isoformat()
    conn = sqlite3.connect(str(DB_PATH), timeout=10)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS tickets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                codigo_ticket TEXT UNIQUE,
                cedula TEXT NOT NULL,
                referencia TEXT NOT NULL,
                motivo TEXT NOT NULL,
                estado TEXT DEFAULT 'ESCALADO',
                creado_en TEXT NOT NULL
            )
            """
        )
        cursor = conn.execute(
            """
            INSERT INTO tickets (cedula, referencia, motivo, estado, creado_en)
            VALUES (?, ?, ?, 'ESCALADO', ?)
            """,
            (cedula, referencia, motivo, creado_en),
        )
        row_id = cursor.lastrowid
        codigo_ticket = f"PRL-{row_id:04d}"
        conn.execute(
            "UPDATE tickets SET codigo_ticket = ? WHERE id = ?",
            (codigo_ticket, row_id),
        )
        conn.commit()
        return codigo_ticket, creado_en
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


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

    categorias_disponibles = [k for k, v in kb.items() if isinstance(v, dict)]
    cat_norm = _normalizar_texto((categoria or "todas").strip())
    cat_match = next((k for k in kb.keys() if _normalizar_texto(k) == cat_norm), None)

    if cat_norm != "todas" and cat_match is not None:
        datos = {cat_match: kb[cat_match]}
    else:
        datos = kb

    kw_raw = (palabra_clave or "").strip()
    if kw_raw:
        kw_norm = _normalizar_texto(kw_raw)
        filtrado: dict = {}
        for clave, valor in datos.items():
            clave_norm = _normalizar_texto(clave)
            if isinstance(valor, dict):
                sub_filtrado = {}
                for sub_clave, sub_val in valor.items():
                    sub_norm = _normalizar_texto(sub_clave)
                    val_norm = _normalizar_texto(json.dumps(sub_val, ensure_ascii=False))
                    if kw_norm in sub_norm or kw_norm in val_norm:
                        sub_filtrado[sub_clave] = sub_val
                if sub_filtrado:
                    filtrado[clave] = sub_filtrado
                elif kw_norm in clave_norm:
                    filtrado[clave] = valor
            else:
                val_norm = _normalizar_texto(json.dumps(valor, ensure_ascii=False))
                if kw_norm in clave_norm or kw_norm in val_norm:
                    filtrado[clave] = valor

        if not filtrado:
            return json.dumps(
                {
                    "mensaje": f"No se encontró coincidencia exacta para '{kw_raw}'.",
                    "categorias_disponibles": categorias_disponibles,
                },
                ensure_ascii=False,
                indent=2,
            )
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
    op = _normalizar_texto((tipo_operacion or "ambos").strip())
    resultado = {"monedas_soportadas": kb.get("monedas_soportadas", [])}

    if op in ("abonos", "abono", "depositos", "deposito", "ambos"):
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
    if not ALTENAR_PDF_PATH.exists():
        return json.dumps(
            {"error": f"No se encontró el archivo {ALTENAR_PDF_PATH}."},
            ensure_ascii=False,
        )
    if PdfReader is None and not ALTENAR_CACHE_PATH.exists():
        return json.dumps(
            {"error": "La librería pypdf no está instalada. Ejecute 'pip install pypdf'."},
            ensure_ascii=False,
        )

    paginas = _cargar_paginas_altenar()
    terminos_norm = _normalizar_texto(f"{deporte} {consulta}")
    stopwords = {"de", "la", "el", "en", "y", "o", "a", "los", "las", "un", "una", "por", "para", "con", "si", "se"}
    palabras = [
        p for p in re.findall(r"[a-z0-9-]+", terminos_norm)
        if len(p) >= 3 and p not in stopwords
    ]

    if not palabras:
        return json.dumps({"error": "Debe indicar al menos un término de búsqueda."}, ensure_ascii=False)

    resultados_puntuados: list[tuple[float, int, str, str, list[int]]] = []
    frase_norm = _normalizar_texto(consulta.strip())

    for num_pag, texto in paginas:
        texto_norm, mapa_idx = _normalizar_por_caracter(texto)
        conteos = [texto_norm.count(p) for p in palabras]
        palabras_presentes = sum(1 for c in conteos if c > 0)
        if palabras_presentes == 0:
            continue

        puntaje = sum(min(c, 5) for c in conteos) + (palabras_presentes * 4.0)
        if frase_norm and frase_norm in texto_norm:
            puntaje += 15.0

        # Reducir ligeramente prioridad de páginas de índice llenas de puntos suspensivos
        if texto.count(".....") >= 3:
            puntaje *= 0.6

        resultados_puntuados.append((puntaje, num_pag, texto, texto_norm, mapa_idx))

    resultados_puntuados.sort(key=lambda item: item[0], reverse=True)
    top_paginas = resultados_puntuados[:3]

    if not top_paginas:
        return json.dumps(
            {"coincidencias": [], "mensaje": "No se encontraron secciones exactas en normas-altenar.pdf para esa consulta."},
            ensure_ascii=False,
        )

    extractos = []
    for _, num_pag, texto, texto_norm, mapa_idx in top_paginas:
        ventanas = _extraer_ventanas_contexto(
            texto=texto,
            texto_norm=texto_norm,
            mapa_idx=mapa_idx,
            frase_norm=frase_norm,
            palabras=palabras,
            tam_ventana=450,
            max_ventanas=2,
        )
        extractos.append(
            {
                "pagina_pdf": num_pag,
                "contenido": " [...] ".join(ventanas),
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

    cedula_limpia = (cedula_usuario or "").strip()
    referencia_limpia = (referencia_o_ticket or "").strip()
    motivo_limpio = (motivo or "").strip()

    try:
        ticket_id, creado_en = _guardar_ticket_sqlite(
            motivo=motivo_limpio,
            cedula=cedula_limpia,
            referencia=referencia_limpia,
        )
    except Exception:
        return json.dumps(
            {
                "error": "No fue posible registrar el ticket en la base de datos en este momento.",
            },
            ensure_ascii=False,
        )

    return json.dumps(
        {
            "referencia_escalamiento": ticket_id,
            "estado": "ESCALADO",
            "mensaje": "Escalado al departamento operativo correspondiente",
            "cedula_registrada": cedula_limpia,
            "ticket_o_referencia": referencia_limpia,
            "motivo": motivo_limpio,
            "creado_en": creado_en,
            "horario_atencion": horario,
        },
        ensure_ascii=False,
    )


if __name__ == "__main__":
    mcp.run(transport="stdio")
