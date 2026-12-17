# Sistema de Gestão Contábil — Terceirize

Sistema web interno para gestão contábil mensal multi-regimes, substituindo a planilha `CONTROLE EMPRESAS.xlsx` por um banco PostgreSQL escalável, controle de competências por mês/ano, gestão de carteiras operacionais, prazos internos/legais, importação/exportação Excel e trilha de auditoria.

---

## Visão Geral da Arquitetura

- **Backend:** Python 3.11+ · FastAPI (`/api/v1`) · Pydantic v2 · SQLAlchemy 2.x · Alembic
- **Frontend:** NiceGUI (tema corporativo integrado ao FastAPI na porta `9030`)
- **Banco de Dados:** PostgreSQL 16 (colunas fixas + `JSONB` para dados específicos de cada regime)
- **Autenticação:** JWT (`PyJWT`) + hash de senhas (`bcrypt`), com perfis `admin` e `operador`
- **Excel:** `openpyxl` (importação das 5 abas com cabeçalho em 2 linhas e exportação formatada `.xlsx`)
- **Containerização:** Docker + `docker-compose`

### Estrutura de Pastas

```text
├── backend/
│   ├── api/
│   │   ├── deps.py                  # Autenticação JWT e guarda de Administrador
│   │   └── routes/                  # auth, cadastros, empresas, competencias, regimes_campos, import_export, auditoria
│   ├── core/                        # config.py (.env), database.py, security.py
│   ├── models/                      # Entidades SQLAlchemy e enums de regimes/status
│   ├── schemas/                     # Validação Pydantic v2
│   ├── services/                    # Regras de competência, prazos, auditoria, Excel e e-mail
│   └── main.py                      # App FastAPI + arquivos estáticos (/assets) + NiceGUI
├── frontend/
│   ├── assets/                      # Logotipo oficial do cliente (logo.png/svg/jpg)
│   ├── auth_ui.py                   # Tela de login (/login)
│   ├── pages_empresas.py            # Listagem, detalhes, competência mensal e obrigações aplicáveis
│   ├── pages_cadastros_relatorios.py# Cadastros Base (/cadastros), Relatórios (/relatorios) e Meu Painel (/meu-painel)
│   ├── pages_operacoes.py           # Importar, Exportar, Usuários e Configurações
│   └── theme.py                     # Layout, sidebar por perfil e suporte ao logotipo
├── migrations/                      # Migrações Alembic (0001 inicial + 0002 cadastros/prazos/IE)
├── scripts/
│   ├── seed_db.py                   # Cria Admin/Operador iniciais e popula regimes_campos pela planilha
│   └── import_planilha.py           # CLI para importar CONTROLE EMPRESAS.xlsx
├── docs/
│   └── CHANGELOG_E_ALTERACOES.md    # Histórico detalhado das alterações implementadas
├── tests/                           # Suíte pytest (regras de negócio, prazos, carteira, import/export)
├── docker-compose.yml
├── Dockerfile
└── .env.example
```

---

## Como Funciona na Prática

### 1. Perfis de Acesso
- **Administrador (`admin`):**
  - Acesso completo a **Empresas** (`/`), **Relatórios** (`/relatorios`), **Cadastros Base** (`/cadastros`), **Importar Excel** (`/importar`), **Exportar** (`/exportar`), **Usuários** (`/usuarios`) e **Configurações** (`/configuracoes`).
  - Pode reabrir competências fechadas, criar novos impostos/obrigações dinamicamente e vincular usuários operacionais às suas carteiras.
- **Operacional (`operador`):**
  - Enxerga exclusivamente as empresas atribuídas ao seu **Responsável Operacional** (`usuarios.responsavel_id`).
  - Inicia em **Meu Painel** (`/meu-painel`), onde acompanha o que está concluído (`OK`) e o que está em aberto/atrasado, podendo dar baixa com 1 clique ou abrir a empresa para preencher valores.

### 2. Regimes e Organização das Abas
O sistema suporta os 5 regimes da planilha original (`Simples Nacional`, `Lucro Presumido`, `MEI`, `Terceiro Setor` e `Condomínios`), organizando os campos mensais nos grupos:
- `NOTAS`
- `IMPOSTOS` *(inclui `Alíquota Geral`)*
- `ALÍQUOTAS ESTADUAIS/MUNICIPAIS` *(`ALQ. ICMS`, `ALQ. ISS`)*
- `OBRIGAÇÕES ACESSÓRIAS MENSAIS`
- `PARCELAMENTOS` *(`e-CAC`, `PGFN`, `SAT`)*
- `CERTIDÕES / CONTÁBIL` *(`CND`, `Regerar Contábil`)*
- `OBRIGAÇÕES ACESSÓRIAS ANUAIS`

Cada empresa possui a aba **Obrigações Aplicáveis** para desativar impostos/obrigações que não se aplicam a ela, e cada obrigação permite configurar a **Meta Interna** (`2, 3, 4, 5, 10 ou 15 dias antes` do vencimento legal).

### 3. Controle Mensal (Competências)
- Toda entrega mensal é versionada por `(empresa_id, mes, ano)`.
- Ao clicar em **Fechar Mês**, a competência fica bloqueada contra alterações; somente um Administrador pode clicar em **Reabrir Mês**.
- Todas as criações, edições, fechamentos e reaberturas ficam gravados na tabela `auditoria`.

### 4. Notificações (Google Workspace)
O módulo [notification_service.py](file:///c:/Users/Suporte/Gestor%20Contabil/backend/services/notification_service.py) já está pronto para envio via SMTP (`smtp.gmail.com:587`). Quando a migração para o Google Workspace estiver concluída, basta preencher no `.env`:

```env
NOTIFICATIONS_ENABLED=true
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=seu-email@terceirize.com.br
SMTP_PASSWORD=sua-senha-de-app
SMTP_FROM=seu-email@terceirize.com.br
```

---

## Como Subir o Sistema

### Via Docker (Recomendado)

```bash
docker compose up --build
```

O container executa automaticamente `alembic upgrade head` e `python scripts/seed_db.py` antes de iniciar o servidor na porta `9030`:
- **Sistema Web:** `http://localhost:9030` *(ou `http://<IP-DO-SERVIDOR>:9030` na rede interna)*
- **Swagger API:** `http://localhost:9030/api/docs`

**Credenciais iniciais (definidas em [.env.example](file:///c:/Users/Suporte/Gestor%20Contabil/.env.example)):**
- **Administrador:** `admin@terceirize.com.br` / `admin123`
- **Operador padrão:** `operador@terceirize.com.br` / `operador123`

### Liberação na Rede Interna (Windows Firewall)
Execute no PowerShell **como Administrador**:

```powershell
New-NetFirewallRule -DisplayName "Terceirize Contabil 9030" -Direction Inbound -LocalPort 9030 -Protocol TCP -Action Allow -Profile Private,Domain
```

### Desenvolvimento Local (sem Docker)

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
alembic upgrade head
python scripts/seed_db.py
uvicorn backend.main:app --host 0.0.0.0 --port 9030 --reload
```

### Importação da Planilha Original via CLI

```bash
python scripts/import_planilha.py --arquivo "CONTROLE EMPRESAS.xlsx" --mes 12 --ano 2026
```

---

## Testes Automatizados

```bash
.venv\Scripts\python.exe -m pytest -v
```
