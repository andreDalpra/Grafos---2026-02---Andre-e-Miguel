# Análise de Redes Complexas: Mapeamento de Conselheiros e Empresas Estatais no Brasil

## 1. Introdução e Objetivo
Este projeto tem como objetivo modelar, construir e analisar a rede de governança corporativa das empresas estatais brasileiras (federais, estaduais e municipais), mapeando a relação entre **membros de conselhos** (Administração e Fiscal) e **organizações estatais**. 

A abordagem permite identificar fenômenos de *interlocking directorates* (sobreposição de conselheiros), concentração de influência, pontes institucionais entre diferentes setores estratégicos e padrões de governança pública.

---

## 2. Fontes de Dados Recomendadas
Para garantir a integridade e a rastreabilidade da rede, recomenda-se o cruzamento das seguintes bases oficiais:

* **SEST (Secretaria de Coordenação e Governança das Empresas Estatais):** Panorama das Estatais Federais, composição de conselhos e diretoria executiva.
* **CVM (Comissão de Valores Mobiliários):** Formulários de Referência (FRE) para estatais de capital aberto (ex.: Petrobras, Banco do Brasil, Eletrobras, Sabesp).
* **Receita Federal (Dados Abertos - CNPJ/QSA):** Quadro de Sócios e Administradores para validação cadastral e cruzamento de CNPJs.
* **Portais da Transparência / LAI:** Atas de assembleias e portarias de nomeação (DOU e Diários Oficiais Estaduais) para histórico temporal.

---

## 3. Modelagem do Grafo

### 3.1. Grafo Bipartido (Rede Principal)
A estrutura primária é modelada como um grafo bipartido G = (U, V, E), onde:
* **U (Conjunto de Pessoas):** Conselheiros de Administração, Conselheiros Fiscais e Diretores.
  * *Atributos:* ID único (hash de CPF parcial + nome normalizado), gênero, formação, órgão de origem/indicação.
* **V (Conjunto de Organizações):** Empresas públicas e sociedades de economia mista.
  * *Atributos:* CNPJ, razão social, esfera (Federal/Estadual/Municipal), setor econômico (Energia, Financeiro, Saneamento, etc.), dependência do Tesouro.
* **E (Arestas):** Vínculo formal de atuação de um indivíduo u ∈ U em uma estatal v ∈ V.
  * *Atributos:* Cargo (Titular, Suplente, Presidente do Conselho), data de início, data de fim, status (ativo/inativo).

### 3.2. Projeções Monopartidas
A partir do grafo bipartido, extraem-se duas projeções analíticas:
1. **Projeção de Conselheiros (\(G_U\)):** Dois conselheiros estão conectados se participam (ou participaram) do mesmo conselho. O peso da aresta representa o número de conselhos em comum ou o tempo de convivência.
2. **Projeção de Estatais (\(G_V\)):** Duas estatais estão conectadas se compartilham ao menos um conselheiro (*board interlock*). O peso indica a quantidade de conselheiros compartilhados.
