#pragma once

#include "database.hpp"
#include <string>
#include <vector>

class EventoRepository {
    private:
        Database& db;
    public:
        explicit EventoRepository(Database& database);

        long long registrar(
            const std::string& entrada,
            const std::string& resposta,
            const std::string& acao,
            bool sucesso,
            const std::optional<std::string>& sessao_id = std::nullopt,
            const std::optional<std::string>& ferramenta = std::nullopt,
            const std::optional<std::string>& argumentos_json = std::nullopt,
            const std::optional<std::string>& resultado_json = std::nullopt
        );

        void adicionarFeedback(
            long long id,
            const std::string& feedback
        );

        long long registrar_completo(
            const std::string& entrada,
            const std::string& resposta,
            const std::string& acao,
            bool sucesso,
            const std::string& ferramenta = "",
            const std::string& argumentos_json = "{}",
            const std::string& resultado_json = "{}"
        );
};