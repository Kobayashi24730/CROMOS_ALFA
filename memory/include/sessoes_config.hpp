#pragma once

#include "database.hpp"
#include <optional>
#include <string>
#include <vector>

struct SessaoInfo {
    std::string id;
    std::optional<std::string> usuario_id;
    std::string titulo;
    std::string atualizado_em;
};

struct ConfigUsuario {
    std::string usuario_id;
    std::string tema_tui;
    bool aprender_automatico;
    bool confirmar_acoes;
    std::optional<std::string> sessao_padrao_id;
};

class SessoesConfigRepository {
    private:
        Database& db;
    public:
        explicit SessoesConfigRepository(Database& database);
        std::string criarSessao(
            const std::string& titulo = "Novo Chat",
            const std::optional<std::string>& usuario_id = std::nullopt
        );
        std::vector<SessaoInfo> listarSessoes(
            const std::optional<std::string>& usuario_id = std::nullopt,
            int limite = 20
        );
        
        void tocarSessao(const std::string& sessao_id);
        ConfigUsuario obterConfigUsuario(const std::string& usuario_id);
        void salvarConfigUsuario(const ConfigUsuario& cfg);

        std::string obterConfigSistema(
            const std::string& chave,
            const std::string& padrao = ""
        );

        void definirConfigSistema(
            const std::string& chave,
            const std::string& valor,
            const std::string& ator_role
        );
};