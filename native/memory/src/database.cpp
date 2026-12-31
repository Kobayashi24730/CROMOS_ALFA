#include "database.hpp"
#include "env_loader.hpp"
#include <cstdlib>
#include <memory>
#include <stdexcept>
#include <string>

//! ainda não e thread-safe com sicronização em std::mutex ou py::gil_scoped_release.


namespace {
    std::string resolverConnStringAmbiente() {
        cromo_term::env::localizarECarregarDotEnv();
        const std::string connUrl = cromo_term::env::ler_env_seguro("DATABASE_URL");
        if (connUrl.empty()) {
            throw std::runtime_error("DATABASE_URL não configurada no ambiente ou .env.");
        }
        return connUrl;
    }
} // namespace

Database::Database() : Database(resolverConnStringAmbiente()) {}

Database::Database(const std::string& connString) {
    conn = std::make_unique<pqxx::connection>(connString);

    if (!conn->is_open()) {
        throw std::runtime_error("Não foi possível conectar ao banco de dados.");
    }
}

pqxx::connection& Database::getConnection() {
    return *conn;
}

bool Database::isConnected() const {
    return conn && conn->is_open();
}

void criarTabelas(Database& db) {
    pqxx::work txn(db.getConnection());
    txn.exec(R"SQL(
        CREATE TABLE IF NOT EXISTS public.usuarios (
            id          uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
            nome        text        NOT NULL,
            role        text        NOT NULL DEFAULT 'user',
            ativo       boolean     NOT NULL DEFAULT true,
            criado_em   timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT usuarios_role_check CHECK (role IN ('admin', 'user'))
        );

        CREATE TABLE IF NOT EXISTS public.sessoes (
            id             uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
            titulo         text,
            criado_em      timestamptz DEFAULT now(),
            usuario_id     uuid        REFERENCES public.usuarios(id) ON DELETE SET NULL,
            atualizado_em  timestamptz NOT NULL DEFAULT now()
        );

        ALTER TABLE public.sessoes
            ADD COLUMN IF NOT EXISTS usuario_id uuid REFERENCES public.usuarios(id) ON DELETE SET NULL,
            ADD COLUMN IF NOT EXISTS atualizado_em timestamptz NOT NULL DEFAULT now();

        CREATE TABLE IF NOT EXISTS public.mensagens (
            id         bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            sessao_id  uuid        NOT NULL REFERENCES public.sessoes(id) ON DELETE CASCADE,
            role       text        NOT NULL,
            conteudo   text        NOT NULL,
            origem     text        DEFAULT 'texto',
            criado_em  timestamptz DEFAULT now()
        );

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

        CREATE TABLE IF NOT EXISTS public.palavras_aprendidas (
            id            bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            usuario_id    uuid        REFERENCES public.usuarios(id) ON DELETE CASCADE,
            termo         text        NOT NULL,
            significado   text        NOT NULL,
            variacoes     text[]      NOT NULL DEFAULT '{}',
            vezes_vista   integer     NOT NULL DEFAULT 1,
            ativo         boolean     NOT NULL DEFAULT true,
            atualizado_em timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_palavras_usuario_termo UNIQUE (usuario_id, termo)
        );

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

        CREATE TABLE IF NOT EXISTS public.eventos_execucao (
            id                bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            entrada_usuario   text        NOT NULL,
            resposta_ia       text,
            acao_disparada    text,
            sucesso           boolean     DEFAULT false,
            feedback_usuario  text,
            criado_em         timestamptz DEFAULT now()
        );

        CREATE TABLE IF NOT EXISTS public.config_usuario (
            usuario_id           uuid        PRIMARY KEY
                                             REFERENCES public.usuarios(id) ON DELETE CASCADE,
            tema_tui             text        NOT NULL DEFAULT 'padrao',
            aprender_automatico  boolean     NOT NULL DEFAULT true,
            confirmar_acoes      boolean     NOT NULL DEFAULT true,
            sessao_padrao_id     uuid        REFERENCES public.sessoes(id) ON DELETE SET NULL,
            atualizado_em        timestamptz NOT NULL DEFAULT now()
        );

        CREATE TABLE IF NOT EXISTS public.config_sistema (
            chave          text        PRIMARY KEY,
            valor          text        NOT NULL,
            atualizado_em  timestamptz NOT NULL DEFAULT now()
        );
    )SQL");

    txn.commit();
}

std::string Database::criarSessao() {
    pqxx::work txn(getConnection());
    pqxx::row row = txn.exec(
        "INSERT INTO public.sessoes DEFAULT VALUES RETURNING id::text"
    ).one_row();
    txn.commit();
    return row[0].as<std::string>();
}