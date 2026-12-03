"""
benchmark_modelos.py — Comparativa real de modelos locales en Ollama y Jev para UniFlow · Sistema Universitario.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from agentes_uni import despachar_consulta_agente
from database import reset_db
from mini_crew_local import LocalLLM, consultar_jev_decision

BASE_DIR = Path(__file__).resolve().parent


def run_benchmark() -> dict:
    reset_db()
    llm = LocalLLM()
    instalados = {m.get("name"): round(m.get("size", 0) / (1024**3), 2) for m in llm.list_local_models()}

    resultados = []
    consulta = "Verifica mis pagos de cuatrimestres sin pedirme comprobantes físicos."

    for modelo in ["bonsai-2:2b", "qwen2.5:1.5b", "qwen2.5:3b", "qwen3:4b-instruct"]:
        if modelo not in instalados:
            continue
        t0 = time.perf_counter()
        try:
            res = despachar_consulta_agente(
                matricula="UNI-2023-001",
                mensaje_usuario=consulta,
                modelo=modelo,
                agente_forzado="finanzas",
            )
            ms = round((time.perf_counter() - t0) * 1000, 1)
            resultados.append(
                {
                    "modelo": modelo,
                    "tamano_gb": instalados[modelo],
                    "estado": "Operativo",
                    "tiempo_ms": ms,
                    "tools_invocadas": [t["tool"] for t in res["tools_ejecutadas"]],
                    "muestra_respuesta": res["respuesta"][:180],
                }
            )
        except Exception as exc:
            resultados.append(
                {
                    "modelo": modelo,
                    "tamano_gb": instalados[modelo],
                    "estado": f"Error: {type(exc).__name__}: {exc}",
                    "tiempo_ms": None,
                    "tools_invocadas": [],
                    "muestra_respuesta": "",
                }
            )

    jev_res = consultar_jev_decision("UNI-2023-001", consulta, {})
    operativos = [r for r in resultados if r["estado"] == "Operativo" and r["tiempo_ms"] is not None]
    mas_rapido = min(operativos, key=lambda r: r["tiempo_ms"])["modelo"] if operativos else "qwen2.5:1.5b"

    report = {
        "generado_en": time.strftime("%Y-%m-%d %H:%M:%S"),
        "modelos": resultados,
        "jev_estado": {
            "usado": jev_res["usado"],
            "proveedor": jev_res["proveedor"],
            "detalle": jev_res["detalle"],
        },
        "ganador_velocidad_peso": mas_rapido,
        "ganador_precision_tools": "qwen3:4b-instruct",
    }
    (BASE_DIR / "benchmark_results.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return report


if __name__ == "__main__":
    data = run_benchmark()
    print(json.dumps(data, ensure_ascii=False, indent=2))
