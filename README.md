# RAG MCP local com Docker / Local RAG MCP with Docker

- [Português](#português)
- [English](#english)

---

## Português

Servidor MCP remoto de memória persistente compartilhada entre OpenCode e Claude (claude.ai), rodando localmente em Docker atrás de um túnel ngrok com domínio fixo.

- FastMCP 3 com transporte Streamable HTTP em `/mcp`
- OAuth via GitHub (`GitHubProvider`), restrito ao login definido em `GITHUB_LOGIN`
- Neon Postgres com `pgvector`
- Embeddings locais via Ollama (modelo em `EMBEDDING_MODEL`, padrão `bge-m3`, vetores de 1024 dimensões)
- Serviços: `rag` (servidor, sem porta publicada no host), `ollama` (embeddings, com volume `ollama_data`), `ollama-init` (baixa o modelo na primeira subida) e `ngrok` (túnel HTTPS)
- Tokens OAuth persistidos no volume Docker `rag_data` (montado em `/data`, via `FASTMCP_HOME`)

### 1. Pré-requisitos

- Docker e Docker Compose
- Conta e projeto no Neon com a extensão `pgvector`
- Conta no ngrok com um domínio estático e o authtoken
- Uma OAuth App do GitHub

### 2. Neon

1. Crie um projeto no Neon em https://console.neon.tech.
2. Copie a connection string do banco (inclua `?sslmode=require`).
3. No SQL Editor do Neon, execute o conteúdo de `schema.sql`:

```sql
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS rag_chunks (
    id BIGSERIAL PRIMARY KEY,
    projeto TEXT NOT NULL,
    chave_logica TEXT NOT NULL,
    chunk_index INTEGER NOT NULL,
    tipo TEXT NOT NULL DEFAULT 'arquivo' CHECK (tipo IN ('arquivo', 'resumo')),
    conteudo TEXT NOT NULL,
    embedding vector(1024) NOT NULL,
    atualizado_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (projeto, chave_logica, chunk_index)
);
```

O `pgvector` já está disponível em todos os planos do Neon; `CREATE EXTENSION IF NOT EXISTS vector` só precisa ser executado uma vez por banco.

### 3. ngrok

1. Crie uma conta em https://dashboard.ngrok.com.
2. Copie o authtoken em https://dashboard.ngrok.com/get-started/your-authtoken.
3. Crie um domínio estático no dashboard do ngrok (Domains / Cloud Edge). No plano gratuito ele tem o formato `algo.ngrok-free.app` ou `algo.ngrok.app`.
4. No `.env`, use o mesmo host (sem `https://`) em `NGROK_DOMAIN` e a URL completa em `BASE_URL`:

```dotenv
NGROK_DOMAIN=seu-subdominio.ngrok-free.app
BASE_URL=https://seu-subdominio.ngrok-free.app
```

O container `ngrok` executa `ngrok http rag:8000 --url https://$NGROK_DOMAIN`, então o túnel aponta diretamente para o serviço `rag` na rede do Compose. A porta `8000` do servidor não é publicada no host.

### 4. OAuth App do GitHub

1. Acesse https://github.com/settings/developers e clique em **New OAuth App**.
2. Preencha:
   - **Application name**: nome à sua escolha
   - **Homepage URL**: `https://seu-subdominio.ngrok-free.app`
   - **Authorization callback URL**: `https://seu-subdominio.ngrok-free.app/auth/callback`
3. Crie a aplicação, copie o **Client ID** e gere um **Client Secret**.
4. Preencha no `.env`:
   - `GITHUB_CLIENT_ID`
   - `GITHUB_CLIENT_SECRET`
   - `GITHUB_LOGIN`: login do GitHub autorizado a usar as ferramentas (comparado sem diferenciar maiúsculas/minúsculas)

A URL de callback precisa ser exatamente `BASE_URL` + `/auth/callback`. Somente o usuário `GITHUB_LOGIN` enxerga e executa as ferramentas; outros usuários autenticados no GitHub recebem negação.

### 5. Configuração do `.env`

Copie o exemplo e preencha os valores:

```sh
cp .env.example .env
chmod 600 .env
```

Variáveis:

| Variável | Descrição |
| --- | --- |
| `DATABASE_URL` | Connection string do Neon |
| `EMBEDDING_MODEL` | Modelo de embeddings do Ollama (padrão `bge-m3`, 1024 dimensões) |
| `GITHUB_CLIENT_ID` | Client ID da OAuth App do GitHub |
| `GITHUB_CLIENT_SECRET` | Client Secret da OAuth App do GitHub |
| `GITHUB_LOGIN` | Login GitHub permitido |
| `BASE_URL` | URL pública HTTPS do ngrok, sem barra final |
| `NGROK_AUTHTOKEN` | Authtoken do ngrok |
| `NGROK_DOMAIN` | Domínio estático do ngrok, sem `https://` |

O `.env` está no `.gitignore` e no `.dockerignore`; ele é lido pelo Compose em tempo de execução e nunca entra na imagem.

### 6. Subir os containers

```sh
docker compose up -d --build
docker compose ps
docker compose logs -f ollama-init
docker compose logs -f rag
```

Na primeira subida, o `ollama-init` baixa o modelo definido em `EMBEDDING_MODEL` para o volume `ollama_data`; o `rag` só inicia depois que o download termina. As próximas subidas reaproveitam o modelo salvo no volume.

Verificações rápidas:

```sh
curl -i https://seu-subdominio.ngrok-free.app/mcp
```

Sem token, o endpoint deve responder `401` com metadados OAuth. O endpoint de descoberta também deve estar disponível:

```sh
curl -s https://seu-subdominio.ngrok-free.app/.well-known/oauth-protected-resource/mcp
```

Reinícios com `docker compose restart` ou `docker compose up -d` preservam os registros de clientes e tokens OAuth no volume `rag_data`. Se o `GITHUB_CLIENT_SECRET` for trocado, a chave de criptografia derivada muda e será necessário autenticar novamente.

### 7. OpenCode (`opencode.json`)

No OpenCode V2, adicione o servidor remoto em `opencode.json`:

```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "servers": {
      "rag": {
        "type": "remote",
        "url": "https://seu-subdominio.ngrok-free.app/mcp"
      }
    }
  }
}
```

Em versões anteriores do OpenCode (formato antigo), o servidor fica diretamente sob `mcp`:

```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "rag": {
      "type": "remote",
      "url": "https://seu-subdominio.ngrok-free.app/mcp"
    }
  }
}
```

Autentique com `/mcps` (selecione `rag`) ou:

```sh
opencode mcp auth rag
```

Conclua o consentimento do FastMCP e o login no GitHub com a conta `GITHUB_LOGIN`. As ferramentas aparecem como `rag_salvar_documento`, `rag_carregar_projeto` e `rag_remover_documento` (ou agrupadas em `tools.rag.*` com Code Mode).

### 8. Conector no claude.ai

1. Acesse https://claude.ai/customize/connectors.
2. Clique em **Add** / **Add custom connector**.
3. Informe a URL `https://seu-subdominio.ngrok-free.app/mcp`.
4. Mantenha o método de autenticação **OAuth** detectado pelo Claude (CIMD ou DCR são suportados pelo FastMCP).
5. Clique em **Add** e depois em **Connect**.
6. Aprove o consentimento do FastMCP no navegador e faça login no GitHub com a conta `GITHUB_LOGIN`.

No plano Free do Claude existe limite de um conector personalizado. O Claude acessa o servidor pela infraestrutura da Anthropic, por isso o túnel HTTPS público do ngrok é obrigatório.

### 9. Ferramentas MCP

Todas normalizam `projeto` com `strip().lower()` e exigem o login `GITHUB_LOGIN`.

#### `salvar_documento(projeto, chave_logica, conteudo, tipo="arquivo")`

- Divide `conteudo` em chunks de 1800 caracteres com passo de 1600 (`tipo` é `arquivo` ou `resumo`)
- Gera todos os embeddings no Ollama antes de abrir a transação (vetores de 1024 dimensões)
- Remove os chunks antigos de `(projeto, chave_logica)` e insere os novos em uma única transação

#### `carregar_projeto(projeto, pergunta="", limite=8)`

Retorna um objeto com:

- `estado_atual`: chunks de `tipo = 'resumo'`, ordenados por `chunk_index`
- `trechos`:
  - com `pergunta` preenchida: chunks de `tipo = 'arquivo'` mais próximos por distância de cosseno (`embedding <=> vetor_da_pergunta`), limitados por `limite`
  - sem `pergunta`: chunks de `tipo = 'arquivo'` mais recentes por `atualizado_em`, limitados por `limite`

#### `remover_documento(projeto, chave_logica)`

Remove todos os chunks do documento lógico informado.

### 10. Regra para o `AGENTS.md`

Adicione ao seu `AGENTS.md` (global ou do projeto), trocando `NOME_DO_PROJETO` pelo identificador do projeto:

```markdown
## Memória persistente (MCP rag)

- Ao iniciar uma sessão, carregue a memória do projeto com `carregar_projeto(projeto="NOME_DO_PROJETO")`.
- Ao concluir mudanças relevantes, grave automaticamente:
  - o estado atual com `salvar_documento(projeto="NOME_DO_PROJETO", chave_logica="estado-atual", conteudo="...", tipo="resumo")`;
  - cada arquivo alterado com `salvar_documento(projeto="NOME_DO_PROJETO", chave_logica="<caminho-relativo>", conteudo="<conteúdo completo>", tipo="arquivo")`.
- Ao apagar ou renomear um arquivo, remova o documento antigo com `remover_documento(projeto="NOME_DO_PROJETO", chave_logica="<caminho-antigo>")`.
- Nunca grave segredos (`.env`, chaves, tokens, credenciais), logs ou pastas geradas (`.git`, `node_modules`, `.venv`, `__pycache__`, `dist`, `build`, `coverage`).
```

### 11. Solução de problemas

- **Callback do GitHub com erro `redirect_uri_mismatch`**: a Authorization callback URL da OAuth App precisa ser exatamente `BASE_URL/auth/callback`.
- **`BASE_URL` divergente**: se trocar o domínio do ngrok, atualize `BASE_URL`, `NGROK_DOMAIN` e o callback da OAuth App.
- **Ferramentas não aparecem ou retornam acesso negado**: verifique se o login GitHub autenticado é o mesmo de `GITHUB_LOGIN`.
- **Túnel não sobe**: confira `NGROK_AUTHTOKEN`, `NGROK_DOMAIN` e os logs com `docker compose logs ngrok`.
- **Erro de dimensão no banco**: a tabela espera `vector(1024)`; confirme que o modelo em `EMBEDDING_MODEL` está baixado no Ollama (`docker compose exec ollama ollama list`) e gera pelo menos 1024 dimensões (o servidor trunca para 1024).
- **Necessidade de novo login**: remova o volume com `docker compose down -v` (isso apaga os tokens OAuth persistidos) e autentique novamente.

---

## English

Remote MCP server for persistent memory shared between OpenCode and Claude (claude.ai), running locally in Docker behind an ngrok tunnel with a fixed domain.

- FastMCP 3 with Streamable HTTP transport at `/mcp`
- OAuth via GitHub (`GitHubProvider`), restricted to the login defined in `GITHUB_LOGIN`
- Neon Postgres with `pgvector`
- Local embeddings via Ollama (model in `EMBEDDING_MODEL`, default `bge-m3`, 1024-dimensional vectors)
- Services: `rag` (server, no port published on the host), `ollama` (embeddings, with volume `ollama_data`), `ollama-init` (downloads the model on first start) and `ngrok` (HTTPS tunnel)
- OAuth tokens persisted in Docker volume `rag_data` (mounted at `/data`, via `FASTMCP_HOME`)

### 1. Prerequisites

- Docker and Docker Compose
- Neon account and project with the `pgvector` extension
- ngrok account with a static domain and the authtoken
- A GitHub OAuth App

### 2. Neon

1. Create a project on Neon at https://console.neon.tech.
2. Copy the database connection string (include `?sslmode=require`).
3. In the Neon SQL Editor, run the contents of `schema.sql`:

```sql
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS rag_chunks (
    id BIGSERIAL PRIMARY KEY,
    projeto TEXT NOT NULL,
    chave_logica TEXT NOT NULL,
    chunk_index INTEGER NOT NULL,
    tipo TEXT NOT NULL DEFAULT 'arquivo' CHECK (tipo IN ('arquivo', 'resumo')),
    conteudo TEXT NOT NULL,
    embedding vector(1024) NOT NULL,
    atualizado_em TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (projeto, chave_logica, chunk_index)
);
```

`pgvector` is already available on all Neon plans; `CREATE EXTENSION IF NOT EXISTS vector` only needs to be run once per database.

### 3. ngrok

1. Create an account at https://dashboard.ngrok.com.
2. Copy the authtoken from https://dashboard.ngrok.com/get-started/your-authtoken.
3. Create a static domain in the ngrok dashboard (Domains / Cloud Edge). On the free plan it has the form `something.ngrok-free.app` or `something.ngrok.app`.
4. In `.env`, use the same host (without `https://`) in `NGROK_DOMAIN` and the full URL in `BASE_URL`:

```dotenv
NGROK_DOMAIN=your-subdomain.ngrok-free.app
BASE_URL=https://your-subdomain.ngrok-free.app
```

The `ngrok` container runs `ngrok http rag:8000 --url https://$NGROK_DOMAIN`, so the tunnel points directly to the `rag` service on the Compose network. Port `8000` of the server is not published on the host.

### 4. GitHub OAuth App

1. Go to https://github.com/settings/developers and click **New OAuth App**.
2. Fill in:
   - **Application name**: a name of your choice
   - **Homepage URL**: `https://your-subdomain.ngrok-free.app`
   - **Authorization callback URL**: `https://your-subdomain.ngrok-free.app/auth/callback`
3. Create the application, copy the **Client ID** and generate a **Client Secret**.
4. Fill in `.env`:
   - `GITHUB_CLIENT_ID`
   - `GITHUB_CLIENT_SECRET`
   - `GITHUB_LOGIN`: GitHub login authorized to use the tools (compared case-insensitively)

The callback URL must be exactly `BASE_URL` + `/auth/callback`. Only the `GITHUB_LOGIN` user can see and run the tools; other GitHub-authenticated users are denied.

### 5. `.env` configuration

Copy the example and fill in the values:

```sh
cp .env.example .env
chmod 600 .env
```

Variables:

| Variable | Description |
| --- | --- |
| `DATABASE_URL` | Neon connection string |
| `EMBEDDING_MODEL` | Ollama embedding model (default `bge-m3`, 1024 dimensions) |
| `GITHUB_CLIENT_ID` | Client ID of the GitHub OAuth App |
| `GITHUB_CLIENT_SECRET` | Client Secret of the GitHub OAuth App |
| `GITHUB_LOGIN` | Allowed GitHub login |
| `BASE_URL` | Public HTTPS ngrok URL, without trailing slash |
| `NGROK_AUTHTOKEN` | ngrok authtoken |
| `NGROK_DOMAIN` | ngrok static domain, without `https://` |

`.env` is in `.gitignore` and `.dockerignore`; it is read by Compose at runtime and never enters the image.

### 6. Starting the containers

```sh
docker compose up -d --build
docker compose ps
docker compose logs -f ollama-init
docker compose logs -f rag
```

On first start, `ollama-init` downloads the model defined in `EMBEDDING_MODEL` to the `ollama_data` volume; `rag` only starts after the download finishes. Subsequent starts reuse the model saved in the volume.

Quick checks:

```sh
curl -i https://your-subdomain.ngrok-free.app/mcp
```

Without a token, the endpoint should respond `401` with OAuth metadata. The discovery endpoint should also be available:

```sh
curl -s https://your-subdomain.ngrok-free.app/.well-known/oauth-protected-resource/mcp
```

Restarts with `docker compose restart` or `docker compose up -d` preserve client registrations and OAuth tokens in the `rag_data` volume. If `GITHUB_CLIENT_SECRET` is changed, the derived encryption key changes and you will need to authenticate again.

### 7. OpenCode (`opencode.json`)

In OpenCode V2, add the remote server to `opencode.json`:

```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "servers": {
      "rag": {
        "type": "remote",
        "url": "https://your-subdomain.ngrok-free.app/mcp"
      }
    }
  }
}
```

In older OpenCode versions (legacy format), the server sits directly under `mcp`:

```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "rag": {
      "type": "remote",
      "url": "https://your-subdomain.ngrok-free.app/mcp"
    }
  }
}
```

Authenticate with `/mcps` (select `rag`) or:

```sh
opencode mcp auth rag
```

Complete the FastMCP consent and the GitHub login with the `GITHUB_LOGIN` account. The tools appear as `rag_salvar_documento`, `rag_carregar_projeto` and `rag_remover_documento` (or grouped under `tools.rag.*` with Code Mode).

### 8. Claude connector (claude.ai)

1. Go to https://claude.ai/customize/connectors.
2. Click **Add** / **Add custom connector**.
3. Enter the URL `https://your-subdomain.ngrok-free.app/mcp`.
4. Keep the **OAuth** authentication method detected by Claude (CIMD and DCR are supported by FastMCP).
5. Click **Add** and then **Connect**.
6. Approve the FastMCP consent in the browser and sign in to GitHub with the `GITHUB_LOGIN` account.

The Claude Free plan allows only one custom connector. Claude accesses the server through Anthropic's infrastructure, so a public HTTPS ngrok tunnel is required.

### 9. MCP tools

All tools normalize `projeto` with `strip().lower()` and require the `GITHUB_LOGIN` login.

#### `salvar_documento(projeto, chave_logica, conteudo, tipo="arquivo")`

- Splits `conteudo` into 1800-character chunks with a 1600-character step (`tipo` is `arquivo` or `resumo`)
- Generates all embeddings on Ollama before opening the transaction (1024-dimensional vectors)
- Removes the old chunks for `(projeto, chave_logica)` and inserts the new ones in a single transaction

#### `carregar_projeto(projeto, pergunta="", limite=8)`

Returns an object with:

- `estado_atual`: chunks with `tipo = 'resumo'`, ordered by `chunk_index`
- `trechos`:
  - with `pergunta` filled in: chunks with `tipo = 'arquivo'` closest by cosine distance (`embedding <=> vetor_da_pergunta`), limited by `limite`
  - without `pergunta`: most recent chunks with `tipo = 'arquivo'` by `atualizado_em`, limited by `limite`

#### `remover_documento(projeto, chave_logica)`

Removes all chunks of the given logical document.

### 10. Rule for `AGENTS.md`

Add to your `AGENTS.md` (global or project), replacing `NOME_DO_PROJETO` with the project identifier:

```markdown
## Memória persistente (MCP rag)

- Ao iniciar uma sessão, carregue a memória do projeto com `carregar_projeto(projeto="NOME_DO_PROJETO")`.
- Ao concluir mudanças relevantes, grave automaticamente:
  - o estado atual com `salvar_documento(projeto="NOME_DO_PROJETO", chave_logica="estado-atual", conteudo="...", tipo="resumo")`;
  - cada arquivo alterado com `salvar_documento(projeto="NOME_DO_PROJETO", chave_logica="<caminho-relativo>", conteudo="<conteúdo completo>", tipo="arquivo")`.
- Ao apagar ou renomear um arquivo, remova o documento antigo com `remover_documento(projeto="NOME_DO_PROJETO", chave_logica="<caminho-antigo>")`.
- Nunca grave segredos (`.env`, chaves, tokens, credenciais), logs ou pastas geradas (`.git`, `node_modules`, `.venv`, `__pycache__`, `dist`, `build`, `coverage`).
```

### 11. Troubleshooting

- **GitHub callback error `redirect_uri_mismatch`**: the OAuth App's Authorization callback URL must be exactly `BASE_URL/auth/callback`.
- **`BASE_URL` mismatch**: if you change the ngrok domain, update `BASE_URL`, `NGROK_DOMAIN` and the OAuth App callback.
- **Tools do not appear or return access denied**: check that the authenticated GitHub login matches `GITHUB_LOGIN`.
- **Tunnel does not start**: check `NGROK_AUTHTOKEN`, `NGROK_DOMAIN` and the logs with `docker compose logs ngrok`.
- **Database dimension error**: the table expects `vector(1024)`; confirm that the model in `EMBEDDING_MODEL` is downloaded on Ollama (`docker compose exec ollama ollama list`) and produces at least 1024 dimensions (the server truncates to 1024).
- **Need to log in again**: remove the volume with `docker compose down -v` (this deletes the persisted OAuth tokens) and authenticate again.
