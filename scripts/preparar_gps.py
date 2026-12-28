#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Prepara os arquivos de GPS dos ônibus metropolitanos recebidos do órgão para publicação.

O que faz:
  1. Lê o arquivo recebido (.zip com o CSV ou o JSON dentro, ou o próprio .csv/.json),
     em partes, sem carregar tudo na memória. No JSON, cada viagem traz a lista de
     detecções; cada detecção vira uma linha, com as mesmas colunas do CSV.
  2. Confere se as colunas são as esperadas.
  3. Só no CSV: corrige latitude/longitude estragadas pelo Excel
     (ex.: '-1.987.577' -> '-19.87577'; '-4.378.705' -> '-43.78705').
  4. Converte data_referencia e data_escala para AAAA-MM-DD.
  5. Separa pela coluna data_referencia e grava compactado em data/:
       segunda a quinta, um arquivo por dia:
        gps-onibus-metropolitano-AAAA-MM-DD.csv.gz
       sexta, sábado e domingo, um arquivo só:
        gps-onibus-metropolitano-AAAA-MM-DD-a-AAAA-MM-DD.csv.gz
       (se faltar um dos 3 dias no que foi recebido, os outros ficam separados e o script avisa)
  6. Mostra um resumo e PARA se houver problema.

Uso (raiz do repositório, venv ativado):
  python scripts/preparar_gps.py                                    # o que estiver na pasta data/
  python scripts/preparar_gps.py "L:\\caminho\\arquivo.zip"        # um arquivo
  python scripts/preparar_gps.py "L:\\caminho\\pasta"              # todos os .zip/.csv/.json da pasta
  python scripts/preparar_gps.py "arquivo.zip" --substituir         # refaz dias já preparados

O arquivo recebido que estiver na pasta data/ é APAGADO no final, só se tudo deu certo
(use --manter para não apagar). Arquivos de qualquer outra pasta nunca são apagados.

Se a variável REDE_GPS estiver no .env, dá para informar só o nome do arquivo.
"""
import argparse
import csv
import gzip
import io
import json
import os
import re
import shutil
import sys
import zipfile
from pathlib import Path

import pandas as pd

from gps_comum import chave_grupo, fim_de_semana

COLUNAS = [
    "data_referencia", "cod_linha", "nome_atendimento", "consorcio", "posicao", "sentido",
    "prefixo_veiculo", "data_escala", "inicio_viagem_realizado", "fim_viagem_realizado",
    "data_hora_gps", "latitude", "longitude", "id_ponto", "entrada_ponto",
]
COLUNAS_DETECCAO = ["data_hora_gps", "latitude", "longitude", "id_ponto", "entrada_ponto"]
COLUNAS_VIAGEM = [c for c in COLUNAS if c not in COLUNAS_DETECCAO]
PREFIXO = "gps-onibus-metropolitano"
RAIZ = Path(__file__).resolve().parent.parent
PARTE = 500_000                       # linhas lidas por vez
LIMITE_PROBLEMAS = 0.01               # para se mais de 1% das linhas tiver problema
# Região Metropolitana de BH, com folga
FAIXA_LAT = (-21.0, -18.5)
FAIXA_LON = (-45.0, -43.0)


def carregar_env(arquivo=RAIZ / ".env"):
    if Path(arquivo).exists():
        for linha in Path(arquivo).read_text(encoding="utf-8-sig").splitlines():
            linha = linha.strip()
            if linha and not linha.startswith("#") and "=" in linha:
                k, v = linha.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


# ------------------------------------------------------------------ correções
def corrigir_coordenada(serie):
    """Recupera a coordenada a partir dos dígitos.
    Na RMBH a latitude é sempre -19,x ou -20,x e a longitude -43,x ou -44,x:
    sempre 2 dígitos antes da vírgula. Funciona também se o valor já vier certo
    ('-19.875345' ou '-19,875345')."""
    digitos = serie.str.replace(r"[^0-9]", "", regex=True).str[:9]
    valor = "-" + digitos.str[:2] + "." + digitos.str[2:]
    numero = pd.to_numeric(valor.where(digitos.str.len() >= 3), errors="coerce").round(6)
    texto = numero.map(lambda x: "" if pd.isna(x) else f"{x:.6f}".rstrip("0").rstrip("."))
    return numero, texto


def coordenada_json(serie):
    """No JSON a coordenada já vem como número: só arredonda, sem tentar corrigir."""
    numero = pd.to_numeric(serie, errors="coerce").round(6)
    texto = numero.map(lambda x: "" if pd.isna(x) else f"{x:.6f}".rstrip("0").rstrip("."))
    return numero, texto


def data_iso(serie):
    """'19/09/2026' -> '2026-09-19' (aceita também valores já em AAAA-MM-DD)."""
    br = pd.to_datetime(serie, format="%d/%m/%Y", errors="coerce")
    iso = pd.to_datetime(serie, format="%Y-%m-%d", errors="coerce")
    d = br.fillna(iso)
    return d.dt.strftime("%Y-%m-%d").fillna("")


# ------------------------------------------------------------------ leitura
def abrir_entradas(caminho):
    """Gera (nome, arquivo-texto) para cada CSV/JSON dentro do .zip ou o próprio .csv/.json."""
    if caminho.suffix.lower() == ".zip":
        with zipfile.ZipFile(caminho) as z:
            nomes = [n for n in z.namelist()
                     if n.lower().endswith((".csv", ".json")) and not n.startswith("__MACOSX")]
            if not nomes:
                sys.exit(f"ERRO: {caminho.name} não tem nenhum .csv ou .json dentro.")
            for nome in nomes:
                with z.open(nome) as bruto:
                    yield f"{caminho.name} > {nome}", io.TextIOWrapper(bruto, encoding="utf-8-sig", newline="")
    else:
        with open(caminho, encoding="utf-8-sig", newline="") as f:
            yield caminho.name, f


def ler_viagens(nome, texto, bloco=4 * 1024 * 1024):
    """Gera uma viagem por vez da lista "viagens" do JSON, sem carregar o arquivo inteiro."""
    decodificador = json.JSONDecoder()
    buf = texto.read(bloco)
    inicio = re.search(r'"viagens"\s*:\s*\[', buf)
    if not inicio:
        sys.exit(f'ERRO em {nome}: não encontrei a lista "viagens" no início do JSON.')
    pos = inicio.end()
    while True:
        while pos < len(buf) and buf[pos] in " \t\r\n,":
            pos += 1
        if pos < len(buf) and buf[pos] == "]":
            return
        try:
            if pos >= len(buf):
                raise ValueError
            viagem, pos = decodificador.raw_decode(buf, pos)
        except ValueError:                       # viagem cortada no fim do bloco: lê mais
            mais = texto.read(bloco)
            if not mais:
                sys.exit(f"ERRO em {nome}: o JSON está incompleto ou corrompido. "
                         "Baixe o arquivo de novo ou peça outro ao órgão.")
            buf, pos = buf[pos:] + mais, 0
            continue
        yield viagem


def ler_json(nome, texto):
    """Gera tabelas de até ~PARTE linhas: uma linha por detecção, colunas iguais às do CSV."""
    def tabela(linhas):
        return pd.DataFrame(linhas, columns=COLUNAS, dtype=object)

    def txt(v):
        if v is None:
            return ""
        return str(v).lower() if isinstance(v, bool) else str(v)

    linhas = []
    for n, viagem in enumerate(ler_viagens(nome, texto), 1):
        try:
            fixo = [txt(viagem[c]) for c in COLUNAS_VIAGEM]
            for d in viagem["deteccoes"]:
                linhas.append((*fixo, txt(d["data_hora_gps"]), d["latitude"], d["longitude"],
                               txt(d["id_ponto"]), txt(d["entrada_ponto"])))
        except KeyError as e:
            sys.exit(f"ERRO em {nome}: a viagem nº {n} não tem o campo {e}.")
        if len(linhas) >= PARTE:
            yield tabela(linhas)
            linhas = []
    if linhas:
        yield tabela(linhas)


def listar_entradas(alvo):
    p = Path(alvo)
    if not p.exists() and os.environ.get("REDE_GPS"):
        p = Path(os.environ["REDE_GPS"]) / alvo
    if not p.exists():
        sys.exit(f"ERRO: não encontrei {alvo}")
    if p.is_dir():
        arquivos = sorted(f for f in p.iterdir() if f.suffix.lower() in (".zip", ".csv", ".json"))
        if not arquivos:
            sys.exit(f"ERRO: nenhum .zip, .csv ou .json em {p}")
        return arquivos
    return [p]


# ------------------------------------------------------------------ principal
def main():
    carregar_env()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("entrada", nargs="?", default=str(RAIZ / "data"),
                    help="arquivo .zip/.csv/.json recebido ou pasta com vários (padrão: pasta data/)")
    ap.add_argument("--manter", action="store_true", help="não apaga o arquivo recebido da pasta data/")
    ap.add_argument("--substituir", action="store_true", help="refaz dias que já têm arquivo preparado")
    ap.add_argument("--forcar", action="store_true",
                    help=f"grava mesmo com mais de {LIMITE_PROBLEMAS:.0%}% de linhas com problema")
    args = ap.parse_args()

    saidas = {}          # dia -> (arquivo gzip aberto, writer, caminho final, caminho parcial)
    contagem = {}        # dia -> linhas
    origens = {}         # dia -> arquivos recebidos em que o dia aparece
    problemas = {"data_referencia inválida": 0, "latitude fora da RMBH ou vazia": 0,
                 "longitude fora da RMBH ou vazia": 0, "entrada_ponto diferente de true/false": 0}
    total = 0

    try:
        recebidos = listar_entradas(args.entrada)
        for caminho in recebidos:
            for nome, texto in abrir_entradas(caminho):
                print(f"Lendo {nome} ...", flush=True)
                eh_json = nome.lower().endswith(".json")
                if eh_json:
                    leitor = ler_json(nome, texto)
                else:
                    leitor = pd.read_csv(texto, sep=";", dtype=str, keep_default_na=False,
                                         chunksize=PARTE, quoting=csv.QUOTE_MINIMAL)
                coordenada = coordenada_json if eh_json else corrigir_coordenada
                for i, df in enumerate(leitor):
                    if i == 0 and list(df.columns) != COLUNAS:
                        falta = [c for c in COLUNAS if c not in df.columns]
                        sobra = [c for c in df.columns if c not in COLUNAS]
                        sys.exit(f"ERRO em {nome}: colunas diferentes do esperado.\n"
                                 f"  faltando: {falta or '-'}\n  a mais: {sobra or '-'}\n"
                                 f"  (se só a ordem mudou, peça ao órgão para manter a ordem original)")
                    total += len(df)

                    df["data_referencia"] = data_iso(df["data_referencia"])
                    df["data_escala"] = data_iso(df["data_escala"])
                    lat, df["latitude"] = coordenada(df["latitude"])
                    lon, df["longitude"] = coordenada(df["longitude"])

                    ruim_data = df["data_referencia"] == ""
                    ruim_lat = ~lat.between(*FAIXA_LAT)
                    ruim_lon = ~lon.between(*FAIXA_LON)
                    ruim_ent = ~df["entrada_ponto"].isin(["true", "false", ""])
                    for chave, m in zip(problemas, (ruim_data, ruim_lat, ruim_lon, ruim_ent)):
                        problemas[chave] += int(m.sum())
                    ruins = ruim_lat | ruim_lon
                    df.loc[ruins, ["latitude", "longitude"]] = ""   # não publica coordenada errada

                    for dia, parte in df[~ruim_data].groupby("data_referencia", sort=False):
                        if dia not in saidas:
                            pasta = RAIZ / "data"
                            pasta.mkdir(parents=True, exist_ok=True)
                            (pasta / ".gitkeep").touch()
                            final = pasta / f"{PREFIXO}-{dia}.csv.gz"
                            fds = fim_de_semana(dia)
                            existente = pasta / f"{PREFIXO}-{chave_grupo(fds)}.csv.gz" if fds else final
                            if existente.exists() and not args.substituir:
                                sys.exit(f"ERRO: {existente} já existe. Use --substituir para refazer esse dia.")
                            parcial = final.with_name(final.name + ".parcial")
                            gz = gzip.open(parcial, "wt", encoding="utf-8", newline="",
                                           compresslevel=1 if fds else 6)
                            gz.write(";".join(COLUNAS) + "\n")
                            saidas[dia] = (gz, final, parcial)
                            contagem[dia] = 0
                        parte.to_csv(saidas[dia][0], sep=";", index=False, header=False, lineterminator="\n")
                        contagem[dia] += len(parte)
                        origens.setdefault(dia, set()).add(nome)
                    print(f"   {total:,} linhas".replace(",", "."), flush=True)
    finally:
        for gz, _, _ in saidas.values():
            gz.close()

    # ---------- resumo ----------
    print("\n" + "=" * 60)
    print(f"Linhas lidas: {total:,}".replace(",", "."))
    for dia in sorted(contagem):
        print(f"  {dia}: {contagem[dia]:,} linhas".replace(",", "."))
    n_prob = max(problemas.values()) if problemas else 0
    print("\nProblemas encontrados:")
    for k, v in problemas.items():
        print(f"  {k}: {v:,}".replace(",", ".") + (f" ({v / total:.2%})" if total and v else ""))
    if any(problemas.values()):
        print("  -> coordenadas fora da região foram deixadas em branco; linhas sem data foram descartadas.")

    repetidos = {d: o for d, o in origens.items() if len(o) > 1}
    if repetidos:
        print("\nATENÇÃO: dias que vieram em mais de um arquivo (as linhas foram somadas; "
              "se os arquivos se repetem, há duplicação):")
        for d in sorted(repetidos):
            print(f"  {d}: {', '.join(sorted(repetidos[d]))}")

    if total == 0 or (total and n_prob / total > LIMITE_PROBLEMAS and not args.forcar):
        for _, _, parcial in saidas.values():
            Path(parcial).unlink(missing_ok=True)
        sys.exit(f"\nPAROU: mais de {LIMITE_PROBLEMAS:.0%} das linhas com problema (ou arquivo vazio). "
                 "Nada foi gravado. Verifique o arquivo com o órgão "
                 "(ou rode de novo com --forcar se tiver certeza).")

    # ---------- sexta, sábado e domingo em um arquivo só ----------
    prontos, incompletos = {}, []       # arquivo final -> parciais que o formam
    for dia in sorted(saidas):
        _, final, parcial = saidas[dia]
        fds = fim_de_semana(dia)
        if fds and all(d in saidas for d in fds):
            final = final.with_name(f"{PREFIXO}-{chave_grupo(fds)}.csv.gz")
        elif fds:
            incompletos.append(dia)
        prontos.setdefault(final, []).append(parcial)
    repetidos = [f.name for f in prontos if f.exists()]
    if repetidos and not args.substituir:
        for _, _, parcial in saidas.values():
            Path(parcial).unlink(missing_ok=True)
        sys.exit(f"ERRO: já existe em data/: {', '.join(repetidos)}. Use --substituir para refazer.")
    for final, parciais in prontos.items():
        if len(parciais) == 1:
            os.replace(parciais[0], final)
            continue
        print(f"\nJuntando sexta, sábado e domingo em {final.name} ...", flush=True)
        junto = final.with_name(final.name + ".parcial")
        with gzip.open(junto, "wb", compresslevel=6) as saida:
            for i, parcial in enumerate(parciais):
                with gzip.open(parcial, "rb") as entrada:
                    cabecalho = entrada.readline()
                    if i == 0:
                        saida.write(cabecalho)
                    shutil.copyfileobj(entrada, saida, 1024 * 1024)
        os.replace(junto, final)
        for parcial in parciais:
            parcial.unlink()
    if incompletos:
        print(f"\nATENÇÃO: fim de semana incompleto, estes dias ficaram separados: {', '.join(incompletos)}."
              "\n  Para sair em um arquivo só, coloque sexta, sábado e domingo juntos na pasta data/.")
    print("\nArquivos prontos:")
    for final in prontos:
        print(f"  {final.relative_to(RAIZ)}  ({final.stat().st_size / 1e6:.1f} MB)")
    if not args.manter:
        for caminho in recebidos:
            if caminho.resolve().parent == (RAIZ / "data").resolve():
                try:
                    caminho.unlink()
                    print(f"\nApagado o arquivo recebido: data/{caminho.name}")
                except OSError as e:
                    print(f"\nAVISO: não consegui apagar data/{caminho.name} ({e}). Apague manualmente.")
    print("\nPróximo passo: python scripts/publicar_gps.py   (simulação) e depois com --executar")


if __name__ == "__main__":
    main()
