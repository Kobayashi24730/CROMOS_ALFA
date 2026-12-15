-- ============================================================================
-- CROMOS_ALFA - MODELO COMPLETO DO BANCO (schema public)
-- PostgreSQL 15+ (Supabase hospedado ou PostgreSQL local)
--
-- Gerado a partir do pg_dump do banco hospedado, so com o schema "public".
-- Pode ser executado do zero e tambem varias vezes (IF NOT EXISTS).
--
-- Rodar:  psql "$DATABASE_URL" -f schema.sql
--
-- Diagrama de relacoes:
--
--   usuarios 1──N sessoes 1──N mensagens
--   usuarios 1──1 config_usuario ──N:1──> sessoes (sessao_padrao_id)
--   usuarios 1──N palavras_aprendidas
--   (independentes) acoes, memorias_aprendizado, eventos_execucao, config_sistema
-- ============================================================================

-- gen_random_uuid() ja e nativo no PostgreSQL 13+. Em versoes antigas, descomente:
-- CREATE EXTENSION IF NOT EXISTS pgcrypto;


-- ----------------------------------------------------------------------------
-- 1. usuarios  (quem usa o assistente; role define permissoes)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.usuarios (
    id          uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    nome        text        NOT NULL,
    role        text        NOT NULL DEFAULT 'user',
    ativo       boolean     NOT NULL DEFAULT true,
    criado_em   timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT usuarios_role_check CHECK (role IN ('admin', 'user'))
);


-- ----------------------------------------------------------------------------
-- 2. sessoes  (cada conversa)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.sessoes (
    id             uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    titulo         text,
    criado_em      timestamptz DEFAULT now(),
    usuario_id     uuid        REFERENCES public.usuarios(id) ON DELETE SET NULL,
    atualizado_em  timestamptz NOT NULL DEFAULT now()
);


-- ----------------------------------------------------------------------------
-- 3. mensagens  (historico de cada sessao)
--    role: 'user' | 'assistant' | 'system'   origem: 'texto' | 'voz'
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.mensagens (
    id         bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    sessao_id  uuid        NOT NULL REFERENCES public.sessoes(id) ON DELETE CASCADE,
    role       text        NOT NULL,
    conteudo   text        NOT NULL,
    origem     text        DEFAULT 'texto',
    criado_em  timestamptz DEFAULT now()
);


-- ----------------------------------------------------------------------------
-- 4. acoes  (o "cofre" de comandos que o assistente pode executar)
--    tipo_acao: exec_app | abrir_url | comando_sistema
--    gatilho e UNICO (necessario para o INSERT ... ON CONFLICT (gatilho))
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.acoes (
    id                  bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    gatilho             text        NOT NULL,
    palavras_chave      text[]      NOT NULL DEFAULT '{}',
    tipo_acao           text        NOT NULL,
    alvo                text        NOT NULL,
    requer_confirmacao  boolean     NOT NULL DEFAULT false,
    permitido_user      boolean     NOT NULL DEFAULT true,
    ativo               boolean     NOT NULL DEFAULT true,
    criado_em           timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT acoes_gatilho_key     UNIQUE (gatilho),
    CONSTRAINT acoes_tipo_acao_check CHECK (tipo_acao IN ('exec_app', 'abrir_url', 'comando_sistema'))
);


-- ----------------------------------------------------------------------------
-- 5. palavras_aprendidas  (vocabulario do usuario -> significado)
--    UNIQUE (usuario_id, termo): o ON CONFLICT do C++ depende dela.
--    Obs.: no PostgreSQL, usuario_id NULL nunca "conflita" (NULL <> NULL).
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.palavras_aprendidas (
    id           bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    usuario_id   uuid        REFERENCES public.usuarios(id) ON DELETE CASCADE,
    termo        text        NOT NULL,
    significado  text        NOT NULL,
    variacoes    text[]      NOT NULL DEFAULT '{}',
    vezes_vista  integer     NOT NULL DEFAULT 1,
    ativo        boolean     NOT NULL DEFAULT true,
    atualizado_em timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_palavras_usuario_termo UNIQUE (usuario_id, termo)
);


-- ----------------------------------------------------------------------------
-- 6. memorias_aprendizado  (fatos que o assistente lembra)
--    UNIQUE (tipo, chave_ou_resumo): o ON CONFLICT do memoria.cpp depende dele.
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.memorias_aprendizado (
    id               bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tipo             text        NOT NULL,
    chave_ou_resumo  text        NOT NULL,
    conteudo         text        NOT NULL,
    importancia      integer     DEFAULT 3,
    ativo            boolean     DEFAULT true,
    atualizado_em    timestamptz DEFAULT now()
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_memorias_tipo_chave
    ON public.memorias_aprendizado (tipo, chave_ou_resumo);


-- ----------------------------------------------------------------------------
-- 7. eventos_execucao  (log: entrada, resposta, acao disparada, feedback)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.eventos_execucao (
    id                bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    entrada_usuario   text        NOT NULL,
    resposta_ia       text,
    acao_disparada    text,
    sucesso           boolean     DEFAULT false,
    feedback_usuario  text,
    criado_em         timestamptz DEFAULT now()
);


-- ----------------------------------------------------------------------------
-- 8. config_usuario  (preferencias; 1 linha por usuario)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.config_usuario (
    usuario_id           uuid        PRIMARY KEY
                                     REFERENCES public.usuarios(id) ON DELETE CASCADE,
    tema_tui             text        NOT NULL DEFAULT 'padrao',
    aprender_automatico  boolean     NOT NULL DEFAULT true,
    confirmar_acoes      boolean     NOT NULL DEFAULT true,
    sessao_padrao_id     uuid        REFERENCES public.sessoes(id) ON DELETE SET NULL,
    atualizado_em        timestamptz NOT NULL DEFAULT now()
);


-- ----------------------------------------------------------------------------
-- 9. config_sistema  (chave/valor global; so admin altera)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.config_sistema (
    chave          text        PRIMARY KEY,
    valor          text        NOT NULL,
    atualizado_em  timestamptz NOT NULL DEFAULT now()
);


-- ============================================================================
-- OPCIONAL: indices para consultas frequentes (nao existem no banco hospedado)
-- ============================================================================
-- CREATE INDEX IF NOT EXISTS idx_mensagens_sessao  ON public.mensagens (sessao_id, criado_em);
-- CREATE INDEX IF NOT EXISTS idx_sessoes_usuario   ON public.sessoes (usuario_id, atualizado_em DESC);
-- CREATE INDEX IF NOT EXISTS idx_acoes_ativo       ON public.acoes (ativo) WHERE ativo;


-- ============================================================================
-- OPCIONAL (recomendado no Supabase): ligar RLS nas tabelas do app.
-- Sem policies, so conexoes diretas (usuario postgres) acessam os dados;
-- a API publica (anon key) fica bloqueada.
-- ============================================================================
-- ALTER TABLE public.usuarios             ENABLE ROW LEVEL SECURITY;
-- ALTER TABLE public.sessoes              ENABLE ROW LEVEL SECURITY;
-- ALTER TABLE public.mensagens            ENABLE ROW LEVEL SECURITY;
-- ALTER TABLE public.acoes                ENABLE ROW LEVEL SECURITY;
-- ALTER TABLE public.palavras_aprendidas  ENABLE ROW LEVEL SECURITY;
-- ALTER TABLE public.memorias_aprendizado ENABLE ROW LEVEL SECURITY;
-- ALTER TABLE public.eventos_execucao     ENABLE ROW LEVEL SECURITY;
-- ALTER TABLE public.config_usuario       ENABLE ROW LEVEL SECURITY;
-- ALTER TABLE public.config_sistema       ENABLE ROW LEVEL SECURITY;
