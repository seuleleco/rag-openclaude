import os
from typing import Any, Literal

import httpx
import psycopg
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.auth.providers.github import GitHubProvider
from pgvector import Vector
from pgvector.psycopg import register_vector_async
from psycopg.rows import dict_row

DATABASE_URL = os.environ["DATABASE_URL"]
EMBEDDING_MODEL = os.environ.get("EMBEDDING_MODEL") or "bge-m3"
GITHUB_LOGIN = os.environ["GITHUB_LOGIN"].strip().lower()

CHUNK_SIZE = 1800
CHUNK_STEP = 1600
EMBEDDING_DIM = 1024

auth = GitHubProvider(
    client_id=os.environ["GITHUB_CLIENT_ID"],
    client_secret=os.environ["GITHUB_CLIENT_SECRET"],
    base_url=os.environ["BASE_URL"],
)

mcp = FastMCP("rag-openclaude", auth=auth)


def _permitido(ctx) -> bool:
    if ctx.token is None:
        return False
    login = (ctx.token.claims or {}).get("login")
    return isinstance(login, str) and login.strip().lower() == GITHUB_LOGIN


def _normalizar_projeto(projeto: str) -> str:
    return projeto.strip().lower()


def _serializar(linha: dict[str, Any]) -> dict[str, Any]:
    item = dict(linha)
    item["atualizado_em"] = item["atualizado_em"].isoformat()
    return item


async def _conectar() -> psycopg.AsyncConnection:
    conn = await psycopg.AsyncConnection.connect(
        DATABASE_URL, row_factory=dict_row, autocommit=True
    )
    await register_vector_async(conn)
    return conn


async def _gerar_embeddings(textos: list[str]) -> list[list[float]]:
    if not textos:
        return []
    async with httpx.AsyncClient(timeout=60.0) as client:
        resposta = await client.post(
            "http://ollama:11434/v1/embeddings",
            json={"model": EMBEDDING_MODEL, "input": textos},
        )
        resposta.raise_for_status()
        dados = resposta.json().get("data", [])
    dados = sorted(dados, key=lambda item: item.get("index", 0))
    vetores = [item["embedding"][:EMBEDDING_DIM] for item in dados]
    if len(vetores) != len(textos) or any(
        len(vetor) != EMBEDDING_DIM for vetor in vetores
    ):
        raise ToolError("Resposta de embeddings inválida")
    return vetores


@mcp.tool(auth=_permitido)
async def salvar_documento(
    projeto: str,
    chave_logica: str,
    conteudo: str,
    tipo: Literal["arquivo", "resumo"] = "arquivo",
) -> dict[str, Any]:
    """Salva um documento na memória do projeto."""
    projeto = _normalizar_projeto(projeto)
    partes = [
        conteudo[inicio : inicio + CHUNK_SIZE]
        for inicio in range(0, len(conteudo), CHUNK_STEP)
    ]
    vetores = await _gerar_embeddings(partes)
    async with await _conectar() as conn:
        async with conn.transaction():
            await conn.execute(
                "DELETE FROM rag_chunks WHERE projeto = %s AND chave_logica = %s",
                (projeto, chave_logica),
            )
            if partes:
                async with conn.cursor() as cursor:
                    await cursor.executemany(
                        "INSERT INTO rag_chunks "
                        "(projeto, chave_logica, chunk_index, tipo, conteudo, embedding) "
                        "VALUES (%s, %s, %s, %s, %s, %s)",
                        [
                            (
                                projeto,
                                chave_logica,
                                indice,
                                tipo,
                                parte,
                                Vector(vetor),
                            )
                            for indice, (parte, vetor) in enumerate(
                                zip(partes, vetores)
                            )
                        ],
                    )
    return {"projeto": projeto, "chave_logica": chave_logica, "chunks": len(partes)}


@mcp.tool(auth=_permitido)
async def carregar_projeto(
    projeto: str,
    pergunta: str = "",
    limite: int = 8,
) -> dict[str, Any]:
    """Carrega o estado atual e os trechos relevantes do projeto."""
    projeto = _normalizar_projeto(projeto)
    vetor_pergunta = None
    if pergunta.strip():
        vetor_pergunta = (await _gerar_embeddings([pergunta]))[0]
    async with await _conectar() as conn:
        cursor_estado = await conn.execute(
            "SELECT chave_logica, chunk_index, tipo, conteudo, atualizado_em "
            "FROM rag_chunks WHERE projeto = %s AND tipo = 'resumo' "
            "ORDER BY chunk_index",
            (projeto,),
        )
        estado_atual = await cursor_estado.fetchall()
        if vetor_pergunta is not None:
            cursor_trechos = await conn.execute(
                "SELECT chave_logica, chunk_index, tipo, conteudo, atualizado_em "
                "FROM rag_chunks WHERE projeto = %s AND tipo = 'arquivo' "
                "ORDER BY embedding <=> %s LIMIT %s",
                (projeto, Vector(vetor_pergunta), limite),
            )
        else:
            cursor_trechos = await conn.execute(
                "SELECT chave_logica, chunk_index, tipo, conteudo, atualizado_em "
                "FROM rag_chunks WHERE projeto = %s AND tipo = 'arquivo' "
                "ORDER BY atualizado_em DESC, chave_logica, chunk_index LIMIT %s",
                (projeto, limite),
            )
        trechos = await cursor_trechos.fetchall()
    return {
        "projeto": projeto,
        "estado_atual": [_serializar(linha) for linha in estado_atual],
        "trechos": [_serializar(linha) for linha in trechos],
    }


@mcp.tool(auth=_permitido)
async def remover_documento(projeto: str, chave_logica: str) -> dict[str, Any]:
    """Remove um documento da memória do projeto."""
    projeto = _normalizar_projeto(projeto)
    async with await _conectar() as conn:
        cursor = await conn.execute(
            "DELETE FROM rag_chunks WHERE projeto = %s AND chave_logica = %s",
            (projeto, chave_logica),
        )
        removidos = cursor.rowcount
    return {
        "projeto": projeto,
        "chave_logica": chave_logica,
        "removidos": removidos,
    }


if __name__ == "__main__":
    mcp.run(transport="streamable-http", host="0.0.0.0", port=8000, path="/mcp")
