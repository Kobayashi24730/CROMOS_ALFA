#include "eventos.hpp"
#include <memory>

EventoRepository::EventoRepository(Database& database) : db(database) {}

namespace {
std::optional<std::string> normalizar_json_opcional(
    const std::optional<std::string>& valor
) {
    if (!valor.has_value() || valor->empty()) {
        return std::nullopt;
    }
    return valor;
}
} // namespace

long long EventoRepository::registrar(
    const std::string& entrada,
    const std::string& resposta,
    const std::string& acao,
    bool sucesso,
    const std::optional<std::string>& sessao_id,
    const std::optional<std::string>& ferramenta,
    const std::optional<std::string>& argumentos_json,
    const std::optional<std::string>& resultado_json
) {
    const auto sessao_param = normalizar_json_opcional(sessao_id);
    const auto ferramenta_param = normalizar_json_opcional(ferramenta);
    const auto args_param = normalizar_json_opcional(argumentos_json);
    const auto resultado_param = normalizar_json_opcional(resultado_json);

    pqxx::work txn(db.getConnection());
    pqxx::row row = txn.exec(
        "INSERT INTO eventos_execucao "
        "(entrada_usuario, resposta_ia, acao_disparada, sucesso, "
        "sessao_id, ferramenta, argumentos_json, resultado_json) "
        "VALUES ($1, $2, $3, $4, $5, $6, $7::jsonb, $8::jsonb) "
        "RETURNING id",
        pqxx::params{
            entrada,
            resposta,
            acao,
            sucesso,
            sessao_param,
            ferramenta_param,
            args_param,
            resultado_param
        }
    ).one_row();

    long long evento_id = row[0].as<long long>();
    txn.commit();
    return evento_id;
};

void EventoRepository::adicionarFeedback(
    long long id,
    const std::string& feedback
) {
    pqxx::work txn(db.getConnection());
    txn.exec(
        "UPDATE eventos_execucao "
        "SET feedback_usuario = $1 "
        "WHERE id = $2",
        pqxx::params{
            feedback,
            id
        }
    );

    txn.commit();
};

long long EventoRepository::registrar_completo(
    const std::string& entrada,
    const std::string& resposta,
    const std::string& acao,
    bool sucesso,
    const std::string& ferramenta,
    const std::string& argumentos_json,
    const std::string& resultado_json
) {
    pqxx::work txn(db.getConnection());

    const std::string ferramenta_efetiva = ferramenta.empty() ? (acao == "nenhuma" ? "" : acao) : ferramenta;
    const std::string args_efetivos = argumentos_json.empty() ? "{}" : argumentos_json;
    const std::string res_efetivos = resultado_json.empty() ? "{}" : resultado_json;

    auto row = txn.exec(
        "INSERT INTO public.eventos_execucao ("
        "    entrada, resposta, acao, sucesso, "
        "    ferramenta, argumentos_json, resultado_json"
        ") VALUES ("
        "    $1, $2, $3, $4, "
        "    NULLIF($5, ''), $6::jsonb, $7::jsonb"
        ") "
        "RETURNING id",
        pqxx::params{
            entrada,
            resposta,
            acao,
            sucesso,
            ferramenta_efetiva,
            args_efetivos,
            res_efetivos
        }
    ).one_row();

    txn.commit();
    return row[0].as<long long>();
}