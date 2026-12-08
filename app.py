"""Painel da Diretoria: Portabilidade parada nos status 190 e 284 (Rede própria)."""
import datetime as dt
import hmac
import io
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

import dados_io

st.set_page_config(page_title="Portabilidade 190 e 284", layout="wide")

FUSO = ZoneInfo("America/Sao_Paulo")
STATUS = {
    "190": ("190 · Retorno CIP", "Retorno do saldo CIP: aguardando aprovação da loja."),
    "284": ("284 · Anuência", "Pedido de anuência: aguardando o cliente (a loja acompanha)."),
}
FAIXAS = ["Hoje", "1 a 2 dias", "3 a 5 dias", "6 a 10 dias", "Mais de 10 dias"]


def segredos() -> dict:
    try:
        return st.secrets.to_dict()
    except FileNotFoundError:
        return {}


def exigir_login(cfg: dict) -> None:
    if st.session_state.get("logado"):
        return
    st.title("Portabilidade · 190 e 284")
    if not cfg.get("usuario") or not cfg.get("senha"):
        st.error("Acesso não configurado: defina usuario e senha nos secrets.")
        st.stop()
    with st.form("login"):
        usuario = st.text_input("Usuário")
        senha = st.text_input("Senha", type="password")
        if st.form_submit_button("Entrar", type="primary"):
            ok_u = hmac.compare_digest(usuario.strip().lower().encode(), cfg["usuario"].lower().encode())
            ok_s = hmac.compare_digest(senha.encode(), cfg["senha"].encode())
            if ok_u and ok_s:
                st.session_state.logado = True
                st.rerun()
            st.error("Usuário ou senha incorretos.")
    st.stop()


@st.cache_data(ttl=300, show_spinner="Carregando dados...")
def carregar() -> tuple[pd.DataFrame, str]:
    df, atualizado = dados_io.ler(segredos())
    df = df.copy()
    df["valor_af"] = pd.to_numeric(df.valor_af, errors="coerce").fillna(0.0)
    df["data_entrada"] = pd.to_datetime(df.data_entrada, errors="coerce")
    df["data_digitacao"] = pd.to_datetime(df.data_digitacao, errors="coerce")
    for c in ("regional", "coordenador", "loja", "consultor", "banco_origem"):
        df[c] = df[c].replace("", "(não informado)")
    return df, atualizado


def milhar(n) -> str:
    return f"{n:,.0f}".replace(",", ".")


def reais(v: float) -> str:
    return "R$ " + f"{v:,.2f}".translate(str.maketrans(",.", ".,"))


def faixa(dias: int) -> str:
    return FAIXAS[0 if dias <= 0 else 1 if dias <= 2 else 2 if dias <= 5 else 3 if dias <= 10 else 4]


def ranking(df: pd.DataFrame, niveis: list[str]) -> pd.DataFrame:
    g = df.groupby(niveis, as_index=False).agg(
        AFs=("codigo_af", "size"), Valor=("valor_af", "sum"),
        media=("dias", "mean"), maximo=("dias", "max"),
        antigas=("dias", lambda s: int((s > 5).sum())))
    return g.sort_values(["AFs", "Valor"], ascending=False).rename(columns={
        "regional": "Regional", "coordenador": "Coordenador", "loja": "Loja",
        "media": "Dias parados (média)", "maximo": "Dias (máx.)", "antigas": "Há mais de 5 dias"})


def excel(df: pd.DataFrame) -> bytes:
    buf = io.BytesIO()
    df.to_excel(buf, index=False, sheet_name="AFs")
    return buf.getvalue()


def aba_status(df: pd.DataFrame, cod: str) -> None:
    st.caption(STATUS[cod][1])
    d = df[df.cod_status == cod]
    if d.empty:
        st.info("Nenhuma AF neste status com os filtros atuais.")
        return

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("AFs paradas", milhar(len(d)), border=True)
    c2.metric("Valor (VLR AF)", reais(d.valor_af.sum()), border=True)
    c3.metric("Dias parados (média)", f"{d.dias.mean():.1f}".replace(".", ","), border=True)
    c4.metric("Há mais de 5 dias", milhar((d.dias > 5).sum()), border=True)

    st.subheader("Tempo parado no status (dias corridos)")
    f = d.groupby(d.dias.map(faixa)).agg(AFs=("codigo_af", "size"), Valor=("valor_af", "sum"))
    f = f.reindex(FAIXAS, fill_value=0).rename_axis("Faixa").reset_index()
    g, t = st.columns([3, 2])
    g.bar_chart(f, x="Faixa", y="AFs", sort=False, height=260)
    t.dataframe(f.style.format({"Valor": reais}), hide_index=True, width="stretch")

    st.subheader("Ranking")
    nivel = st.segmented_control("Ver por", ["Regional", "Coordenador", "Loja"], default="Regional",
                                 key=f"nivel_{cod}") or "Regional"
    niveis = {"Regional": ["regional"], "Coordenador": ["regional", "coordenador"],
              "Loja": ["regional", "coordenador", "loja"]}[nivel]
    st.dataframe(ranking(d, niveis).style.format(
        {"Valor": reais, "Dias parados (média)": lambda v: f"{v:.1f}".replace(".", ",")}),
        hide_index=True, width="stretch")

    st.subheader("Propostas (mais antigas primeiro)")
    lista = d.sort_values(["dias", "valor_af"], ascending=False)[[
        "codigo_af", "dias", "data_entrada", "hora_entrada", "valor_af", "regional", "coordenador", "loja",
        "consultor", "banco_origem", "data_digitacao"]].rename(columns={
            "codigo_af": "Código AF", "dias": "Dias parados", "data_entrada": "Entrada no status",
            "hora_entrada": "Hora", "valor_af": "Valor AF", "regional": "Regional", "coordenador": "Coordenador",
            "loja": "Loja", "consultor": "Consultor", "banco_origem": "Banco de origem",
            "data_digitacao": "Digitação"})
    st.dataframe(lista.style.format({"Valor AF": reais}), hide_index=True, width="stretch", column_config={
        "Entrada no status": st.column_config.DateColumn(format="DD/MM/YYYY"),
        "Digitação": st.column_config.DateColumn(format="DD/MM/YYYY")})
    st.download_button("Baixar em Excel", excel(lista), key=f"xlsx_{cod}",
                       file_name=f"portabilidade_{cod}_{dt.datetime.now(FUSO):%Y%m%d_%H%M}.xlsx")


@st.fragment(run_every="5m")
def painel() -> None:
    try:
        df, atualizado = carregar()
    except Exception:  # noqa
        st.error("Não foi possível ler os dados agora. A tela tenta de novo em alguns minutos.")
        return
    if not atualizado:
        st.warning("Ainda não há dados carregados.")
        return

    agora = dt.datetime.now(FUSO)
    quando = dt.datetime.strptime(atualizado, "%Y-%m-%d %H:%M").replace(tzinfo=FUSO)
    st.markdown(f"**Atualizado em {quando:%d/%m/%Y às %H:%M}** · Rede própria")
    # a carga roda em dias úteis das 08h às 19h, a cada 30 min
    if agora.weekday() < 5 and 9 <= agora.hour < 19 and agora - quando > dt.timedelta(minutes=75):
        st.warning("Dados desatualizados: a carga automática não roda há mais de 1 hora.")

    df = df.assign(dias=(pd.Timestamp(agora.date()) - df.data_entrada).dt.days.fillna(0).astype(int))
    for coluna, (campo, rotulo) in zip(st.columns(3), [("regional", "Regional"), ("coordenador", "Coordenador"),
                                                       ("loja", "Loja")]):
        escolha = coluna.multiselect(rotulo, sorted(df[campo].unique()), placeholder="Todos", key=f"f_{campo}")
        if escolha:
            df = df[df[campo].isin(escolha)]

    qtd = df.cod_status.value_counts()
    abas = st.tabs([f"{nome} ({milhar(qtd.get(cod, 0))})" for cod, (nome, _) in STATUS.items()])
    for aba, cod in zip(abas, STATUS):
        with aba:
            aba_status(df, cod)


exigir_login(segredos())
st.title("Portabilidade · 190 e 284")
painel()
