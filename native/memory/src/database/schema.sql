-- ================================================================================
-- CROMOS_ALFA - ESTRUTURA ATUAL DO BANCO (SUPABASE / SCHEMA: public)
-- Tabelas: 9 | Colunas: 56
-- ================================================================================

-- --------------------------------------------------------------------------------
-- 1. public.acoes
-- --------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.acoes (
    id bigint NOT NULL DEFAULT nextval('acoes_id_seq'::regclass),
    gatilho text NOT NULL,
    palavras_chave ARRAY NOT NULL DEFAULT '{}'::text[],
    tipo_acao text NOT NULL, -- CHECK: 'exec_app', 'abrir_url', 'comando_sistema'
    alvo text NOT NULL,
    requer_confirmacao boolean NOT NULL DEFAULT false,
    permitido_user boolean NOT NULL DEFAULT true,
    ativo boolean NOT NULL DEFAULT true,
    criado_em timestamp with time zone NOT NULL DEFAULT now()
);

-- --------------------------------------------------------------------------------
-- 2. public.config_sistema
-- --------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.config_sistema (
    chave text NOT NULL,
    valor text NOT NULL,
    atualizado_em timestamp with time zone NOT NULL DEFAULT now()
);

-- --------------------------------------------------------------------------------
-- 3. public.config_usuario
-- --------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.config_usuario (
    usuario_id uuid NOT NULL,
    tema_tui text NOT NULL DEFAULT 'padrao'::text,
    aprender_automatico boolean NOT NULL DEFAULT true,
    confirmar_acoes boolean NOT NULL DEFAULT true,
    sessao_padrao_id uuid,
    atualizado_em timestamp with time zone NOT NULL DEFAULT now()
);

-- --------------------------------------------------------------------------------
-- 4. public.eventos_execucao
-- --------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.eventos_execucao (
    id bigint NOT NULL,
    entrada_usuario text NOT NULL,
    resposta_ia text,
    acao_disparada text,
    sucesso boolean DEFAULT false,
    feedback_usuario text,
    criado_em timestamp with time zone DEFAULT now()
);

-- --------------------------------------------------------------------------------
-- 5. public.memorias_aprendizado
-- --------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.memorias_aprendizado (
    id bigint NOT NULL,
    tipo text NOT NULL,
    chave_ou_resumo text NOT NULL,
    conteudo text NOT NULL,
    importancia integer DEFAULT 3,
    ativo boolean DEFAULT true,
    atualizado_em timestamp with time zone DEFAULT now()
);

-- --------------------------------------------------------------------------------
-- 6. public.mensagens
-- --------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.mensagens (
    id bigint NOT NULL,
    sessao_id uuid NOT NULL,
    role text NOT NULL,
    conteudo text NOT NULL,
    origem text DEFAULT 'texto'::text,
    criado_em timestamp with time zone DEFAULT now()
);

-- --------------------------------------------------------------------------------
-- 7. public.palavras_aprendidas
-- --------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.palavras_aprendidas (
    id bigint NOT NULL DEFAULT nextval('palavras_aprendidas_id_seq'::regclass),
    usuario_id uuid,
    termo text NOT NULL,
    significado text NOT NULL,
    variacoes ARRAY NOT NULL DEFAULT '{}'::text[],
    vezes_vista integer NOT NULL DEFAULT 1,
    ativo boolean NOT NULL DEFAULT true,
    atualizado_em timestamp with time zone NOT NULL DEFAULT now()
);

-- --------------------------------------------------------------------------------
-- 8. public.sessoes
-- --------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.sessoes (
    id uuid NOT NULL DEFAULT gen_random_uuid(),
    titulo text,
    criado_em timestamp with time zone DEFAULT now(),
    usuario_id uuid,
    atualizado_em timestamp with time zone NOT NULL DEFAULT now()
);

-- --------------------------------------------------------------------------------
-- 9. public.usuarios
-- --------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.usuarios (
    id uuid NOT NULL DEFAULT gen_random_uuid(),
    nome text NOT NULL,
    role text NOT NULL DEFAULT 'user'::text,
    ativo boolean NOT NULL DEFAULT true,
    criado_em timestamp with time zone NOT NULL DEFAULT now()
);

-- ================================================================================
-- OBSERVACOES / ALTERACOES MANUAIS
-- - acoes.tipo_acao: restricao CHECK aceita apenas 'exec_app', 'abrir_url' e 'comando_sistema'.
-- - (Adicione aqui comentarios sobre qualquer alteracao feita no banco.)
-- ================================================================================