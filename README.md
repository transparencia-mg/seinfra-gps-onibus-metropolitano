Posições de GPS dos ônibus do transporte coletivo metropolitano da Região Metropolitana de Belo Horizonte (RMBH).

Cada registro é uma posição enviada por um veículo durante uma viagem, com a linha, o consórcio, o sentido, o horário, a latitude e a longitude (WGS 84) e o ponto de parada, quando houver. Os dados vêm do Sistema de Gestão do Transporte Metropolitano (SGTM) e são consolidados pela Diretoria de Gestão Estratégica de Informações de Transporte Metropolitano e Intermunicipal (DIT/SEINFRA). Entram só as linhas metropolitanas sob gestão da SEINFRA.

## Quais dias são publicados

Todo mês são publicados **sexta, sábado e domingo** de uma semana sem feriado, os mesmos dias do conjunto [Bilhetagem Bruta – Ônibus Metropolitano](https://dados.mg.gov.br/dataset/bilhetagem-bruta-onibus-metropolitano):

- a semana da **3ª sexta-feira do mês**;
- se essa semana (de segunda a domingo) tiver feriado ou não tiver dados completos em alguma das duas bases, a **semana anterior**;
- se a anterior também não servir, a semana válida **mais próxima** da 3ª, dentro do mês.

São considerados os feriados de Belo Horizonte, incluindo Carnaval e Corpus Christi.

## Como os arquivos estão organizados

- **Um arquivo por mês**, com sexta, sábado e domingo juntos e a data da sexta e a do domingo no nome: `gps-onibus-metropolitano-AAAA-MM-DD-a-AAAA-MM-DD.csv.gz`. A coluna `data_referencia` indica o dia de cada registro.
- Pode haver dias em arquivos separados (`gps-onibus-metropolitano-AAAA-MM-DD.csv.gz`), quando os três dias não foram publicados juntos.
- Os arquivos são **CSV compactados (.gz)**, com separador `;` e codificação UTF-8. Para abrir, basta descompactar (7-Zip, WinRAR ou o próprio Windows 11). Python, R, QGIS e DuckDB leem o `.gz` diretamente, sem descompactar.
- Cada arquivo tem de 7 a 12 milhões de linhas (um dia útil tem cerca de 6 milhões). **O Excel abre no máximo 1.048.576 linhas**, então ele não consegue abrir um arquivo inteiro. Use Python, R, Power BI, QGIS ou DuckDB.
- O recurso **lista-de-arquivos.txt** traz o link de todos os arquivos, um por linha.

## Dicionário de dados

- `data_referencia` (date, AAAA-MM-DD): dia de operação a que o registro se refere.
- `cod_linha` (string): código da linha metropolitana.
- `nome_atendimento` (string): nome da linha/atendimento.
- `consorcio` (string): consórcio operador da linha.
- `posicao` (string): posição (tabela/escala) do veículo na programação. Pode conter letras, ex.: C31.
- `sentido` (integer): sentido da viagem. 0 = ida; 1 = volta.
- `prefixo_veiculo` (string): número de identificação do ônibus.
- `data_escala` (date, AAAA-MM-DD): data da escala de trabalho.
- `inicio_viagem_realizado` (datetime, AAAA-MM-DDThh:mm:ss): data e hora de início da viagem realizada.
- `fim_viagem_realizado` (datetime, AAAA-MM-DDThh:mm:ss): data e hora de fim da viagem realizada. Vazio quando não registrado.
- `data_hora_gps` (datetime, AAAA-MM-DDThh:mm:ss): momento em que a posição foi registrada.
- `latitude` (number): latitude em graus decimais, WGS 84 (EPSG:4326).
- `longitude` (number): longitude em graus decimais, WGS 84 (EPSG:4326).
- `id_ponto` (integer): ponto de parada mais próximo. Vazio quando o veículo não está em um ponto.
- `entrada_ponto` (boolean): true quando o registro marca a chegada do veículo ao ponto.

## Como baixar vários arquivos de uma vez

Baixe o recurso `lista-de-arquivos.txt`, apague as linhas dos arquivos que não quiser e use um dos comandos abaixo, na mesma pasta.

**Windows (PowerShell):**

```powershell
Get-Content lista-de-arquivos.txt | ForEach-Object { Invoke-WebRequest $_ -OutFile (Split-Path $_ -Leaf) }
```

**Linux ou macOS:**

```bash
wget -i lista-de-arquivos.txt
```

**Python (sem baixar, consultando direto do portal com DuckDB):**

```python
import duckdb
urls = open("lista-de-arquivos.txt").read().split()
duckdb.sql(f"""
    SELECT cod_linha, data_referencia, count(*) AS registros
    FROM read_csv({urls}, delim=';', header=true)
    GROUP BY ALL ORDER BY ALL
""").show()
```

**R:**

```r
urls <- readLines("lista-de-arquivos.txt")
for (u in urls) download.file(u, basename(u), mode = "wb")
```

## Observações

- As coordenadas estão em graus decimais, sistema WGS 84 (EPSG:4326), com **ponto** como separador decimal.
- Coordenadas fora da RMBH, provavelmente erros de registro do equipamento, foram deixadas em branco.
- As alterações e reprocessamentos de cada publicação ficam registrados no histórico do repositório transparencia-mg/seinfra-gps-onibus-metropolitano.
