#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Publica no dados.mg os arquivos de GPS dos ônibus metropolitanos.

Organização no portal: UM ÚNICO CONJUNTO (gps-onibus-metropolitano), com um recurso
por dia (segunda a quinta), um por fim de semana (sexta a domingo) e um recurso lista-de-arquivos.txt com o link de todos os dias.
Os arquivos vão DIRETO do seu computador para o portal (dpckan); não passam pelo GitHub.

  1. Conferência prévia: confere tamanho (limite do portal), colunas e o que já existe
     no portal. Se algo estiver errado, PARA antes de publicar qualquer coisa.
  2. Para cada dia da pasta data/:
       - se o dia já existe no portal e o arquivo mudou: substitui (mesmo ID, links não mudam)
       - se o dia já existe e o arquivo é igual: pula
       - se não existe: cria o recurso e grava o ID no datapackage.json
     Se o conjunto ainda não existe no portal, ele é criado.
  3. Atualiza a lista-de-arquivos.txt no portal.

Uso (raiz do repositório, venv ativado):
  python scripts/publicar_gps.py                              # simulação: só confere
  python scripts/publicar_gps.py --executar                   # todos os dias de data/
  python scripts/publicar_gps.py --so 2026-09-19 --executar   # um dia só
  python scripts/publicar_gps.py --mes 2026-09 --executar     # um mês
  python scripts/publicar_gps.py --forcar --executar          # reenvia mesmo sem mudança
  python scripts/publicar_gps.py --remover-repetidos          # simulação: dias avulsos que já estão
                                                              # em um arquivo de sexta a domingo
  python scripts/publicar_gps.py --remover-repetidos --executar   # EXCLUI esses dias do portal
  python scripts/publicar_gps.py --so-lista            # só IDs e lista de arquivos (publicação interrompida)
  python scripts/publicar_gps.py --atualizar-descricao --executar   # descrição do conjunto = README.md
  python scripts/publicar_gps.py --ordenar             # recursos do mais recente para o mais antigo
"""
import argparse
import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

from gps_comum import chave_grupo, dias_da_chave, fim_de_semana

# ------------------------------------------------------------------ configuração
CONJUNTO = "gps-onibus-metropolitano"
LIMITE_MB = 300             # tamanho máximo de upload aceito hoje pelo dados.mg
DESCRICAO = ("Posições de GPS dos ônibus do transporte coletivo metropolitano da RMBH. "
             "Segunda a quinta, um arquivo por dia; sexta a domingo, um arquivo só.")
DIAS_SEMANA = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira",
               "sexta-feira", "sábado", "domingo"]
RAIZ = Path(__file__).resolve().parent.parent
DATAPACKAGE = RAIZ / "datapackage.json"
PASTA_DADOS = RAIZ / "data"
LISTA = PASTA_DADOS / "lista-de-arquivos.txt"
PADRAO = re.compile(rf"{CONJUNTO}-(\d{{4}}-\d{{2}}-\d{{2}}(?:-a-\d{{4}}-\d{{2}}-\d{{2}})?)\.csv\.gz$")


def carregar_env(arquivo=RAIZ / ".env"):
    if Path(arquivo).exists():
        for linha in Path(arquivo).read_text(encoding="utf-8-sig").splitlines():
            linha = linha.strip()
            if linha and not linha.startswith("#") and "=" in linha:
                k, v = linha.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


carregar_env()
HOST = (os.environ.get("CKAN_HOST") or "https://dados.mg.gov.br").rstrip("/")
KEY = os.environ.get("CKAN_KEY")
ORGANIZACAO = os.environ.get("OWNER_ORG", "")


# ------------------------------------------------------------------ utilidades
def api_get(acao):
    """Devolve o 'result' da API do CKAN, ou None se não existir (404)."""
    req = urllib.request.Request(f"{HOST}/api/3/action/{acao}")
    if KEY:
        req.add_header("Authorization", KEY)
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            return json.load(resp)["result"]
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def api_post(acao, dados):
    req = urllib.request.Request(f"{HOST}/api/3/action/{acao}", data=json.dumps(dados).encode("utf-8"),
                                 headers={"Authorization": KEY, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        return json.load(resp).get("result")


def sha256(caminho):
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(1024 * 1024), b""):
            h.update(bloco)
    return "sha256:" + h.hexdigest()


def cabecalho_gz(caminho):
    with gzip.open(caminho, "rt", encoding="utf-8-sig") as f:
        return f.readline().rstrip("\r\n").split(";")


def nome_arquivo(url):
    return (url or "").split("?")[0].rstrip("/").rsplit("/", 1)[-1]


def ler_dp():
    return json.loads(DATAPACKAGE.read_text(encoding="utf-8"))


def gravar_dp(dp):
    dp["resources"].sort(key=lambda r: r["name"])
    DATAPACKAGE.write_text(json.dumps(dp, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def criar_datapackage_se_preciso():
    PASTA_DADOS.mkdir(exist_ok=True)
    if DATAPACKAGE.exists():
        return
    gravar_dp({
        "profile": "data-package",
        "name": CONJUNTO,
        "title": "GPS dos ônibus metropolitanos da RMBH",
        "description": DESCRICAO,
        "owner_org": ORGANIZACAO,
        "keywords": ["transporte", "ônibus", "GPS", "mobilidade", "RMBH"],
        "private": "false",
        "state": "active",
        "version": "0.1.0",
        "licenses": [{"name": "CC-BY-4.0", "title": "Creative Commons Attribution 4.0",
                      "path": "https://creativecommons.org/licenses/by/4.0/"}],
        "resources": [],
    })
    print("Criado datapackage.json")


def recurso_do_dia(dia, arquivo):
    dias = [date.fromisoformat(d) for d in dias_da_chave(dia)]
    if len(dias) == 1:
        d = dias[0]
        titulo = f"GPS - {d:%d/%m/%Y} ({DIAS_SEMANA[d.weekday()]})"
        quando = f"em {d:%d/%m/%Y}"
    else:
        titulo = f"GPS - {dias[0]:%d/%m/%Y} a {dias[-1]:%d/%m/%Y} (sexta a domingo)"
        quando = f"de {dias[0]:%d/%m/%Y} a {dias[-1]:%d/%m/%Y} (sexta, sábado e domingo)"
    return {
        "name": f"gps-{dia}",
        "path": f"data/{arquivo.name}",
        "title": titulo,
        "description": f"Posições de GPS dos ônibus metropolitanos {quando}. CSV compactado (.gz), separador ';', UTF-8.",
        "profile": "tabular-data-resource",
        "format": "csv",
        "compression": "gz",
        "mediatype": "text/csv",
        "encoding": "utf-8",
        "schema": "schema.json",
        "dialect": "dialect.json",
    }


def recurso_lista():
    return {
        "name": "lista-de-arquivos",
        "path": f"data/{LISTA.name}",
        "title": "Lista de arquivos (para baixar vários dias de uma vez)",
        "description": "Link de todos os arquivos, um por linha. Veja na descrição do conjunto como usar.",
        "profile": "data-resource",
        "format": "txt",
        "mediatype": "text/plain",
        "encoding": "utf-8",
    }


def dpckan(*args):
    """Roda o dpckan com o datapackage.json da raiz. Devolve True se deu certo."""
    env = dict(os.environ, CKAN_HOST=HOST, CKAN_KEY=KEY or "")
    cmd = ["dpckan", "--datapackage", "datapackage.json", "--exit-code", *args]
    ok = subprocess.run(cmd, cwd=RAIZ, env=env).returncode == 0
    # o dpckan apaga a pasta temp/ com 'rm -rf', que não existe no Windows: apaga aqui
    shutil.rmtree(RAIZ / "temp", ignore_errors=True)
    return ok


def recursos_no_portal():
    pacote = api_get(f"package_show?id={CONJUNTO}")
    if pacote is None or pacote.get("state") == "deleted":
        return None
    return {nome_arquivo(r.get("url")): r for r in pacote["resources"]}


def repetidos_no_portal(portal):
    """Dias avulsos do portal que já estão em um arquivo de sexta a domingo publicado com sucesso."""
    com_hash = {Path(r["path"]).name for r in ler_dp()["resources"] if r.get("hash")}
    achados = {}
    for arq, r in portal.items():
        m = PADRAO.fullmatch(arq)
        if not m or "-a-" in m.group(1) or not fim_de_semana(m.group(1)):
            continue
        grupo = f"{CONJUNTO}-{chave_grupo(fim_de_semana(m.group(1)))}.csv.gz"
        if grupo in portal and grupo in com_hash:
            achados[m.group(1)] = (r, grupo)
    return dict(sorted(achados.items()))


def atualizar_lista(portal):
    """Atualiza a lista-de-arquivos.txt (e, junto, o datapackage.json) no portal."""
    fora = {r["url"] for r, _ in repetidos_no_portal(portal).values()}
    urls = sorted(r["url"] for n, r in portal.items() if PADRAO.fullmatch(n) and r["url"] not in fora)
    LISTA.write_text("\n".join(urls) + "\n", encoding="utf-8")
    dp = ler_dp()
    dp["description"] = DESCRICAO
    dp["resources"] = [r for r in dp["resources"] if r["name"] != "lista-de-arquivos"]
    rec = recurso_lista()
    remoto = portal.get(LISTA.name)
    if remoto:
        rec["id"] = remoto["id"]
    dp["resources"].append(rec)
    gravar_dp(dp)
    print(f"\nAtualizando {LISTA.name} ({len(urls)} arquivos) ...")
    ok = dpckan("resource", "lista-de-arquivos", "update", remoto["id"]) if remoto \
        else dpckan("resource", "lista-de-arquivos", "create")
    if ok and not remoto:
        novo = (recursos_no_portal() or {}).get(LISTA.name)
        if novo:
            dp = ler_dp()
            next(r for r in dp["resources"] if r["name"] == "lista-de-arquivos")["id"] = novo["id"]
            gravar_dp(dp)
    return ok


def conferir_dpckan():
    if not KEY:
        sys.exit("ERRO: CKAN_KEY não encontrada no .env.")
    try:
        abriu = subprocess.run(["dpckan", "--help"], capture_output=True).returncode == 0
    except OSError:
        abriu = False
    if not abriu:
        sys.exit("ERRO: o dpckan não abriu. Nada foi publicado.\n"
                 "Ative o venv, rode: pip install -r requirements.txt   e tente de novo.")


def remover_repetidos(executar):
    try:
        portal = recursos_no_portal() or {}
    except Exception as e:
        sys.exit(f"ERRO ao consultar o portal: {e}")
    achados = repetidos_no_portal(portal)
    if not achados:
        print("Nenhum dia repetido no portal.")
        return
    print("Dias avulsos que já estão em um arquivo de sexta a domingo:")
    for dia, (r, grupo) in achados.items():
        print(f"  {dia}: {r['url']}\n      já está em {grupo}")
    if not executar:
        print("SIMULAÇÃO - nada foi excluído. Para excluir do portal, rode de novo com --executar.")
        return
    conferir_dpckan()
    for dia, (r, _) in achados.items():
        try:
            api_post("resource_delete", {"id": r["id"]})
        except Exception as e:
            sys.exit(f"ERRO ao excluir {dia}: {e}. Rode de novo para continuar.")
        dp = ler_dp()
        dp["resources"] = [x for x in dp["resources"] if x["name"] != f"gps-{dia}"]
        gravar_dp(dp)
        print(f"  {dia}: excluído")
    if not atualizar_lista(recursos_no_portal() or {}):
        sys.exit("ERRO ao atualizar a lista de arquivos. Os dias repetidos já foram excluídos.")
    print("\nConcluído. Próximo passo: python scripts/atualizar_github.py")


def ordenar_recursos():
    """Ordem dos recursos no portal: lista de arquivos, depois os dados do MAIS RECENTE para o mais antigo,
    e o datapackage.json por último. Não mexe nos arquivos."""
    try:
        pacote = api_get(f"package_show?id={CONJUNTO}")
        if not pacote:
            return False
        recursos = pacote["resources"]
        lista = [r for r in recursos if nome_arquivo(r.get("url")) == LISTA.name]
        dados = [r for r in recursos if PADRAO.fullmatch(nome_arquivo(r.get("url")))]
        dados.sort(key=lambda r: PADRAO.fullmatch(nome_arquivo(r.get("url"))).group(1), reverse=True)
        resto = [r for r in recursos if r not in lista and r not in dados]
        ordem = [r["id"] for r in lista + dados + resto]
        if ordem == [r["id"] for r in recursos]:
            print("Ordem dos recursos: já do mais recente para o mais antigo.")
            return True
        api_post("package_resource_reorder", {"id": CONJUNTO, "order": ordem})
        print("Ordem dos recursos atualizada: lista de arquivos, dados do mais recente para o mais antigo, "
              "datapackage.json.")
        return True
    except Exception as e:
        print(f"AVISO: não consegui reordenar os recursos ({e}). Rode depois: "
              f"python scripts/publicar_{'gps'}.py --ordenar")
        return False


def concluir_lista():
    """Termina uma publicação interrompida depois do envio: IDs do portal no datapackage.json + lista de arquivos."""
    conferir_dpckan()
    try:
        portal = recursos_no_portal() or {}
    except Exception as e:
        sys.exit(f"ERRO ao consultar o portal: {e}. Espere alguns minutos e tente de novo.")
    dp = ler_dp()
    for r in dp["resources"]:
        remoto = portal.get(Path(r["path"]).name)
        if remoto:
            r["id"] = remoto["id"]
    gravar_dp(dp)
    no_portal = sorted(n for n in portal if PADRAO.fullmatch(n))
    print(f"Arquivos no portal ({len(no_portal)}):")
    for n in no_portal:
        print(f"  {n}")
    if not atualizar_lista(portal):
        sys.exit("ERRO ao atualizar a lista de arquivos. Tente de novo em alguns minutos.")
    ordenar_recursos()
    print("\nConcluído. Próximo passo: commit do datapackage.json no GitHub Desktop")


def atualizar_descricao(executar):
    """Descrição do conjunto = README.md (o mesmo texto que o dpckan usa ao criar o conjunto) e resources_ids =
    recursos que estão de fato no portal. Não mexe em arquivos, visibilidade nem licença."""
    readme = RAIZ / "README.md"
    if not readme.exists():
        sys.exit("ERRO: README.md não encontrado na raiz do repositório.")
    try:
        pacote = api_get(f"package_show?id={CONJUNTO}")
    except Exception as e:
        sys.exit(f"ERRO ao consultar o portal: {e}")
    if pacote is None:
        sys.exit(f"ERRO: o conjunto {CONJUNTO} não existe no portal.")
    notas = "\n" + readme.read_text(encoding="utf-8")
    # resources_ids usa os NOMES do datapackage.json (ex.: gps-2026-11-27-a-2026-11-29), como o dpckan grava;
    # o "name" que o portal mostra é o título do recurso, por isso o casamento é pelo nome do arquivo na URL
    por_arquivo = {nome_arquivo(r.get("url")): r["id"] for r in pacote["resources"]}
    ids = {}
    for r in ler_dp()["resources"]:
        rid = por_arquivo.get(Path(r["path"]).name)
        if rid:
            ids[r["name"]] = rid
    dp_json = next((r["id"] for r in pacote["resources"] if r.get("name") == "datapackage.json"), None)
    if dp_json:
        ids["datapackage.json"] = dp_json
    extras = [e for e in pacote.get("extras", []) if e.get("key") != "resources_ids"]
    extras.append({"key": "resources_ids", "value": json.dumps(ids, ensure_ascii=False)})
    mudou_txt = (pacote.get("notes") or "").strip() != notas.strip()
    print(f"Conjunto: {CONJUNTO}")
    print(f"  descrição: {'será atualizada a partir do README.md' if mudou_txt else 'já igual ao README.md'}")
    print(f"  resources_ids: {len(ids)} recurso(s) no portal -> {', '.join(sorted(ids))}")
    if not executar:
        print("SIMULAÇÃO - nada foi feito. Rode de novo com --executar.")
        return
    conferir_dpckan()
    try:
        api_post("package_patch", {"id": CONJUNTO, "notes": notas, "extras": extras})
    except Exception as e:
        sys.exit(f"ERRO ao atualizar: {e}")
    print("Concluído: descrição e lista de recursos atualizadas no portal.")


# ------------------------------------------------------------------ principal
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--executar", action="store_true", help="publica de fato (sem isso só confere)")
    ap.add_argument("--so", metavar="AAAA-MM-DD", help="só este dia")
    ap.add_argument("--mes", metavar="AAAA-MM", help="só este mês")
    ap.add_argument("--forcar", action="store_true", help="reenvia mesmo os dias sem alteração")
    ap.add_argument("--remover-repetidos", action="store_true",
                    help="exclui do portal os dias avulsos que já estão em um arquivo de sexta a domingo")
    ap.add_argument("--pausa", type=int, default=3, help="segundos entre envios")
    ap.add_argument("--so-lista", action="store_true",
                    help="não envia arquivos: só grava os IDs do portal no datapackage.json e atualiza a "
                         "lista-de-arquivos.txt (use se a publicação parou depois do envio, ex.: erro 500)")
    ap.add_argument("--ordenar", action="store_true",
                    help="não envia arquivos: só ordena os recursos no portal (lista, dados do mais recente para o "
                         "mais antigo, datapackage.json)")
    ap.add_argument("--atualizar-descricao", action="store_true",
                    help="não envia arquivos: atualiza no portal a descrição do conjunto a partir do README.md "
                         "e o campo resources_ids (lista de recursos)")
    args = ap.parse_args()

    if not ORGANIZACAO:
        sys.exit("ERRO: OWNER_ORG não definido (linha OWNER_ORG= no .env).")
    criar_datapackage_se_preciso()
    if args.so_lista:
        concluir_lista()
        return
    if args.atualizar_descricao:
        atualizar_descricao(args.executar)
        return
    if args.ordenar:
        conferir_dpckan()
        ordenar_recursos()
        return
    if args.remover_repetidos:
        remover_repetidos(args.executar)
        return
    schema = json.loads((RAIZ / "schema.json").read_text(encoding="utf-8"))
    colunas = [f["name"] for f in schema["fields"]]

    arquivos = {}
    for f in sorted(PASTA_DADOS.glob("*.csv.gz")):
        m = PADRAO.fullmatch(f.name)
        if m:
            arquivos[m.group(1)] = f
    if args.so:
        arquivos = {d: f for d, f in arquivos.items() if args.so in dias_da_chave(d)}
    elif args.mes:
        arquivos = {d: f for d, f in arquivos.items() 
                    if any(x.startswith(args.mes) for x in dias_da_chave(d))}
    if not arquivos:
        sys.exit("ERRO: nenhum arquivo para publicar em data/ (rode antes scripts/preparar_gps.py).")

    # ---------- 1. conferência prévia ----------
    print(f"Portal: {HOST}   Conjunto: {CONJUNTO}")
    try:
        portal = recursos_no_portal()
    except Exception as e:
        sys.exit(f"ERRO ao consultar o portal: {e}")
    if portal is None:
        print("O conjunto AINDA NÃO EXISTE no portal: será criado.")
        portal = {}

    no_dp = {r["name"]: r for r in ler_dp()["resources"]}
    problemas, plano = [], []
    for dia, arq in arquivos.items():
        fds = fim_de_semana(dia) if "-a-" not in dia else None
        if fds:
            grupo = f"{CONJUNTO}-{chave_grupo(fds)}.csv.gz"
            if grupo in portal or (PASTA_DADOS / grupo).exists():
                print(f"  {dia}: ignorado, já está em {grupo} "
                      "(para corrigir, prepare sexta, sábado e domingo juntos)")
                continue
        mb = arq.stat().st_size / 1e6
        if mb > LIMITE_MB:
            problemas.append(f"{dia}: {mb:.0f} MB, acima do limite de {LIMITE_MB} MB do portal")
            continue
        if cabecalho_gz(arq) != colunas:
            problemas.append(f"{dia}: colunas diferentes do schema.json (prepare de novo com preparar_gps.py)")
            continue
        rec = no_dp.get(f"gps-{dia}")
        remoto = portal.get(arq.name)
        if remoto:
            if rec and rec.get("hash") == sha256(arq) and not args.forcar:
                print(f"  {dia}: sem alteração, pulado")
                continue
            plano.append((dia, arq, remoto["id"], "update"))
            print(f"  {dia}: {arq.name} ({mb:.1f} MB) -> substituir (ID {remoto['id']})")
        else:
            plano.append((dia, arq, None, "create"))
            print(f"  {dia}: {arq.name} ({mb:.1f} MB) -> CRIAR")

    if problemas:
        print("\nPROBLEMAS - nada foi publicado. Corrija e rode de novo:")
        for p in problemas:
            print(f"  - {p}")
        sys.exit(1)
    total_mb = sum(a.stat().st_size for _, a, _, _ in plano) / 1e6
    print(f"\nConferência OK: {sum(p[3] == 'create' for p in plano)} para criar, "
          f"{sum(p[3] == 'update' for p in plano)} para substituir ({total_mb:,.0f} MB a enviar).")
    if not plano:
        print("Nada a publicar.")
        return
    if not args.executar:
        print("SIMULAÇÃO - nada foi feito. Rode de novo com --executar.")
        return
    conferir_dpckan()

    # ---------- 2. publicação ----------
    falhas = []
    if not portal:
        # conjunto novo: cria já com o primeiro dia (o dpckan exige ao menos um recurso)
        dia, arq, _, _ = plano.pop(0)
        dp = ler_dp()
        dp["owner_org"] = ORGANIZACAO
        dp["resources"] = [{**recurso_do_dia(dia, arq), "hash": sha256(arq)}]  # os demais voltam abaixo
        gravar_dp(dp)
        print(f"\nCriando o conjunto {CONJUNTO} com {dia} ...")
        if not dpckan("dataset", "create"):
            sys.exit("ERRO ao criar o conjunto. Nada mais foi publicado.")
        time.sleep(args.pausa)

    for i, (dia, arq, rid, acao) in enumerate(plano, 1):
        nome = f"gps-{dia}"
        print(f"\n[{i}/{len(plano)}] {nome} ({acao})", flush=True)
        anterior, ok = ler_dp(), False
        try:
            dp = ler_dp()
            dp["resources"] = [r for r in dp["resources"] if r["name"] != nome]
            rec = {**recurso_do_dia(dia, arq), "hash": sha256(arq)}
            if rid:
                rec["id"] = rid
            dp["resources"].append(rec)
            gravar_dp(dp)
            ok = dpckan("resource", nome, "update", rid) if acao == "update" \
                else dpckan("resource", nome, "create")
            if not ok:
                print("   ERRO no dpckan")
                falhas.append(dia)
                continue
            print("   OK")
            time.sleep(args.pausa)
        except Exception as e:
            print(f"   ERRO inesperado: {e} - os próximos dias continuam.")
            falhas.append(dia)
        finally:
            if not ok:      # não registra como publicado: a próxima execução tenta de novo
                gravar_dp(anterior)

    # grava os IDs dos recursos como estão no portal
    portal = recursos_no_portal() or {}
    dp = ler_dp()
    for r in dp["resources"]:
        remoto = portal.get(Path(r["path"]).name)
        if remoto:
            r["id"] = remoto["id"]
    gravar_dp(dp)

    # ---------- 3. lista de arquivos ----------
    if not atualizar_lista(portal):
        print("   ERRO ao publicar a lista de arquivos.\n"
              "   Para tentar de novo: python scripts/publicar_gps.py --so AAAA-MM-DD --forcar --executar "
              "(com qualquer dia que esteja na pasta data/)")

    ordenar_recursos()
    print(f"\nConcluído. Falhas: {', '.join(falhas) or 'nenhuma'}")
    if falhas:
        print("Rode o mesmo comando de novo: os dias que já foram publicados serão pulados.")
        return
    sobras = repetidos_no_portal(portal)
    if sobras:
        print(f"ATENÇÃO: {', '.join(sobras)} estão repetidos no portal (avulsos e no arquivo de sexta a domingo).\n"
              "  Para ver e excluir os avulsos: python scripts/publicar_gps.py --remover-repetidos")
    print("Próximo passo: python scripts/atualizar_github.py")


if __name__ == "__main__":
    main()