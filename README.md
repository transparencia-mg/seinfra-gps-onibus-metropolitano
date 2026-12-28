Posições de GPS dos ônibus do transporte coletivo metropolitano da Região Metropolitana de Belo Horizonte (RMBH).

Cada registro é uma posição enviada por um veículo durante uma viagem, com a linha, o consórcio, o sentido, o horário, a latitude e a longitude (WGS 84) e o ponto de parada, quando houver.

## Como os arquivos estão organizados

- **Segunda a quinta:** um arquivo por dia, chamado `gps-onibus-metropolitano-AAAA-MM-DD.csv.gz`.
- **Sexta, sábado e domingo:** um arquivo só, com a data da sexta e a do domingo no nome: `gps-onibus-metropolitano-AAAA-MM-DD-a-AAAA-MM-DD.csv.gz`. A coluna `data_referencia` indica o dia de cada registro.
- Pode haver sextas, sábados ou domingos em arquivos separados, quando os três dias não foram recebidos juntos.
- Os arquivos são **CSV compactados (.gz)**, com separador `;` e codificação UTF-8. Para abrir, basta descompactar (7-Zip, WinRAR ou o próprio Windows 11). Python, R, QGIS e DuckDB leem o `.gz` diretamente, sem descompactar.
- Cada dia tem de 2 a 6 milhões de linhas, aproximadamente. **O Excel abre no máximo 1.048.576 linhas**, então ele não consegue abrir um arquivo inteiro. Use Python, R, Power BI, QGIS ou DuckDB.
- O recurso **lista-de-arquivos.txt** traz o link de todos os arquivos, um por linha.

## Como baixar vários dias de uma vez

Baixe o recurso `lista-de-arquivos.txt`, apague as linhas dos dias que não quiser e use um dos comandos abaixo, na mesma pasta.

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
