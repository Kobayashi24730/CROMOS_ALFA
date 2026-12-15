#include "sessoes_config.hpp"
#include <pqxx/pqxx>

SessoesConfigRepository::SessoesConfigRepository(Database& database) : db(database) {}

std::string SessoesConfigRepository::criarSessao(
    const std::string& titulo,
    const std::optional<std::string>& usuario_id
) {
    pqxx::work txn(db.getConnection());
    pqxx::row row;

    if (usuario_id.has_value() && !usuario_id->empty()) {
        row = txn.exec(
            "INSERT INTO sessoes (titulo, usuario_id) "
            "VALUES ($1, $2::uuid) "
            "RETURNING id::text",
            pqxx::params{titulo, *usuario_id}
        ).one_row();
    } else {
            row = txn.exec(
            "INSERT INTO sessoes (titulo) "
            "VALUES ($1) "
            "RETURNING id::text",
            pqxx::params{titulo}
        ).one_row();
    }

    txn.commit();
    return row[0].as<std::string>();
}

std::vector<SessaoInfo> SessoesConfigRepository::listarSessoes(
    const std::optional<std::string>& usuario_id,
    int limite
) {
    pqxx::work txn(db.getConnection());
    pqxx::result res;

    if (usuario_id.has_value() && !usuario_id->empty()) {
        res = txn.exec(
            "SELECT id::text, usuario_id::text, COALESCE(titulo, 'Sem titulo'), atualizado_em::text "
            "FROM sessoes "
            "WHERE usuario_id = $1::uuid "
            "ORDER BY atualizado_em DESC, criado_em DESC "
            "LIMIT $2",
            pqxx::params{*usuario_id, limite}
        );
    } else {
        res = txn.exec(
            "SELECT id::text, usuario_id::text, COALESCE(titulo, 'Sem titulo'), atualizado_em::text "
            "FROM sessoes "
            "ORDER BY atualizado_em DESC, criado_em DESC "
            "LIMIT $1",
            pqxx::params{limite}
        );
    }

    std::vector<SessaoInfo> out;
    out.reserve(res.size());
    for (const auto& row : res) {
        SessaoInfo s;
        s.id = row[0].as<std::string>();
        if (!row[1].is_null()) {
            s.usuario_id = row[1].as<std::string>();
        }
        s.titulo = row[2].as<std::string>();
        s.atualizado_em = row[3].as<std::string>();
        out.push_back(std::move(s));
    }

    txn.commit();
    return out;
}

void SessoesConfigRepository::tocarSessao(const std::string& sessao_id) {
    pqxx::work txn(db.getConnection());
    txn.exec(
        "UPDATE sessoes SET atualizado_em = NOW() WHERE id = $1::uuid",
        pqxx::params{sessao_id}
    );

    txn.commit();
}

ConfigUsuario SessoesConfigRepository::obterConfigUsuario(const std::string& usuario_id) {
    pqxx::work txn(db.getConnection());
    auto res = txn.exec(
        "SELECT usuario_id::text, tema_tui, aprender_automatico, confirmar_acoes, sessao_padrao_id::text "
        "FROM config_usuario "
        "WHERE usuario_id = $1::uuid",
        pqxx::params{usuario_id}
    );

    if (res.empty()) {
        txn.exec(
            "INSERT INTO config_usuario (usuario_id) VALUES ($1::uuid) ON CONFLICT DO NOTHING",
            pqxx::params{usuario_id}
        );
        res = txn.exec(
            "SELECT usuario_id::text, tema_tui, aprender_automatico, confirmar_acoes, sessao_padrao_id::text "
            "FROM config_usuario "
            "WHERE usuario_id = $1::uuid",
            pqxx::params{usuario_id}
        );
    }

    const auto& row = res.one_row();
    ConfigUsuario cfg;

    cfg.usuario_id = row[0].as<std::string>();
    cfg.tema_tui = row[1].as<std::string>();
    cfg.aprender_automatico = row[2].as<bool>();
    cfg.confirmar_acoes = row[3].as<bool>();
    if (!row[4].is_null()){
        cfg.sessao_padrao_id = row[4].as<std::string>();
    }

    txn.commit();
    return cfg;
}

void SessoesConfigRepository::salvarConfigUsuario(const ConfigUsuario& cfg) {
    pqxx::work txn(db.getConnection());
    if (cfg.sessao_padrao_id.has_value() && !cfg.sessao_padrao_id->empty()) {
        txn.exec(
            "INSERT INTO config_usuario (usuario_id, tema_tui, aprender_automatico, confirmar_acoes, sessao_padrao_id, atualizado_em) "
            "VALUES ($1::uuid, $2, $3, $4, $5::uuid, NOW()) "
            "ON CONFLICT (usuario_id) DO UPDATE SET "
            "  tema_tui = EXCLUDED.tema_tui, "
            "  aprender_automatico = EXCLUDED.aprender_automatico, "
            "  confirmar_acoes = EXCLUDED.confirmar_acoes, "
            "  sessao_padrao_id = EXCLUDED.sessao_padrao_id, "
            "  atualizado_em = NOW()",
            pqxx::params{cfg.usuario_id, cfg.tema_tui, cfg.aprender_automatico, cfg.confirmar_acoes, *cfg.sessao_padrao_id}
        );
    } else {
        txn.exec(
            "INSERT INTO config_usuario (usuario_id, tema_tui, aprender_automatico, confirmar_acoes, sessao_padrao_id, atualizado_em) "
            "VALUES ($1::uuid, $2, $3, $4, NULL, NOW()) "
            "ON CONFLICT (usuario_id) DO UPDATE SET "
            "  tema_tui = EXCLUDED.tema_tui, "
            "  aprender_automatico = EXCLUDED.aprender_automatico, "
            "  confirmar_acoes = EXCLUDED.confirmar_acoes, "
            "  sessao_padrao_id = NULL, "
            "  atualizado_em = NOW()",
            pqxx::params{cfg.usuario_id, cfg.tema_tui, cfg.aprender_automatico, cfg.confirmar_acoes}
        );
    }
    txn.commit();
}

std::string SessoesConfigRepository::obterConfigSistema(
    const std::string& chave,
    const std::string& padrao
) {
    pqxx::work txn(db.getConnection());
    auto res = txn.exec(
        "SELECT valor FROM config_sistema WHERE chave = $1",
        pqxx::params{chave}
    );
    if (res.empty()) return padrao;
    return res[0][0].as<std::string>();
}

void SessoesConfigRepository::definirConfigSistema(
    const std::string& chave,
    const std::string& valor,
    const std::string& ator_role
) {
    if (ator_role != "admin") {
        throw std::runtime_error("Apenas administradores podem alterar config_sistema.");
    }
    pqxx::work txn(db.getConnection());
    txn.exec(
        "INSERT INTO config_sistema (chave, valor, atualizado_em) "
        "VALUES ($1, $2, NOW()) "
        "ON CONFLICT (chave) DO UPDATE SET "
        "  valor = EXCLUDED.valor, "
        "  atualizado_em = NOW()",
        pqxx::params{chave, valor}
    );
    txn.commit();
}
