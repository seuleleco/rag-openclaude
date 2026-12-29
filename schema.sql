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
