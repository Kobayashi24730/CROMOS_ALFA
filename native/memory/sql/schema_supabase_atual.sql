--
-- PostgreSQL database dump
--

\restrict mGBni5CRecmtIcNLPpFVAn5LvQnebar59DpuSHLfNgzrWAs2vd68CDWNQnSGimY

-- Dumped from database version 17.12
-- Dumped by pg_dump version 19.0

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET transaction_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

--
-- Name: public; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA public;


--
-- Name: SCHEMA public; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON SCHEMA public IS 'standard public schema';


SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: acoes; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.acoes (
    id bigint NOT NULL,
    gatilho text NOT NULL,
    palavras_chave text[] DEFAULT '{}'::text[] NOT NULL,
    tipo_acao text NOT NULL,
    alvo text NOT NULL,
    requer_confirmacao boolean DEFAULT false NOT NULL,
    ativo boolean DEFAULT true NOT NULL,
    criado_em timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT acoes_tipo_acao_check CHECK ((tipo_acao = ANY (ARRAY['exec_app'::text, 'abrir_url'::text, 'comando_sistema'::text])))
);


--
-- Name: acoes_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.acoes_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: acoes_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.acoes_id_seq OWNED BY public.acoes.id;


--
-- Name: config_sistema; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.config_sistema (
    chave text NOT NULL,
    valor text NOT NULL,
    atualizado_em timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: eventos_execucao; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.eventos_execucao (
    id bigint NOT NULL,
    entrada_usuario text NOT NULL,
    resposta_ia text,
    acao_disparada text,
    sucesso boolean DEFAULT false,
    feedback_usuario text,
    criado_em timestamp with time zone DEFAULT now(),
    sessao_id uuid,
    ferramenta text,
    argumentos_json jsonb,
    resultado_json jsonb
);


--
-- Name: eventos_execucao_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.eventos_execucao ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.eventos_execucao_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: memorias_aprendizado; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.memorias_aprendizado (
    id bigint NOT NULL,
    tipo text NOT NULL,
    chave_ou_resumo text NOT NULL,
    conteudo text NOT NULL,
    importancia integer DEFAULT 3,
    ativo boolean DEFAULT true,
    atualizado_em timestamp with time zone DEFAULT now()
);


--
-- Name: memorias_aprendizado_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.memorias_aprendizado ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.memorias_aprendizado_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: mensagens; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.mensagens (
    id bigint NOT NULL,
    sessao_id uuid NOT NULL,
    role text NOT NULL,
    conteudo text NOT NULL,
    origem text DEFAULT 'texto'::text,
    criado_em timestamp with time zone DEFAULT now()
);


--
-- Name: mensagens_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

ALTER TABLE public.mensagens ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.mensagens_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);


--
-- Name: palavras_aprendidas; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.palavras_aprendidas (
    id bigint NOT NULL,
    termo text NOT NULL,
    significado text NOT NULL,
    variacoes text[] DEFAULT '{}'::text[] NOT NULL,
    vezes_vista integer DEFAULT 1 NOT NULL,
    ativo boolean DEFAULT true NOT NULL,
    atualizado_em timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: palavras_aprendidas_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.palavras_aprendidas_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: palavras_aprendidas_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.palavras_aprendidas_id_seq OWNED BY public.palavras_aprendidas.id;


--
-- Name: sessoes; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.sessoes (
    id uuid DEFAULT gen_random_uuid() NOT NULL,
    titulo text,
    criado_em timestamp with time zone DEFAULT now(),
    atualizado_em timestamp with time zone DEFAULT now() NOT NULL
);


--
-- Name: acoes id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.acoes ALTER COLUMN id SET DEFAULT nextval('public.acoes_id_seq'::regclass);


--
-- Name: palavras_aprendidas id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.palavras_aprendidas ALTER COLUMN id SET DEFAULT nextval('public.palavras_aprendidas_id_seq'::regclass);


--
-- Name: acoes acoes_gatilho_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.acoes
    ADD CONSTRAINT acoes_gatilho_key UNIQUE (gatilho);


--
-- Name: acoes acoes_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.acoes
    ADD CONSTRAINT acoes_pkey PRIMARY KEY (id);


--
-- Name: config_sistema config_sistema_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.config_sistema
    ADD CONSTRAINT config_sistema_pkey PRIMARY KEY (chave);


--
-- Name: eventos_execucao eventos_execucao_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.eventos_execucao
    ADD CONSTRAINT eventos_execucao_pkey PRIMARY KEY (id);


--
-- Name: memorias_aprendizado memorias_aprendizado_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.memorias_aprendizado
    ADD CONSTRAINT memorias_aprendizado_pkey PRIMARY KEY (id);


--
-- Name: mensagens mensagens_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mensagens
    ADD CONSTRAINT mensagens_pkey PRIMARY KEY (id);


--
-- Name: palavras_aprendidas palavras_aprendidas_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.palavras_aprendidas
    ADD CONSTRAINT palavras_aprendidas_pkey PRIMARY KEY (id);


--
-- Name: sessoes sessoes_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.sessoes
    ADD CONSTRAINT sessoes_pkey PRIMARY KEY (id);


--
-- Name: palavras_aprendidas uq_palavras_termo; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.palavras_aprendidas
    ADD CONSTRAINT uq_palavras_termo UNIQUE (termo);


--
-- Name: idx_acoes_ativo; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_acoes_ativo ON public.acoes USING btree (ativo) WHERE ativo;


--
-- Name: idx_eventos_sessao_criado; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_eventos_sessao_criado ON public.eventos_execucao USING btree (sessao_id, criado_em DESC);


--
-- Name: idx_mensagens_sessao; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_mensagens_sessao ON public.mensagens USING btree (sessao_id, criado_em);


--
-- Name: idx_sessoes_atualizado; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_sessoes_atualizado ON public.sessoes USING btree (atualizado_em DESC);


--
-- Name: uq_memorias_tipo_chave; Type: INDEX; Schema: public; Owner: -
--

CREATE UNIQUE INDEX uq_memorias_tipo_chave ON public.memorias_aprendizado USING btree (tipo, chave_ou_resumo);


--
-- Name: eventos_execucao eventos_execucao_sessao_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.eventos_execucao
    ADD CONSTRAINT eventos_execucao_sessao_id_fkey FOREIGN KEY (sessao_id) REFERENCES public.sessoes(id) ON DELETE SET NULL;


--
-- Name: mensagens mensagens_sessao_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.mensagens
    ADD CONSTRAINT mensagens_sessao_id_fkey FOREIGN KEY (sessao_id) REFERENCES public.sessoes(id) ON DELETE CASCADE;


--
-- Name: acoes; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.acoes ENABLE ROW LEVEL SECURITY;

--
-- Name: config_sistema; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.config_sistema ENABLE ROW LEVEL SECURITY;

--
-- Name: eventos_execucao; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.eventos_execucao ENABLE ROW LEVEL SECURITY;

--
-- Name: memorias_aprendizado; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.memorias_aprendizado ENABLE ROW LEVEL SECURITY;

--
-- Name: mensagens; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.mensagens ENABLE ROW LEVEL SECURITY;

--
-- Name: palavras_aprendidas; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.palavras_aprendidas ENABLE ROW LEVEL SECURITY;

--
-- Name: sessoes; Type: ROW SECURITY; Schema: public; Owner: -
--

ALTER TABLE public.sessoes ENABLE ROW LEVEL SECURITY;

--
-- PostgreSQL database dump complete
--

\unrestrict mGBni5CRecmtIcNLPpFVAn5LvQnebar59DpuSHLfNgzrWAs2vd68CDWNQnSGimY

