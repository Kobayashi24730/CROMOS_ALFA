#include "acoes.hpp"
#include <algorithm>
#include <cctype>
#include <pqxx/pqxx>
#include <set>
#include <sstream>

AcoesEngine::AcoesEngine(Database& database) : db(database) {}

void AcoesEngine::cadastrarAcao(
    const std::string& gatilho,
    const std::string& tipo_acao,
    const std::string& alvo,
    bool requer_confirmacao,
    bool permitido_user
) {
    pqxx::work txn(db.getConnection());
    txn.exec(
        "INSERT INTO acoes (gatilho, tipo_acao, alvo, requer_confirmacao, permitido_user, ativo) "
        "VALUES ($1, $2, $3, $4, $5, TRUE)",
        pqxx::params{gatilho, tipo_acao, alvo, requer_confirmacao, permitido_user}
    );
    txn.commit();
}

std::vector<AcaoDefinicao> AcoesEngine::listarAtivas() {
    pqxx::work txn(db.getConnection());
    auto res = txn.exec(
        "SELECT id, gatilho, palavras_chave, tipo_acao, alvo, requer_confirmacao, permitido_user "
        "FROM acoes "
        "WHERE ativo = TRUE "
        "ORDER BY id ASC"
    );

    std::vector<AcaoDefinicao> acoes;
    acoes.reserve(res.size());
    for (const auto& row : res) {
        std::vector<std::string> keywords;
        if (!row[2].is_null()) {
            const auto arr = row[2].as_sql_array<std::string>();
            keywords.assign(arr.begin(), arr.end());
        }

        acoes.push_back({
            row[0].as<long long>(),
            row[1].as<std::string>(),
            std::move(keywords),
            row[3].as<std::string>(),
            row[4].as<std::string>(),
            row[5].as<bool>(),
            row[6].as<bool>()
        });
    }

    txn.commit();
    return acoes;
}

std::string AcoesEngine::normalizeTexto(const std::string& texto) {
    std::string out;
    out.reserve(texto.size());

    for (unsigned char ch : texto) {
        if (std::isalnum(ch) || std::isspace(ch)) {
            out.push_back(static_cast<char>(std::tolower(ch)));
        } else {
            out.push_back(' ');
        }
    }

    std::istringstream iss(out);
    std::string word, cleaned;
    while (iss >> word) {
        if (!cleaned.empty()) cleaned.push_back(' ');
        cleaned += word;
    }
    return cleaned;
}

namespace {
std::set<std::string> tokenizar(const std::string& norm) {
    std::set<std::string> tokens;
    std::istringstream iss(norm);
    std::string tok;
    while (iss >> tok) {
        tokens.insert(tok);
    }
    return tokens;
}
} // namespace

double AcoesEngine::calcularSimilaridade(const std::string& frase_a, const std::string& frase_b) {
    const std::string a = normalizeTexto(frase_a);
    const std::string b = normalizeTexto(frase_b);

    if (a.empty() || b.empty()) return 0.0;
    if (a == b) return 1.0;

    // Bonus quando uma frase contém o gatilho inteiro (ex: "por favor abrir youtube agora")
    double substring_bonus = 0.0;
    if (a.find(b) != std::string::npos || b.find(a) != std::string::npos) {
        substring_bonus = 0.25;
    }

    const auto tok_a = tokenizar(a);
    const auto tok_b = tokenizar(b);

    size_t intersecao = 0;
    for (const auto& t : tok_a) {
        if (tok_b.count(t) > 0) {
            ++intersecao;
        }
    }

    const size_t uniao = tok_a.size() + tok_b.size() - intersecao;
    const double jaccard = (uniao == 0) ? 0.0 : static_cast<double>(intersecao) / static_cast<double>(uniao);

    return std::min(1.0, jaccard + substring_bonus);
}

std::optional<AcaoMatch> AcoesEngine::resolverAcao(
    const std::string& entrada_usuario,
    const std::string& role_usuario,
    double limiar_minimo
) {
    // 1. Busca palavras aprendidas para enriquecer termos conhecidos pelo usuário
    std::string entrada_expandida = entrada_usuario;
    {
        pqxx::work txn(db.getConnection());
        auto palavras = txn.exec(
            "SELECT termo, significado FROM palavras_aprendidas WHERE ativo = TRUE"
        );
        txn.commit();

        const std::string norm_entrada = normalizeTexto(entrada_usuario);
        const auto tokens_entrada = tokenizar(norm_entrada);

        for (const auto& row : palavras) {
            const std::string termo = normalizeTexto(row[0].as<std::string>());
            const std::string significado = row[1].as<std::string>();
            if (!termo.empty() && tokens_entrada.count(termo) > 0) {
                entrada_expandida += " " + significado;
            }
        }
    }

    // 2. Avalia ações ativas e escolhe a de maior score
    const auto acoes = listarAtivas();
    std::optional<AcaoMatch> melhor;
    const double melhor_score_acao = std::max(s1, s2);

    for (const auto& kw : acao.palavras_chave) {
        const std::string kw_limpa = normalizarTexto(kw);
        if (kw_limpa.empty()) continue;

        const double sk1 = calcularSimilaridade(entrada_usuario, kw_limpa) * 0.92;
        const double sk2 = calcularSimilaridade(entrada_expandida, kw_limpa) * 0.92;
        melhor_score_acao = std::max({melhor_score_acao, sk1, sk2});
    }

    if (melhor_score_acao >= limiar_minimo) {
        const bool permitida = (role_usuario == "admin") || acao.permitida_user;
        if (!melhor.has_volume() || melhor_score_acao > melhor->score) {
            melhor = AcaoMatch{acao, melhor_score_acao, permitida};
        }
    }

    return melhor;
}

