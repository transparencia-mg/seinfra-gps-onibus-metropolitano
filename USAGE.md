# Como atualizar o GPS dos ônibus metropolitanos no dados.mg

Digite os comandos no **Git Bash**. Na primeira vez, faça antes a [configuração inicial](#configuração-inicial-só-na-primeira-vez).

## Atualização (a cada arquivo recebido)

**1. Abrir o projeto**

```bash
cd /c/seinfra-gps-onibus-metropolitano
. venv/Scripts/activate
git pull
```

**2. Copiar o arquivo recebido (`.zip`) para a pasta `data`**

Copie, não mova: o script apaga essa cópia no final.

**3. Preparar**

```bash
python scripts/preparar_gps.py
```

Confira no resumo se aparecem todos os dias esperados.

**4. Publicar no dados.mg**

```bash
python scripts/publicar_gps.py
python scripts/publicar_gps.py --executar
```

O primeiro comando só confere. O segundo publica e deve terminar com `Falhas: nenhuma`.

**5. Conferir no portal**

https://dados.mg.gov.br/dataset/gps-onibus-metropolitano

**6. Atualizar o GitHub**

```bash
python scripts/atualizar_github.py
```

Só os metadados vão para o GitHub. Os dados nunca vão.

**7. Apagar os arquivos `.csv.gz` da pasta `data`**

## Corrigir um dia já publicado

Copie o arquivo corrigido para a pasta `data` e siga os passos acima, trocando o comando do passo 3 por:

```bash
python scripts/preparar_gps.py --substituir
```

## Se der erro

| Situação | O que fazer |
|---|---|
| `Falhas:` mostra algum dia, ou a internet caiu | Repita `python scripts/publicar_gps.py --executar`. Os dias já publicados são pulados. |
| `já existe. Use --substituir` | O dia já foi preparado. Para refazer, use `--substituir`. |
| `o dpckan não abriu` | `pip install -r requirements.txt` |
| Erro de autorização (403) | Confira a chave no `.env` e se o seu usuário é Editor da SEINFRA no dados.mg. |

## Configuração inicial (só na primeira vez)

**1. Pedir os acessos à CGE**

- dados.mg: usuário **Editor** na organização da SEINFRA.
- GitHub: permissão de escrita neste repositório.

**2. Instalar**

- [Python 3.13](https://www.python.org/downloads) (marque **Add Python to PATH**)
- [Git](https://git-scm.com/downloads)

**3. Baixar o projeto** (troque o nome e o e-mail pelos seus)

```bash
git config --global user.name "Seu Nome"
git config --global user.email "seu.email@exemplo.mg.gov.br"
cd /c/
git clone https://github.com/transparencia-mg/seinfra-gps-onibus-metropolitano.git
cd seinfra-gps-onibus-metropolitano
python -m venv venv
. venv/Scripts/activate
pip install -r requirements.txt
cp .env.exemplo .env
notepad .env
```

**4. Colar a sua chave no `.env`**

No dados.mg, clique no seu nome > **API Tokens** > **Create API Token**. Copie a chave, cole na linha `CKAN_KEY=` do arquivo que abriu e salve. A chave é pessoal: não compartilhe.
