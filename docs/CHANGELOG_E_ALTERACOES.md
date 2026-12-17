# Registro de Alterações — Sistema de Gestão Contábil "Terceirize"

Este documento consolida as evoluções implementadas sobre a base inicial do sistema para atender aos requisitos operacionais, gerenciais e de identidade visual da **Terceirize**.

---

## 1. Identidade Visual (Logotipo)

- **Suporte a Logotipo Oficial:** O cabeçalho ([theme.py](file:///c:/Users/Suporte/Gestor%20Contabil/frontend/theme.py)) e a tela de login ([auth_ui.py](file:///c:/Users/Suporte/Gestor%20Contabil/frontend/auth_ui.py)) passam a exibir automaticamente a imagem do cliente quando enviada em `frontend/assets/logo.(png|jpg|jpeg|svg|webp)`.
- **Upload pela Interface:** Em **Configurações → Logo & Notificações** ([pages_operacoes.py](file:///c:/Users/Suporte/Gestor%20Contabil/frontend/pages_operacoes.py)), o Administrador pode enviar ou substituir o logotipo sem mexer em arquivos do servidor.

---

## 2. Cadastros Base (`Contabilidades` e `Responsáveis Operacionais`)

- **Contabilidades (`contabilidades`):** Cadastro de escritórios parceiros/contabilidades (ex.: Bel, 2C, Platano) com `Nome`, `CNPJ`, `Nome do Responsável`, `Observações` e status `Ativa/Inativa`.
- **Responsáveis Operacionais (`responsaveis_operacionais`):** Cadastro simplificado de funcionários operacionais contendo apenas `Nome` e status `Ativo/Inativo`.
- **Tela Dedicada:** Disponível para Administradores em **Cadastros Base** (`/cadastros`, [pages_cadastros_relatorios.py](file:///c:/Users/Suporte/Gestor%20Contabil/frontend/pages_cadastros_relatorios.py)) e via API REST em `/api/v1/contabilidades` e `/api/v1/responsaveis` ([cadastros.py](file:///c:/Users/Suporte/Gestor%20Contabil/backend/api/routes/cadastros.py)).

---

## 3. Cadastro e Personalização de Empresas (Clientes)

- **Vínculos por Seleção (Dropdown):** Nos formulários de criação e edição de empresas ([pages_empresas.py](file:///c:/Users/Suporte/Gestor%20Contabil/frontend/pages_empresas.py)), `Contabilidade Responsável` (`contabilidade_id`) e `Responsável Operacional` (`responsavel_id`) são selecionados via lista suspensa.
- **Inscrição Estadual:** Mantido o campo `Possui Inscrição Estadual?` (`Sim` / `Não`) e adicionado o campo de texto `inscricao_estadual` para o número da I.E.
- **Obrigações Aplicáveis por Empresa:** Adicionada a aba **Obrigações Aplicáveis** na tela da empresa, gravando em `empresas.obrigacoes_desativadas` (JSON/JSONB) os impostos e obrigações que não se aplicam àquele cliente. Itens desmarcados ficam ocultos na competência mensal e não entram no cálculo de pendências dos relatórios.

---

## 4. Reorganização de Abas e Grupos de Obrigações

Atualizado no parser de planilhas e seed ([excel_service.py](file:///c:/Users/Suporte/Gestor%20Contabil/backend/services/excel_service.py)):

| Grupo Anterior | Grupo Atual | Campos Movidos / Mantidos |
| :--- | :--- | :--- |
| `PARCELAMENTOS` | `PARCELAMENTOS` | Mantidos apenas `e-CAC`, `PGFN` e `SAT` |
| `PARCELAMENTOS` | **`CERTIDÕES / CONTÁBIL`** *(Novo)* | Movidos `CND` e `Regerar Contábil` |
| `IMPOSTOS` | `IMPOSTOS` | Mantidos tributos gerais + adicionada **`Alíquota Geral`** (`aliquota_geral`) |
| `IMPOSTOS` | **`ALÍQUOTAS ESTADUAIS/MUNICIPAIS`** *(Novo)* | Movidas `ALQ. ICMS` e `ALQ. ISS` |

---

## 5. Impostos/Obrigações Dinâmicos e Controle de Prazos

- **Criação Dinâmica:** Em **Configurações → Impostos & Obrigações**, o Administrador pode cadastrar novos impostos e obrigações (mensais ou anuais) para qualquer regime sem alterar código.
- **Vencimento Legal & Meta Interna:**
  - `RegimeCampo` recebeu `dia_vencimento_legal` (1 a 31), `prazo_legal_texto` e `antecedencia_dias` padrão.
  - Na competência mensal da empresa, cada obrigação exibe o vencimento legal, botão rápido **`OK`** e seletor de **Meta Interna** com opções de **`2, 3, 4, 5, 10 ou 15 dias antes`** do vencimento (salvo em `competencias.dados_especificos["_prazos_internos"]`).
- **Motor de Cálculo ([prazo_service.py](file:///c:/Users/Suporte/Gestor%20Contabil/backend/services/prazo_service.py)):** Classifica cada entrega como `concluido`, `no_prazo`, `atencao` (meta interna atingida) ou `atrasado` (após vencimento legal).

---

## 6. Perfis de Acesso, Carteira Operacional e Painel Gerencial

- **Vínculo Usuário ↔ Responsável Operacional:** Em **Usuários** (`/usuarios`), o Administrador pode vincular um usuário de perfil `Operacional` a um `ResponsavelOperacional` (`usuarios.responsavel_id`).
- **Perfil Operacional:**
  - Enxerga apenas as empresas da sua carteira (tanto na API `/api/v1/empresas` quanto na interface).
  - Acessa **Meu Painel** (`/meu-painel`) para visualizar pendências e entregas concluídas da sua carteira, com botão **Dar Baixa (OK)** em 1 clique.
- **Perfil Administrador (Dashboard Gerencial):**
  - Acessa **Relatórios** (`/relatorios`) com visão consolidada do mês/ano e filtros por **Contabilidade**, **Responsável Operacional** e **Status / Prazo**.

---

## 7. Notificações por E-mail (Pronto para Google Workspace)

- Implementado em [notification_service.py](file:///c:/Users/Suporte/Gestor%20Contabil/backend/services/notification_service.py) com leitura de variáveis SMTP em [config.py](file:///c:/Users/Suporte/Gestor%20Contabil/backend/core/config.py) e [.env.example](file:///c:/Users/Suporte/Gestor%20Contabil/.env.example).
- Permanece desativado (`NOTIFICATIONS_ENABLED=false`) até a migração da empresa para o Google Workspace.

---

## 8. Banco de Dados (Migração)

- Adicionada a migração [20261215_0002_cadastros_prazos_ie.py](file:///c:/Users/Suporte/Gestor%20Contabil/migrations/versions/20261215_0002_cadastros_prazos_ie.py) criando `contabilidades`, `responsaveis_operacionais` e as novas colunas em `usuarios`, `empresas` e `regimes_campos`.
