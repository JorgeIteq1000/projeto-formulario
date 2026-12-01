# 🎓 Automação de Emissão de Certificados (Extensão e Aperfeiçoamento)

Sistema integrado para solicitação, validação de períodos pedagógicos, emissão de certificados no **Lyra**, acompanhamento em painel **Kanban**, registro no **Google Sheets**, criação de cards no **Bitrix24 (SPA)**, disparos de **WhatsApp via Zionic** e cancelamento automático após **96 horas** sem resposta do aluno.

Domínio de produção: **`https://certificadoies.com.br`**

---

## Índice

1. [Visão Geral do Fluxo (Ponta a Ponta)](#-visão-geral-do-fluxo-ponta-a-ponta)
2. [Painel Administrativo (Kanban e Controles)](#-painel-administrativo-kanban-e-controles)
3. [Regras de Negócio e Validações do Formulário](#-regras-de-negócio-e-validações-do-formulário)
4. [Integração WhatsApp / Régua Zionic](#-integração-whatsapp--régua-zionic)
5. [Integração Lyra (Emissão, Cancelamento e Data Futura)](#-integração-lyra-emissão-cancelamento-e-data-futura)
6. [Listadores e Scripts Auxiliares (`LISTADOR/`)](#-listadores-e-scripts-auxiliares-listador)
7. [API do Servidor Express (`server.js`)](#-api-do-servidor-express-serverjs)
8. [Variáveis de Ambiente (`.env`)](#-variáveis-de-ambiente-env)
9. [Google Sheets e Apps Script](#-google-sheets-e-apps-script)
10. [Workflows em Nuvem (GitHub Actions)](#-workflows-em-nuvem-github-actions)
11. [Autenticação e Segurança](#-autenticação-e-segurança)
12. [Desenvolvimento, Build e Testes](#-desenvolvimento-build-e-testes)
13. [Estrutura do Projeto](#-estrutura-do-projeto)

---

## 🔄 Visão Geral do Fluxo (Ponta a Ponta)

1. **Captação de Solicitações (`LISTADOR/listador-extensoes-aperf.py`)**:
   - Executa automaticamente no GitHub Actions (a cada ~22 min) ou sob demanda pelo botão **Executar Listador** no painel (`POST /api/listador/executar`).
   - Autentica no Lyra, busca solicitações de **Extensão 45h**, **Extensão 100h** e **Aperfeiçoamento** nos status `Aguardando Aprovação` e `Aguardando Pagamento`, consulta dados cadastrais/telefone e insere novas linhas na aba **`Extensões e Aperfeiçoamentos`** do Google Sheets.
2. **Geração de Link e Entrada no Painel**:
   - O Google Apps Script (`preencherLinksNovos`) ou o servidor gera um link único determinístico por `CPF + janela de 96h` (`HMAC-SHA256`):
     `https://certificadoies.com.br/solicitacoes/<token>`.
   - Solicitações do mesmo aluno dentro da janela de **96 horas** são agrupadas em um único link.
3. **Régua de WhatsApp (`Zionic/reguaWhatsApp.js`)**:
   - Roda automaticamente a cada **1 hora** no servidor (`server.js`) e também via GitHub Actions (`whatsapp-regua-cron.yml`).
   - Envia boas-vindas com o link (D0), lembretes diários e alerta crítico antes do vencimento de 96h.
4. **Preenchimento pelo Aluno (`/solicitacoes/:token`)**:
   - O aluno confere os dados pessoais (podendo clicar em **Atualizar Link** caso tenha corrigido algo no cadastro do Lyra).
   - Informa se atua na Rede Municipal, escolhe/aceita ou ajusta os períodos sugeridos e envia a confirmação.
5. **Orquestração Pós-Envio (`POST /api/link/:token/resposta`)**:
   - Gera protocolo (`CERT-AAAA-XXXXXX`), grava `EMITIR` na planilha, cria o card no **Bitrix24 SPA** e dispara a confirmação no WhatsApp.
   - Emite os certificados no **Lyra** (automaticamente após janela configurada se o interruptor estiver ligado, ou manualmente pelo botão **Emitir** no Kanban).
   - Cursos marcados como `[CANCELADO - DATA FUTURA]` são **cancelados no Lyra** durante a emissão dos demais cursos, com aviso ao aluno no WhatsApp.
6. **Expiração de 96 Horas**:
   - Alunos que não respondem dentro das 96h têm suas solicitações canceladas no Lyra (`POST /api/lyra/cancelar-expirados`), movidas para a aba **`Solicitaões Canceladas`** e notificadas no WhatsApp. Links expirados retornam **HTTP 410**.

---

## 🖥️ Painel Administrativo (Kanban e Controles)

Acessível na raiz (`/`), protegido por login corporativo (`LoginView.jsx`).

### Colunas do Kanban (`AdminKanban.jsx`)
1. **ENTRADA**: alunos que receberam o link e ainda estão dentro da janela de 96h aguardando preenchimento.
2. **EMITIR**: alunos que já responderam ao formulário (`status = EMITIR`), aguardando emissão manual (botão **Emitir**) ou fila automática.
3. **EMITIDOS**: alunos cujos certificados já foram emitidos no Lyra (`emitidoNoLyra = true` ou status `Aprovado` na planilha).
4. **CANCELADOS (96H)**: alunos cujas solicitações expiraram após 96 horas sem resposta e foram canceladas automaticamente (`tokensCancelados` / aba `Solicitaões Canceladas`).

### Recursos do Painel
- **Interruptor de Certificação Automática**: alterna em tempo real entre **emissão manual** (botão **Emitir** por card) e **emissão automática** agendada (`PUT /api/configuracoes`, persistido em `data/config.json`).
- **Botão `Executar Listador`**: dispara a varredura no Lyra diretamente pelo painel (`POST /api/listador/executar`) com feedback de execução em andamento.
- **Disparo de WhatsApp / Régua**: permite acionar ou acompanhar a régua de notificações diretamente pelo painel.
- **Indicadores e Filtros**: contagem por coluna, tempo restante da janela de 96h, status de envio no WhatsApp, badge de vínculo com certificado Impresso (`AGUARDANDO_PAGAMENTO` / `APROVADO`), busca por nome/CPF/protocolo/customização.

---

## 📋 Regras de Negócio e Validações do Formulário

Implementadas no frontend ([`src/components/StudentForm.jsx`](file:///d:/projeto-formulario/src/components/StudentForm.jsx)), no motor de datas ([`src/utils/dateSuggestions.js`](file:///d:/projeto-formulario/src/utils/dateSuggestions.js)) e revalidadas no backend ([`server.js`](file:///d:/projeto-formulario/server.js)).

- **Dados Pessoais (somente leitura)**: Nome, CPF, Data de Nascimento, RG e Naturalidade/Nacionalidade lidos da aba `Extensões e Aperfeiçoamentos`.
  - Caso o aluno perceba alguma divergência cadastral, o botão **Atualizar Link** (`POST /api/link/:token/atualizar-dados`) consulta os dados atualizados diretamente no Lyra e atualiza a planilha sem perder o token.
- **Data da Última Evolução Funcional (Rede Municipal)**:
  - Aceita **qualquer data passada válida** (mesmo anterior a 17 meses), bloqueando apenas data ausente, inválida ou futura.
  - Quando a evolução informada for mais antiga que 17 meses, as sugestões de períodos abrem normalmente a partir da **data mais antiga permitida dentro da regra de 17 meses**.
- **Cálculo de Períodos por Carga Horária (sempre em dias úteis)**:
  - `45h`: `1 mês` (1º ao último dia útil do mês).
  - `100h` e `120h`: `2 meses`.
  - `180h` (Aperfeiçoamento): `3 meses`.
  - Feriados nacionais e de SP tratados em [`src/utils/feriados.js`](file:///d:/projeto-formulario/src/utils/feriados.js).
  - Cursos sequenciais, sem sobreposição e respeitando a janela mínima de **30 dias** entre datas de conclusão.
- **Recusa de Sugestão ("Não Aceito") e Data Customizada**:
  - O aluno informa a **Data de Conclusão** desejada; o sistema antecipa fins de semana/feriados para o dia útil anterior e recalcula os cursos seguintes mantendo os 30 dias de intervalo.
  - Se a data escolhida extrapolar o limite retroativo de 17 meses para aquele curso, exibe a mensagem orientando a **data mínima de conclusão válida específica daquela carga horária**:
    > *"O período não pode ser contabilizado, favor escolher uma data a partir de DD/MM/AAAA, ou entre em contato com a Central de Atendimento, pelo telefone (11) 2074-5110, no setor de Emissão."*
- **Cursos com Data Futura (`[CANCELADO - DATA FUTURA]`)**:
  - Períodos cujo término ultrapasse a data atual são sinalizados automaticamente como `[CANCELADO - DATA FUTURA]`.
- **Cache HTTP desabilitado nas APIs**: todas as rotas `/api/*` respondem com `Cache-Control: no-store`.

---

## 💬 Integração WhatsApp / Régua Zionic

Implementada em [`Zionic/zionicClient.js`](file:///d:/projeto-formulario/Zionic/zionicClient.js), [`Zionic/reguaWhatsApp.js`](file:///d:/projeto-formulario/Zionic/reguaWhatsApp.js) e [`Zionic/mensagemTemplate.js`](file:///d:/projeto-formulario/Zionic/mensagemTemplate.js).

- **Cadência no Servidor**: execução automática a cada **1 hora** (`setInterval` em `server.js`) + possibilidade de disparo manual pelo painel ou GitHub Actions.
- **Intervalo Anti-Bloqueio**: delay obrigatório entre mensagens no lote (`ZIONIC_DELAY_ENTRE_ENVIOS_MS`).
- **Tag de Atendimento**: contatos criados/atualizados recebem a tag **`ADM-Processo de Extensão/Aperfeiçoamento`**.
- **6 Mensagens Padronizadas (com concordância singular/plural)**:
  1. **D0 (Boas-vindas)**: envio inicial do link do formulário.
  2. **Lembrete 24h (`LEMBRETE_1`, `LEMBRETE_2`, ...)**: acompanhamento diário enquanto não responder.
  3. **Alerta Crítico (`ALERTA_24H`)**: aviso antes do encerramento da janela de 96h.
  4. **Expirado (`EXPIRADO_96H`)**: comunica o cancelamento por prazo expirado e orienta nova solicitação no Portal.
  5. **Formulário Enviado**: confirma recebimento e informa prazo de até 02 dias úteis.
  6. **Certificado Emitido (`EMITIDO_ENVIADO`)**:
     - Suporta 3 variações conforme vínculo com solicitação Impressa (`Digital padrão`, `Impresso AGUARDANDO_PAGAMENTO` e `Impresso APROVADO`).
     - Quando houver cursos cancelados por data futura no mesmo envio, inclui automaticamente um **bloco de atenção listando os cursos cancelados** (singular ou plural) e orientando nova solicitação futura pelo Portal do Aluno.

---

## ⚙️ Integração Lyra (Emissão, Cancelamento e Data Futura)

Implementada em [`services/lyra.js`](file:///d:/projeto-formulario/services/lyra.js) e orquestrada em [`server.js`](file:///d:/projeto-formulario/server.js).

- **Criptografia de Rotas**: autenticação JWT + criptografia AES-256-CBC compatível com `api-gateway.faculdadeesp.com.br`.
- **Emissão Sequencial (`emitirCertificadoLyra`)**:
  - Busca solicitação `waiting_approval` por `CPF` + `CONTRATO` + `CURSO`.
  - Consulta `build-data/{id}` e `next-book-registry/{certificadora}/{tipoCurso}` em fila serializada com retry automático em conflito `409`.
  - Envia `PUT .../approve` com as datas confirmadas pelo aluno (ou datas originais do `build-data` quando não for professor da Rede Municipal).
- **Cancelamento de Data Futura na Emissão**:
  - Tanto na emissão manual (**Emitir**) quanto na automática, cursos válidos são emitidos e cursos marcados como `[CANCELADO - DATA FUTURA]` são **cancelados automaticamente no Lyra** (`cancelarSolicitacaoLyra`) com ocorrência informando data futura conforme aceite do aluno.
- **Cancelamento 96h / Inatividade (`LYRA_DEFAULT_CANCEL_REASON`)**:
  > *"Solicitação cancelada devido inatividade."*
- **Cancelamento de Impressos (`LISTADOR/cancelar-impressos-aguardando-pagamento.py`)**:
  > *"Solicitação cancelada devido inatividade. O processo seguiu para a emissão no formato digital. Para emissão no formato impresso, realizar nova solicitação e efetuar o pagamento correspondente à mesma."*

---

## 🐍 Listadores e Scripts Auxiliares (`LISTADOR/`)

| Arquivo | Finalidade |
| :--- | :--- |
| [`LISTADOR/listador-extensoes-aperf.py`](file:///d:/projeto-formulario/LISTADOR/listador-extensoes-aperf.py) | Listador principal (Extensão 45h, Extensão 100h e Aperfeiçoamento; `Aguardando Aprovação` e `Aguardando Pagamento`) que alimenta o Google Sheets. |
| [`LISTADOR/listador-impressos-aguardando-pagamento.py`](file:///d:/projeto-formulario/LISTADOR/listador-impressos-aguardando-pagamento.py) | Consulta isolada de certificados **Impressos** em `Aguardando Pagamento` gravando na aba `IMPRESSOS`. |
| [`LISTADOR/cancelar-impressos-aguardando-pagamento.py`](file:///d:/projeto-formulario/LISTADOR/cancelar-impressos-aguardando-pagamento.py) | Script de cancelamento em lote no Lyra para os CPFs da aba `IMPRESSOS`, registrando resultado na planilha. |
| [`LISTADOR/listador-consulta-isolada.py`](file:///d:/projeto-formulario/LISTADOR/listador-consulta-isolada.py) | Utilitário para consultas pontuais de solicitações no Lyra sem alterar a aba principal. |

---

## 🌐 API do Servidor Express (`server.js`)

### Rotas Públicas (Aluno)
- `GET /api/link/:token` — Retorna os dados do aluno, cursos agrupados (janela 96h) e status (ou `410` se expirado).
- `POST /api/link/:token/atualizar-dados` — Reconsulta os dados cadastrais do aluno no Lyra e atualiza a planilha.
- `POST /api/link/:token/resposta` — Valida períodos, salva resposta, registra `EMITIR` + protocolo na planilha, cria card no Bitrix24, agenda/executa Lyra e dispara WhatsApp.
- `GET /api/health` — Healthcheck do servidor.

### Rotas Administrativas (Token HMAC-SHA256)
- `POST /api/auth/login` | `GET /api/auth/me` | `POST /api/auth/logout` — Autenticação corporativa via aba `USUARIOS`.
- `GET /api/solicitacoes` — Lista completa para o Kanban (`ENTRADA`, `EMITIR`, `EMITIDOS` e `cancelados` de 96h), incluindo timers de 96h e status WhatsApp.
- `GET /api/estatisticas` — Métricas consolidadas do painel.
- `GET /api/configuracoes` | `PUT /api/configuracoes` | `POST /api/configuracoes` — Lê/altera o interruptor de Certificação Automática.
- `POST /api/solicitacoes/:token/emitir` — Aciona emissão manual no Lyra (emitindo válidos e cancelando cursos com data futura).
- `POST /api/listador/executar` — Dispara o script Python do Listador sob demanda.
- `POST /api/regua/executar` — Dispara execução manual da Régua de WhatsApp.
- `POST /api/notificacoes/whatsapp` — Disparo de notificação WhatsApp via Zionic.
- `POST /api/lyra/cancelar-expirados` — Cancela solicitações vencidas (96h) no Lyra (autenticado via `LINK_SECRET` / `x-cron-secret`).

---

## 🔐 Variáveis de Ambiente (`.env`)

Use [`.env.example`](file:///d:/projeto-formulario/.env.example) como modelo. Nunca versione `.env` ou chaves JSON.

| Variável | Obrigatória | Descrição |
| :--- | :---: | :--- |
| `PORT` | Sim | Porta do servidor Express (padrão `3000`). |
| `LINK_SECRET` | **Sim (Prod)** | Segredo forte para assinatura HMAC dos links, sessões e `/api/lyra/cancelar-expirados`. |
| `PUBLIC_FORM_URL` | **Sim (Prod)** | URL pública oficial (`https://certificadoies.com.br`). |
| `GOOGLE_SHEET_ID` | Sim | ID da planilha Google Sheets. |
| `GOOGLE_APPLICATION_CREDENTIALS` | Local | Caminho do arquivo JSON da Service Account (ex.: `./123.json`). |
| `GOOGLE_CREDENTIALS` / `GOOGLE_CREDENTIALS_BASE64` | Cloud | Conteúdo JSON (ou Base64) da Service Account em produção. |
| `GOOGLE_SHEET_SOMENTE_LEITURA` | Não | Se `true`, lê a planilha mas bloqueia gravações, emissões e disparos reais. |
| `BITRIX24_WEBHOOK_URL` | Sim | Webhook de entrada do Bitrix24 SPA. |
| `BITRIX24_SPA_ENTITY_TYPE_ID` | Sim | ID do SPA no Bitrix24 (`1046`). |
| `BITRIX24_SPA_CATEGORY_ID` | Sim | ID da categoria do funil (`76`). |
| `BITRIX24_SPA_STAGE_DEFAULT` | Sim | Estágio padrão (`DT1046_76:CLIENT`). |
| `BITRIX24_SPA_STAGE_REVISAO` | Sim | Estágio de revisão/customização (`DT1046_76:PREPARATION`). |
| `BITRIX24_SPA_FIELD_OBS` / `BITRIX24_SPA_FIELD_CURSOS` | Sim | Campos customizados de observação e cursos no SPA. |
| `LYRA_EMAIL` / `LYRA_PASSWORD` | **Sim (Prod)** | Credenciais de acesso à API do Lyra. |
| `LYRA_COMPANY` | Não | Código da empresa no Lyra (padrão `iteq`). |
| `ZIONIC_API_URL` | Sim (Wpp) | URL base da API Zionic (`https://api.zionic.app`). |
| `ZIONIC_EMAIL` / `ZIONIC_PASSWORD` / `ZIONIC_BEARER_TOKEN` | Sim (Wpp) | Credenciais para auto-login/refresh ou token fixo na Zionic. |
| `ZIONIC_COMPANY_ID` / `ZIONIC_WHATSAPP_INSTANCE_ID` | Sim (Wpp) | IDs da empresa e instância WhatsApp conectada na Zionic. |

---

## 📊 Google Sheets e Apps Script

1. **Permissão na Planilha**: compartilhar com a Service Account configurada como **Editor**.
2. **Abas principais**:
   - `Extensões e Aperfeiçoamentos` (GID `267936837`)
   - `Solicitaões Canceladas` (GID `710641972`)
   - `USUARIOS` (GID `1338320797`)
3. **Google Apps Script** ([`scripts/googleAppsScript.gs`](file:///d:/projeto-formulario/scripts/googleAppsScript.gs)):
   - Definir `LINK_SECRET` em *Propriedades do script* igual ao servidor.
   - Manter ativos os gatilhos `preencherLinksNovos` (*Ao alterar*) e `verificarExpiracao96h` (*A cada hora*).

---

## ☁️ Workflows em Nuvem (GitHub Actions)

- **[`.github/workflows/listador-cron.yml`](file:///d:/projeto-formulario/.github/workflows/listador-cron.yml)**: executa `listador-extensoes-aperf.py` em nuvem (~22 min) e aceita disparo manual (`workflow_dispatch`).
- **[`.github/workflows/whatsapp-regua-cron.yml`](file:///d:/projeto-formulario/.github/workflows/whatsapp-regua-cron.yml)**: executa a régua de WhatsApp em nuvem com opção de modo `envio_real` ou `simulacao` no disparo manual.

---

## 🔒 Autenticação e Segurança

- **Login Corporativo**: validado 100% no backend via aba `USUARIOS` ([`services/authUsuarios.js`](file:///d:/projeto-formulario/services/authUsuarios.js)), emitindo token `HMAC-SHA256` com validade de 12 horas.
- **Rotas de Aluno**: públicas apenas mediante posse do token HMAC válido de 22 caracteres.
- **Proteção contra Concorrência**: `enviosEmAndamento` e `emissoesEmAndamento` evitam duplo envio e dupla emissão por clique repetido; a emissão no Lyra usa fila serializada para `next-book-registry`.

---

## 💻 Desenvolvimento, Build e Testes

### Instalar dependências
```bash
npm install
pip install -r requirements.txt
```

### Rodar em desenvolvimento (Vite + Express)
```bash
npm start
```
- Frontend Vite: `http://localhost:5173`
- Backend Express: `http://localhost:3000`

### Build de produção e execução
```bash
npm run build
node server.js
```

### Suíte de testes automatizados (`146` testes)
```bash
npm test
```
Cobre regras de cálculo de datas (`dateSuggestions.js`), validação do formulário e barreiras HTTP, integração Google Sheets, criptografia/emissão/cancelamento no Lyra, fila automática vs manual, Bitrix24 SPA, autenticação administrativa e templates da régua WhatsApp.

---

## 📂 Estrutura do Projeto

```text
projeto-formulario/
├── .github/workflows/       # Workflows GitHub Actions (Listador e Régua WhatsApp)
├── LISTADOR/                # Scripts Python de varredura e cancelamento no Lyra
├── Zionic/                  # Cliente Zionic, motor da régua e templates de WhatsApp
├── data/                    # Persistência local (respostas.json, config.json)
├── docs/                    # Documentação técnica e manuais operacionais
├── scripts/                 # Google Apps Script e scripts auxiliares
├── services/                # Integrações (Lyra, Google Sheets, Bitrix24, Auth, Stores)
├── src/
│   ├── components/          # StudentForm.jsx, AdminKanban.jsx, LoginView.jsx
│   ├── data/                # Catálogo de cargas horárias
│   └── utils/               # dateSuggestions.js, feriados.js
├── tests/                   # Suíte de testes automatizados (node --test)
├── .env.example             # Modelo de variáveis de ambiente
├── package.json             # Scripts e dependências Node/React
├── requirements.txt         # Dependências Python do Listador
└── server.js                # Servidor Express e orquestração principal
```

---

**Feito por Jorge Augusto.**
