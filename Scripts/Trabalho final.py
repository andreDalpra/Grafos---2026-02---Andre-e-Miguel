# %%
# =====================================================================
# Trabalho: Rede de intertravamento dos conselhos das estatais federais
# Autor(es): Miguel e André
# Disciplina: Teoria dos Grafos / Ciência da Computação
# Base: Dados Gerais - Conselhos e Estatais (SIEST/SEST), planilhas mensais jan-out/2026
# =====================================================================
import re                       # expressões regulares (limpeza de texto)
import unicodedata              # remoção de acentos
import warnings
from pathlib import Path        # manipulação de caminhos de arquivos

import pandas as pd             # tratamento dos dados (tabelas)
import numpy as np
import networkx as nx           # grafos e algoritmos (centralidades, caminhos mínimos, comunidades)
import matplotlib.pyplot as plt # figuras
from matplotlib.lines import Line2D
from IPython.display import display

warnings.filterwarnings("ignore", category=UserWarning, module="openpyxl")
pd.set_option("display.max_colwidth", 90)
pd.set_option("display.width", 220)
pd.set_option("display.max_columns", 30)
plt.rcParams.update({"figure.facecolor": "white", "axes.facecolor": "white", "font.size": 9})

# --- Configurações do projeto ---------------------------------------------------------------------
PASTA_DADOS = Path(r"C:\Users\Miguel\Downloads\Trabalho grafos\Dados")                  # pasta com as planilhas "Conselhos MM-2026.xlsx"
PASTA_FIGURAS = Path(r"C:\Users\Miguel\Downloads\Trabalho grafos\Scripts\figuras")      # onde as figuras serão salvas
PASTA_FIGURAS.mkdir(exist_ok=True)

# Aparência dos grafos: o tipo do vértice é indicado pela FORMA e pela cor (nunca só pela cor)
COR   = {"conselheiro": "#D55E00", "empresa": "#0072B2", "orgao": "#009E73"}
FORMA = {"conselheiro": "^",       "empresa": "o",       "orgao": "s"}
NOME_TIPO = {"conselheiro": "Conselheiro", "empresa": "Empresa estatal", "orgao": "Órgão indicante"}
PALETA_GRUPOS = ["#0072B2", "#E69F00", "#009E73", "#D55E00", "#CC79A7", "#56B4E9"]   # cores dos 6 maiores grupos (os demais ficam cinza)

# %% [markdown]
# ## 1. Coleta e tratamento dos dados
# As planilhas já foram conferidas e organizadas (uma aba, sem rodapé e com o cabeçalho na primeira linha), então a leitura é direta.
# O que ainda precisa de tratamento:
# 
# | Problema | Tratamento |
# |---|---|
# | Linhas **"Cargo Vago"** | removidas — não são pessoas; ligariam dezenas de empresas a um "conselheiro" falso |
# | Nomes com **espaços sobrando ou acentos diferentes** entre meses | `formalizar_nome`: maiúsculas, sem acento, espaços únicos e `strip()` |
# | Mesma empresa com **siglas diferentes** conforme o mês (EBSERH / HUBrasil / HU Brasil; Caixa DTVM / CAIXA DTVM / CAIXA ASSET) | unificadas em `ALIAS_SIGLA` (a razão social é a mesma) |
# | Órgão indicante escrito de várias formas (`Ministério Setorial/…`, `Outros Ministérios/…`, `- CF`, `- CA`) | `separar_orgao`: o **vértice** é o órgão; o **vínculo** (setorial, outros…) vira atributo |
# | Categorias que não são um órgão único (Representante dos Empregados, Holding…) | mantidas, mas **sinalizadas** como genéricas |

# %%
# ---------------------------------------------------------------------------------------------------
# Dicionários de padronização
# ---------------------------------------------------------------------------------------------------
# Mesma razão social, sigla muda de um mês para o outro (conferido nas 10 planilhas)
ALIAS_SIGLA = {"EBSERH": "HU Brasil", "HUBrasil": "HU Brasil",
               "Caixa DTVM": "CAIXA ASSET", "CAIXA DTVM": "CAIXA ASSET"}

# "Órgãos" que na verdade são categorias de indicação; viram hubs artificiais no grafo, por isso ficam sinalizados
GENERICOS = {"Acionistas Minoritários", "Acionistas Preferenciais", "Cargo estatutário do presidente da empresa",
             "Classe Empresarial", "Controlador - Holding", "Representante dos Empregados"}

# Mesmo ministério com dois nomes nas planilhas
ALIAS_ORGAO = {"Ministério da Gestão e da Inovação em Serviços Públicos": "Ministério da Gestão"}


# ---------------------------------------------------------------------------------------------------
# Funções de limpeza
# ---------------------------------------------------------------------------------------------------
def formalizar_nome(texto):
    '''Padroniza um nome: sem acento, maiúsculas, sem espaços duplicados nem nas pontas.
    Ex.: "  João  da Silva " -> "JOAO DA SILVA".'''
    texto = unicodedata.normalize("NFKD", str(texto))                      # separa a letra do acento ("ã" -> "a" + "~")
    texto = "".join(c for c in texto if not unicodedata.combining(c))      # descarta os acentos soltos
    return re.sub(r"\s+", " ", texto).strip().upper()                      # espaços múltiplos -> 1 espaço; strip; maiúsculas


def separar_orgao(texto):
    '''Separa o texto da coluna "Órgão Indicante" em (órgão, vínculo).
    O VÉRTICE do grafo é o órgão; o vínculo descreve o tipo da indicação e fica como atributo da aresta.
    Ex.: "Controlador - Ministério Setorial/Ministério da Saúde" -> ("Ministério da Saúde", "Controlador - Ministério Setorial")'''
    texto = re.sub(r"\s+", " ", str(texto).replace("\xa0", " ")).strip()   # "\xa0" = espaço não separável (aparece em alguns meses)

    # Vagas previstas em lei: são do ministério citado, independentemente do texto que vem depois
    if texto.startswith("Ministério da Fazenda - CF"):
        return "Ministério da Fazenda", "Vaga legal (CF)"
    if texto.startswith("Ministério da Gestão - CA"):
        return "Ministério da Gestão", "Vaga legal (CA)"

    # Categorias genéricas não têm "/": o próprio texto é o nome
    if texto in GENERICOS or texto.startswith("Controlador - Holding"):
        return texto, "Categoria genérica"

    # Caso geral: "VÍNCULO/ÓRGÃO" -> divide na primeira barra
    if "/" in texto:
        vinculo, orgao = [parte.strip() for parte in texto.split("/", 1)]
        return ALIAS_ORGAO.get(orgao, orgao), vinculo

    return ALIAS_ORGAO.get(texto, texto), "Outro"


def carregar_planilhas(pasta):
    '''Lê todas as planilhas mensais e as empilha em um único DataFrame.
    Acrescenta a coluna "mes" (1º dia do mês) a partir do nome do arquivo, ex.: "Conselhos 03-2026.xlsx" -> 2026-03-01.
    É essa coluna que mantém a informação TEMPORAL e permite, na seção 2, separar simultâneo de sequencial.'''
    tabelas = []
    for arquivo in sorted(pasta.glob("Conselhos *.xlsx")):                 # sorted -> ordem cronológica (01-2026, 02-2026, ...)
        tabela = pd.read_excel(arquivo)                                    # planilhas já limpas: 1 aba, cabeçalho na 1ª linha
        tabela["mes"] = pd.to_datetime(arquivo.stem[-7:], format="%m-%Y")  # "Conselhos 03-2026"[-7:] == "03-2026"
        tabelas.append(tabela)
    return pd.concat(tabelas, ignore_index=True)

# %%
# ---------------------------------------------------------------------------------------------------
# Leitura e tratamento
# ---------------------------------------------------------------------------------------------------
bruto = carregar_planilhas(PASTA_DADOS)
print(f"{bruto['mes'].nunique()} planilhas lidas | {len(bruto)} linhas (inclui cargos vagos)")

df = bruto.rename(columns={"Empresa": "empresa", "Sigla": "sigla", "Conselho": "conselho", "Conselheiro": "conselheiro",
                           "Cargo": "cargo", "Órgão Indicante": "orgao_original", "Data Início": "inicio"})

df = df.drop(columns="conselho")                       # todas as linhas são "De Administração": coluna sem informação

# Textos: remove espaço não separável e espaços das pontas
for coluna in ["empresa", "sigla", "cargo"]:
    df[coluna] = df[coluna].astype(str).str.replace("\xa0", " ").str.strip()

# Conselheiro: nome padronizado; depois remove as vagas
df["conselheiro"] = df["conselheiro"].map(formalizar_nome)
vagas = df["conselheiro"] == "CARGO VAGO"
df = df[~vagas].copy()

# Empresa: unifica siglas renomeadas e usa um único nome de empresa por sigla (o mais frequente)
df["sigla"] = df["sigla"].replace(ALIAS_SIGLA)
df["empresa"] = df.groupby("sigla")["empresa"].transform(lambda nomes: nomes.mode().iat[0]) #------------------Importante

# Órgão indicante: separa órgão e vínculo
separado = df["orgao_original"].map(separar_orgao)     # Series de tuplas (órgão, vínculo)
df["orgao"] = separado.str[0]
df["vinculo"] = separado.str[1]
df["generico"] = df["orgao"].isin(GENERICOS)           # True para as categorias que não são um órgão único
df["inicio"] = pd.to_datetime(df["inicio"])

# %% [markdown]
# ## 2. Simultâneo × sequencial
# **Intertravamento** (*interlocking directorate*) é a mesma pessoa ocupando **ao mesmo tempo** cadeiras em 2 ou mais empresas.
# Ao juntar os 10 meses, quem **saiu** da empresa A e **entrou** na B aparece nas duas, mas nunca ocupou as duas vagas juntas: isso é **rotação**, não intertravamento.
# Por isso mantivemos o mês de cada linha. Cada planilha é uma fotografia mensal, então:
# 
# - **simultâneo:** em pelo menos um mês, a pessoa aparece em 2 ou mais empresas;
# - **sequencial:** esteve em 2 ou mais empresas ao longo do ano, mas nunca no mesmo mês.

# %%
# Uma linha por (conselheiro, empresa, mês). Elimina repetições, mas MANTÉM o mês (informação temporal).
presencas = df[["conselheiro", "sigla", "mes"]].drop_duplicates()

# Em cada mês, em quantas empresas DISTINTAS cada conselheiro aparece?  (nunique, e não contagem de linhas)
empresas_por_mes = presencas.groupby(["mes", "conselheiro"])["sigla"].nunique()

# SIMULTÂNEOS: pelo menos um mês com 2 ou mais empresas
meses_interligado = empresas_por_mes[empresas_por_mes >= 2]
simultaneos = set(meses_interligado.index.get_level_values("conselheiro"))

# Quem passou por 2 ou mais empresas ao longo de 2026 (juntando todos os meses)
empresas_no_ano = presencas.groupby("conselheiro")["sigla"].nunique()
passaram_por_2 = set(empresas_no_ano[empresas_no_ano >= 2].index)

# SEQUENCIAIS: passaram por 2+ empresas, mas nunca no mesmo mês (rotação)
sequenciais = passaram_por_2 - simultaneos

print(f"Conselheiros no total: {df['conselheiro'].nunique()}")
print(f"  passaram por 2+ empresas no ano ............ {len(passaram_por_2)}")
print(f"  SIMULTÂNEOS (2+ empresas no mesmo mês) ..... {len(simultaneos)}   <- intertravamento de verdade")
print(f"  só SEQUENCIAIS (rotação) ................... {len(sequenciais)}")


#FAZENDO O GRAFICO DE BARRAS
# Série mensal: quantos conselheiros estavam interligados em cada mês
serie_mensal = pd.DataFrame({"conselheiros": presencas.groupby("mes")["conselheiro"].nunique(),
                             "interligados": (empresas_por_mes >= 2).groupby("mes").sum()})
serie_mensal["%"] = (serie_mensal["interligados"] / serie_mensal["conselheiros"] * 100).round(1)
serie_mensal.index = serie_mensal.index.strftime("%m/%Y")


fig, ax = plt.subplots(figsize=(9, 3.8))
barras = ax.bar(serie_mensal.index, serie_mensal["interligados"], color=COR["conselheiro"], width=0.6)
for barra, valor in zip(barras, serie_mensal["interligados"]):
    ax.text(barra.get_x() + barra.get_width() / 2, valor + 0.3, int(valor), ha="center", fontsize=9)   # valor sobre a barra
ax.set_title("Conselheiros com assento em 2+ empresas no mesmo mês", loc="left", fontweight="bold")
ax.set_ylabel("nº de conselheiros")
ax.set_ylim(0, serie_mensal["interligados"].max() * 1.2)
for lado in ("top", "right"):
    ax.spines[lado].set_visible(False)
fig.tight_layout()
plt.show()

# %% [markdown]
# ## 3. Construção dos grafos
# Primeiro construímos uma **rede geral tripartida**, com três tipos de vértices: conselheiros, empresas estatais e órgãos indicantes. As arestas são não direcionadas e recebem o atributo `camada`, que informa qual relação representam.
#
# | Camada | Tipos de vértices ligados | Significado da aresta | Atributos principais |
# |---|---|---|---|
# | `conselheiro_empresa` | Conselheiro — Empresa | O conselheiro ocupou uma cadeira na empresa | Custo 1, cargo e período observado |
# | `orgao_empresa` | Órgão indicante — Empresa | O órgão indicou pelo menos um conselheiro para a empresa | Peso = número de conselheiros distintos; `dist = 1 / peso` |
#
# A partir da rede geral, extraímos duas camadas como subgrafos bipartidos: **G1**, formado apenas pelas arestas conselheiro–empresa, e **G2**, formado apenas pelas arestas órgão–empresa. Aplicamos as análises de cada relação ao seu respectivo subgrafo; a rede completa serve para mostrar a estrutura integrada. Assim, um caminho que atravesse as duas camadas não será tratado como prova de que um órgão indicou uma pessoa específica.
#
# ### Como a pessoa entra no G1
# O G1 só deve ligar duas empresas por um conselheiro se elas **realmente compartilharam esse conselheiro ao mesmo tempo**. Por isso a pessoa é dividida em **blocos de sobreposição**: duas empresas ficam no mesmo bloco se houve algum mês com a pessoa em ambas.
#
# - quem só teve rotação vira **um vértice por empresa** (`NOME [EMPRESA]`), sem ligar as empresas;
# - quem esteve em A+B em alguns meses e B+C em outros fica em **um vértice só** (foi ponte real entre elas — é a limitação dos 3 casos "mistos").

# %%
def blocos_de_sobreposicao(presencas_da_pessoa):
    '''Agrupa as empresas de UMA pessoa em blocos: duas empresas ficam no mesmo bloco se a pessoa
    esteve nas duas no mesmo mês (diretamente ou encadeadas por uma terceira empresa).
    Entrada: linhas (sigla, mes) da pessoa. Saída: lista de blocos, ex.: [["BNB"], ["BNDES", "PETROBRAS"]].'''
    ligacoes = nx.Graph()
    ligacoes.add_nodes_from(presencas_da_pessoa["sigla"].unique())
    for _, linhas_do_mes in presencas_da_pessoa.groupby("mes"):
        siglas = list(linhas_do_mes["sigla"].unique())
        # liga todas as empresas que a pessoa ocupava juntas neste mês
        ligacoes.add_edges_from((a, b) for i, a in enumerate(siglas) for b in siglas[i + 1:])
    return [sorted(bloco) for bloco in nx.connected_components(ligacoes)]


# Chave do vértice de cada par (conselheiro, empresa):
#   pessoa com 1 bloco  -> o próprio nome;   pessoa com vários blocos -> "NOME [A+B]", "NOME [C]", ...
vertice_da_pessoa = {}
for nome, presencas_da_pessoa in presencas.groupby("conselheiro"):
    blocos = blocos_de_sobreposicao(presencas_da_pessoa)
    for bloco in blocos:
        chave = nome if len(blocos) == 1 else f"{nome} [{'+'.join(bloco)}]"
        for sigla in bloco:
            vertice_da_pessoa[(nome, sigla)] = chave

df["no_pessoa"] = [vertice_da_pessoa[(nome, sigla)] for nome, sigla in zip(df["conselheiro"], df["sigla"])]

# %%
# ---------------------------------------------------------------------------------------------------
# Tabelas-base para os grafos (uma linha por aresta)
# ---------------------------------------------------------------------------------------------------
# G1: uma linha por (vértice-pessoa, empresa), com o PERÍODO de atuação (primeiro e último mês presentes)
arestas_g1 = (df.sort_values("mes")
                .groupby(["no_pessoa", "sigla"])
                .agg(conselheiro=("conselheiro", "first"),
                     primeiro_mes=("mes", "min"), ultimo_mes=("mes", "max"), n_meses=("mes", "nunique"),
                     cargo=("cargo", "last"), inicio_mandato=("inicio", "last"))
                .reset_index())

# G2: uma linha por (conselheiro, empresa, órgão): cada indicação distinta conta uma vez, não importa em quantos meses apareça
indicacoes = df.drop_duplicates(["conselheiro", "sigla", "orgao"])
peso_g2 = indicacoes.groupby(["orgao", "sigla"]).size()                                              # nº de conselheiros indicados
vinculos_g2 = indicacoes.groupby(["orgao", "sigla"])["vinculo"].agg(lambda v: " / ".join(sorted(set(v))))   # tipos de vínculo da indicação


def rotulo_curto(vertice):
    '''Rótulo curto para as figuras: primeiro e último nome. Ex.: "FABIO HENRIQUE BITTES TERRA [A+B]" -> "FABIO TERRA [A+B]".'''
    nome, _, sufixo = vertice.partition(" [")
    palavras = nome.split()
    curto = palavras[0] if len(palavras) == 1 else f"{palavras[0]} {palavras[-1]}"
    return curto + (f" [{sufixo}" if sufixo else "")


# %% [markdown]
# ### 3.1 Construção da rede geral tripartida

# %%
# --- Construção da rede tripartida geral --------------------------------------
def construir_grafo_geral(arestas_g1, pesos_g2, vinculos_g2):
    """Une as duas relações em uma rede geral e identifica a camada de cada aresta."""
    G = nx.Graph(name="Rede tripartida geral")

    # Identificadores tipados evitam colisões entre nomes iguais de tipos diferentes.
    for r in arestas_g1.itertuples():
        pessoa = ("conselheiro", r.no_pessoa)
        empresa = ("empresa", r.sigla)
        G.add_node(pessoa, tipo="conselheiro", rotulo=rotulo_curto(r.no_pessoa))
        G.add_node(empresa, tipo="empresa", rotulo=r.sigla)
        G.add_edge(
            pessoa, empresa, camada="conselheiro_empresa", peso=1, dist=1.0,
            cargo=r.cargo, n_meses=r.n_meses, primeiro_mes=r.primeiro_mes,
            ultimo_mes=r.ultimo_mes, inicio_mandato=r.inicio_mandato,
        )

    for (orgao, sigla), n in pesos_g2.items():
        no_orgao = ("orgao", orgao)
        empresa = ("empresa", sigla)
        G.add_node(no_orgao, tipo="orgao", rotulo=orgao, generico=orgao in GENERICOS)
        G.add_node(empresa, tipo="empresa", rotulo=sigla)
        G.add_edge(
            no_orgao, empresa, camada="orgao_empresa", peso=int(n), dist=1.0 / n,
            vinculos=vinculos_g2[(orgao, sigla)],
        )

    return G


G_GERAL = construir_grafo_geral(arestas_g1, peso_g2, vinculos_g2)
contagem_vertices = {
    tipo: sum(1 for _, atributos in G_GERAL.nodes(data=True) if atributos["tipo"] == tipo)
    for tipo in ("conselheiro", "empresa", "orgao")
}
contagem_arestas = {
    camada: sum(1 for _, _, atributos in G_GERAL.edges(data=True) if atributos["camada"] == camada)
    for camada in ("conselheiro_empresa", "orgao_empresa")
}
print(f"Rede geral tripartida: {G_GERAL.number_of_nodes()} vértices e {G_GERAL.number_of_edges()} arestas")
print(f"Vértices por tipo: {contagem_vertices}")
print(f"Arestas por camada: {contagem_arestas}")

# %% [markdown]
# ### 3.2 Separação das camadas para análise

# %%
# --- Extração dos subgrafos por camada ---------------------------------------
def extrair_subgrafo(G_geral, camada, nome):
    """Retira uma camada da rede geral e restaura os rótulos usados nas análises."""
    H = nx.Graph(name=nome)
    for u, v, atributos in G_geral.edges(data=True):
        if atributos["camada"] != camada:
            continue

        no_u, no_v = u[1], v[1]
        H.add_node(no_u, **G_geral.nodes[u])
        H.add_node(no_v, **G_geral.nodes[v])
        H.add_edge(no_u, no_v, **atributos)
    return H


G1 = extrair_subgrafo(G_GERAL, "conselheiro_empresa", "G1: Conselheiro-Empresa")
G2 = extrair_subgrafo(G_GERAL, "orgao_empresa", "G2: Orgao indicante-Empresa")

# Vértices-pessoa com 2+ empresas = interligados (no G1 só existem ligações simultâneas, pela divisão em blocos)
interligados = [v for v, atributos in G1.nodes(data=True) if atributos["tipo"] == "conselheiro" and G1.degree(v) >= 2]
nome_do_vertice = arestas_g1.drop_duplicates("no_pessoa").set_index("no_pessoa")["conselheiro"]
n_conselheiros = df["conselheiro"].nunique()

# Conferência: os interligados do grafo são exatamente os simultâneos calculados mês a mês na seção 2
assert set(nome_do_vertice[interligados]) == simultaneos
print(f"G1: {G1.number_of_nodes()} vértices, {G1.number_of_edges()} arestas  |  G2: {G2.number_of_nodes()} vértices, {G2.number_of_edges()} arestas")
print(f"Interligados no G1: {len(interligados)} de {n_conselheiros} conselheiros ({len(interligados)/n_conselheiros:.1%})")

# %% [markdown]
# ## 5. Representação visual
# **Relação (i).** Primeiro a visão geral do G1 inteiro (cada componente conexa em um quadrante; sem rótulos, para não poluir) e depois o **subgrafo mais relevante**: o núcleo de intertravamento, só com os conselheiros que ligam 2+ empresas e as empresas que eles conectam.

# %%
def layout_por_componente(G, k=0.7, seed=3, colunas=4, espaco=2.6):
    '''Posições dos vértices calculadas separadamente por componente conexa e dispostas em grade.
    Evita que componentes diferentes se sobreponham (o que sugeriria ligações que não existem).'''
    posicoes = {}
    for i, comp in enumerate(sorted(nx.connected_components(G), key=len, reverse=True)):
        sub = G.subgraph(comp)
        if len(comp) > 2:
            local = nx.spring_layout(sub, k=k, seed=seed, scale=1.0)         # força-mola: vértices ligados ficam próximos
        else:
            local = nx.circular_layout(sub, scale=0.4)                       # componentes minúsculas: posição simples
        dx, dy = (i % colunas) * espaco, -(i // colunas) * espaco            # posição da componente na grade
        posicoes.update({v: (x + dx, y + dy) for v, (x, y) in local.items()})
    return posicoes


def desenhar(H, pos, titulo, arquivo, cor_vertice=None, tamanho=None, rotulos=None, largura=None, figsize=(13, 9), fonte=8):
    '''Desenha o grafo H e salva a figura. Parâmetros opcionais:
    cor_vertice: dict vértice->cor (ex.: cor do grupo); tamanho: dict vértice->tamanho; rotulos: lista de vértices a rotular
    (None = todos; [] = nenhum); largura: espessura das arestas.'''
    fig, ax = plt.subplots(figsize=figsize)
    nx.draw_networkx_edges(H, pos, ax=ax, edge_color="#B4BBC4", width=largura if largura is not None else 1.2, alpha=0.9)

    for tipo, forma in FORMA.items():                                        # um tipo por vez, para usar formas diferentes
        vertices = [v for v in H if H.nodes[v]["tipo"] == tipo]
        if not vertices:
            continue
        nx.draw_networkx_nodes(H, pos, nodelist=vertices, node_shape=forma, ax=ax, edgecolors="white", linewidths=1,
                               node_color=[cor_vertice[v] if cor_vertice else COR[tipo] for v in vertices],
                               node_size=[tamanho[v] if tamanho else 140 for v in vertices])

    a_rotular = list(H) if rotulos is None else rotulos
    if a_rotular:
        ys = [p[1] for p in pos.values()]
        deslocamento = 0.03 * (max(ys) - min(ys))                            # rótulo logo acima do vértice, sem cobri-lo
        pos_rotulo = {v: (pos[v][0], pos[v][1] + deslocamento + (0.00006 * tamanho[v] if tamanho else 0.004)) for v in a_rotular}
        nx.draw_networkx_labels(H, pos_rotulo, labels={v: H.nodes[v]["rotulo"] for v in a_rotular}, font_size=fonte, ax=ax,
                                bbox=dict(facecolor="white", alpha=0.75, edgecolor="none", pad=0.5))

    tipos_presentes = {H.nodes[v]["tipo"] for v in H}
    legenda = [Line2D([], [], marker=FORMA[t], linestyle="", markersize=9, markeredgecolor="white", label=NOME_TIPO[t],
                      markerfacecolor="#8A939E" if cor_vertice else COR[t]) for t in FORMA if t in tipos_presentes]
    ax.legend(handles=legenda, loc="upper left", frameon=False)
    ax.set_title(titulo, loc="left", fontsize=12, fontweight="bold")
    ax.axis("off")
    fig.tight_layout()
    fig.savefig(PASTA_FIGURAS / f"{arquivo}.png", dpi=150)
    plt.show()


# --- Rede geral tripartida: todos os tipos de vértices e as duas camadas
pos_geral = layout_por_componente(G_GERAL, k=0.8, seed=19, colunas=8, espaco=2.4)
desenhar(
    G_GERAL,
    pos_geral,
    f"Rede geral tripartida: {G_GERAL.number_of_nodes()} vértices em {nx.number_connected_components(G_GERAL)} componentes",
    "rede_geral_tripartida",
    tamanho={v: 25 for v in G_GERAL},
    rotulos=[],
    largura=0.7,
    figsize=(16, 9),
)

# --- G1, visão geral: todos os vértices, sem rótulos
pos_g1 = layout_por_componente(G1, k=0.8, seed=3, colunas=8, espaco=2.4)
desenhar(G1, pos_g1, f"Relação (i), visão geral: {G1.number_of_nodes()} vértices em {nx.number_connected_components(G1)} componentes",
         "g1_geral", tamanho={v: 25 for v in G1}, rotulos=[], largura=0.8, figsize=(15, 8))

# %%
# --- G1, subgrafo relevante: núcleo de intertravamento (interligados + as empresas que eles ligam)
nucleo = set(interligados) | {empresa for v in interligados for empresa in G1[v]}
H1 = G1.subgraph(nucleo)
pos_h1 = layout_por_componente(H1, k=0.9, seed=7, colunas=3, espaco=3.0)
tamanho_h1 = {v: (220 if H1.nodes[v]["tipo"] == "conselheiro" else 90 + 110 * G1.degree(v) ** 0.5) for v in H1}   # empresa cresce com o nº de conselheiros
n_empresas_nucleo = sum(1 for v in H1 if H1.nodes[v]["tipo"] == "empresa")
desenhar(H1, pos_h1, f"Relação (i), núcleo: {len(interligados)} conselheiros ligam {n_empresas_nucleo} empresas ao mesmo tempo",
         "g1_nucleo_intertravamento", tamanho=tamanho_h1, figsize=(14, 10))

# %% [markdown]
# **Relação (ii).** O grafo inteiro é legível. O tamanho do vértice é proporcional ao nº de conselheiros indicados (grau ponderado) e a espessura da aresta, ao peso. Órgãos em **quadrado**.
# Em seguida, o **subgrafo mais relevante**: os 6 maiores órgãos "de verdade" (sem as categorias genéricas) e as empresas onde **2 ou mais deles** indicam conselheiros — ou seja, onde esses órgãos efetivamente dividem a indicação.

# %%
# --- G2, visão geral
pos_g2 = nx.spring_layout(G2, k=0.9, seed=11, weight="peso", iterations=200)
forca_g2 = dict(G2.degree(weight="peso"))                                    # grau ponderado = nº de conselheiros indicados
tamanho_g2 = {v: 50 + 55 * forca_g2[v] ** 0.5 for v in G2}                   # raiz quadrada evita hubs gigantes
largura_g2 = [0.6 + 0.7 * G2[u][v]["peso"] for u, v in G2.edges]
orgaos_g2 = [v for v in G2 if G2.nodes[v]["tipo"] == "orgao"]                # só os órgãos recebem rótulo (legibilidade)
desenhar(G2, pos_g2, "Relação (ii): órgãos indicantes e as empresas onde indicam conselheiros", "g2_orgao_empresa",
         tamanho=tamanho_g2, largura=largura_g2, rotulos=orgaos_g2, figsize=(14, 10), fonte=7)

# %%
# --- G2, subgrafo relevante: os 6 maiores órgãos "de verdade" (por nº de conselheiros indicados) e as empresas onde
#     2 ou mais deles indicam, ou seja, onde esses órgãos efetivamente dividem a indicação
orgaos_reais = [v for v in orgaos_g2 if not G2.nodes[v]["generico"]]
maiores_orgaos = sorted(orgaos_reais, key=lambda o: forca_g2[o], reverse=True)[:6]
empresas_compartilhadas = [e for e in G2 if G2.nodes[e]["tipo"] == "empresa"
                           and sum(1 for o in maiores_orgaos if G2.has_edge(o, e)) >= 2]
H2 = G2.subgraph(maiores_orgaos + empresas_compartilhadas)
pos_h2 = nx.spring_layout(H2, k=0.9, seed=4, weight="peso", iterations=200)
desenhar(H2, pos_h2, f"Relação (ii), subgrafo: {len(maiores_orgaos)} maiores órgãos e as {len(empresas_compartilhadas)} empresas onde 2+ deles indicam",
         "g2_coindicacao", tamanho={v: 80 + 45 * H2.degree(v, weight="peso") ** 0.5 for v in H2},
         largura=[0.6 + 0.7 * H2[u][v]["peso"] for u, v in H2.edges], figsize=(14, 10), fonte=8)


