# -*- coding: utf-8 -*-
"""Regra de nomes usada por preparar_gps.py e publicar_gps.py:
segunda a quinta = um arquivo por dia; sexta, sábado e domingo = um arquivo só."""
from datetime import date, timedelta


def fim_de_semana(dia):
    """'2026-11-28' -> ['2026-11-27', '2026-11-28', '2026-11-29']; None de segunda a quinta."""
    d = date.fromisoformat(dia)
    if d.weekday() < 4:
        return None
    sexta = d - timedelta(days=d.weekday() - 4)
    return [(sexta + timedelta(days=i)).isoformat() for i in range(3)]


def chave_grupo(dias):
    return f"{dias[0]}-a-{dias[-1]}"


def dias_da_chave(chave):
    """'2026-11-27-a-2026-11-29' -> os 3 dias; '2026-11-24' -> ['2026-11-24']."""
    if "-a-" not in chave:
        return [chave]
    inicio, fim = (date.fromisoformat(x) for x in chave.split("-a-"))
    return [(inicio + timedelta(days=i)).isoformat() for i in range((fim - inicio).days + 1)]
