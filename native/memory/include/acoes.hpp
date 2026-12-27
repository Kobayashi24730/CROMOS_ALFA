
#pragma once

#include "database.hpp"
#include <optional>
#include <string>
#include <vector>

struct AcaoDefinicao {
    long long id;
    std::string gatilho;
    std::string palavras_chave;
    std::string tipo_acao;
    std::string alvo;
    bool requer_confirmacao;
    bool permitido_user;
    std::string descricao;
    std::string categoria;
    std::string plataforma;
    std::string parametros; // JSON armazenado como string
};

struct AcaoMatch {
    AcaoDefinicao acao;
    double score;
    bool permitida_para_role;
};

class AcoesEngine {
private:
    Database& db;

    static std::string normalizeTexto(const std::string& texto);
    static double calcularSimilaridade(
        const std::string& frase_a,
        const std::string& frase_b
    );

    static std::vector<std::string> splitPalavrasChave(
        const std::string& csv
    );

    static double calcularSimilaridadePalavrasChave(
        const std::string& entrada_expandida,
        const std::string& palavras_chave_csv
    );

public:
    explicit AcoesEngine(Database& database);

    void cadastrarAcao(
        const std::string& gatilho,
        const std::string& tipo_acao,
        const std::string& alvo,
        bool requer_confirmacao = false,
        bool permitido_user = true
    );

    std::vector<AcaoDefinicao> listarAtivas();

    //? recupera ferramentas candidatas para uma etapa.
    std::vector<AcaoDefinicao> retornarRegistrosEspecificos(
        const std::string& plataforma = "",
        const std::string& categoria = "",
        const std::string& termo = "",
        const std::string& role_usuario = "user",
        int limite = 10
    );

    std::optional<AcaoMatch> resolverAcao(
        const std::string& entrada_usuario,
        const std::string& role_usuario = "user",
        double limiar_minimo = 0.60
    );
};
