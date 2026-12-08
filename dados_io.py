"""Leitura e gravação dos dados: planilha Google (produção) ou CSV em dados/ (teste local)."""
from pathlib import Path

import pandas as pd

RAIZ = Path(__file__).resolve().parent
PASTA_LOCAL = RAIZ / "dados"
COLUNAS = ["codigo_af", "cod_status", "data_digitacao", "data_entrada", "hora_entrada", "valor_af",
           "banco_origem", "qtd_contratos", "cod_loja", "loja", "consultor", "coordenador", "regional"]
COLUNAS_META = ["atualizado_em", "qtd_linhas"]


def usa_planilha(segredos) -> bool:
    return bool(segredos.get("planilha_id")) and "gcp_service_account" in segredos


def _abrir(segredos):
    import gspread

    gc = gspread.service_account_from_dict(dict(segredos["gcp_service_account"]))
    return gc.open_by_key(segredos["planilha_id"])


def gravar(segredos, df: pd.DataFrame, atualizado_em: str) -> str:
    df = df[COLUNAS].fillna("").astype(str)
    meta = pd.DataFrame([[atualizado_em, str(len(df))]], columns=COLUNAS_META)
    if not usa_planilha(segredos):
        PASTA_LOCAL.mkdir(exist_ok=True)
        for nome, tabela in (("afs", df), ("meta", meta)):
            tmp = PASTA_LOCAL / f"{nome}.tmp"
            tabela.to_csv(tmp, index=False, encoding="utf-8-sig")
            tmp.replace(PASTA_LOCAL / f"{nome}.csv")
        return f"CSV em {PASTA_LOCAL}"

    import gspread

    sh = _abrir(segredos)
    abas = {}
    for nome, colunas in (("afs", COLUNAS), ("meta", COLUNAS_META)):
        try:
            abas[nome] = sh.worksheet(nome)
        except gspread.WorksheetNotFound:
            abas[nome] = sh.add_worksheet(title=nome, rows=2, cols=len(colunas))
    # dados e horário vão numa única chamada, para o painel nunca ler uma carga pela metade
    valores = [COLUNAS] + df.values.tolist()
    ws = abas["afs"]
    sobra = max(ws.row_count - len(valores), 0)
    valores += [[""] * len(COLUNAS)] * sobra  # apaga as linhas que sobraram da carga anterior
    if ws.row_count < len(valores) or ws.col_count < len(COLUNAS):
        ws.resize(rows=len(valores), cols=len(COLUNAS))
    sh.values_batch_update({
        "valueInputOption": "RAW",
        "data": [{"range": "'afs'!A1", "values": valores},
                 {"range": "'meta'!A1", "values": [COLUNAS_META] + meta.values.tolist()}],
    })
    return f"planilha Google: {sh.title}"


def ler(segredos) -> tuple[pd.DataFrame, str]:
    """Devolve (AFs, atualizado_em). Tudo como texto."""
    if not usa_planilha(segredos):
        if not (PASTA_LOCAL / "afs.csv").exists():
            return pd.DataFrame(columns=COLUNAS), ""
        opc = dict(dtype=str, keep_default_na=False, encoding="utf-8-sig")
        meta = pd.read_csv(PASTA_LOCAL / "meta.csv", **opc)
        return pd.read_csv(PASTA_LOCAL / "afs.csv", **opc), meta.atualizado_em.iloc[0]

    resposta = _abrir(segredos).values_batch_get(["'afs'", "'meta'"])["valueRanges"]
    afs, meta = (r.get("values", []) for r in resposta)
    linhas = [(l + [""] * len(COLUNAS))[: len(COLUNAS)] for l in afs[1:]]
    df = pd.DataFrame(linhas, columns=COLUNAS)
    return df[df.codigo_af != ""], meta[1][0] if len(meta) > 1 else ""
